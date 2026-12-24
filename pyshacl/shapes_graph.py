# -*- coding: utf-8 -*-
import logging
import warnings
from threading import Lock
from typing import TYPE_CHECKING, Dict, List, Optional, Sequence, Set, Union

import rdflib

from .constraints.constraint_component import CustomConstraintComponentFactory
from .constraints.core.logical_constraints import SH_and, SH_not, SH_or, SH_xone
from .constraints.core.shape_based_constraints import SH_qualifiedValueShape
from .consts import (
    SH,
    OWL_Class,
    OWL_DatatypeProperty,
    RDF_first,
    RDF_Property,
    RDF_type,
    RDFS_Class,
    RDFS_subClassOf,
    SH_condition,
    SH_ConstraintComponent,
    SH_filterShape,
    SH_intersection,
    SH_node,
    SH_nodes,
    SH_NodeShape,
    SH_object,
    SH_path,
    SH_predicate,
    SH_property,
    SH_PropertyShape,
    SH_rule,
    SH_subject,
    SH_targetClass,
    SH_targetNode,
    SH_targetObjectsOf,
    SH_targetSubjectsOf,
    SH_union,
)
from .errors import ShapeLoadError
from .shape import Shape

SH_expression = SH.expression

if TYPE_CHECKING:
    from .pytypes import RDFNode


# A preloaded shapes graph may be shared by concurrent validation calls. RDFLib's
# Memory store is not safe for simultaneous writes, even of the same triple.
_system_triples_lock = Lock()


class ShapesGraph(object):
    system_triples = [(OWL_Class, RDFS_subClassOf, RDFS_Class), (OWL_DatatypeProperty, RDFS_subClassOf, RDF_Property)]

    def __init__(self, graph, debug: Optional[Union[bool, int]] = False, logger: Optional[logging.Logger] = None):
        """
        ShapesGraph
        :param graph:
        :type graph: rdflib.Graph
        :param debug:
        :type debug: bool|int|None
        :param logger:
        :type logger: logging.Logger|None
        """
        assert isinstance(graph, (rdflib.Dataset, rdflib.Graph))
        self.graph = graph
        if isinstance(self.graph, rdflib.Dataset):
            self.graph.default_union = True
        if logger is None:
            logger = logging.getLogger(__name__)
        self.logger = logger
        self.debug = debug
        self._node_shape_cache: Dict['RDFNode', Shape] = {}
        self._shapes = None
        self._custom_constraints = None
        self._shacl_functions: Dict[str, tuple] = {}
        self._shacl_target_types: Dict[str, 'RDFNode'] = {}
        self._filtered_out_shapes: set = set()
        self._use_js = False
        self._advanced = False
        self._add_system_triples()

    def enable_js(self):
        self._use_js = True

    @property
    def js_enabled(self):
        return bool(self._use_js)

    def enable_advanced(self):
        self._advanced = True

    @property
    def advanced_enabled(self):
        return bool(self._advanced)

    def _add_system_triples(self):
        if isinstance(self.graph, rdflib.Dataset):
            g = self.graph.default_graph
        else:
            g = self.graph
        # Keep initialization idempotent and protect the (usually first) writes
        # when several validators share the same rdflib graph.
        with _system_triples_lock:
            for t in self.system_triples:
                if t not in g:
                    g.add(t)

    def subjects(self, p, o):
        return self.graph.subjects(p, o)

    def predicates(self, s, o):
        return self.graph.predicates(s, o)

    def objects(self, s, p):
        return self.graph.objects(s, p)

    def subject_objects(self, p):
        return self.graph.subject_objects(p)

    def subject_predicates(self, o):
        return self.graph.subject_predicates(o)

    def predicate_objects(self, s):
        return self.graph.predicate_objects(s)

    @property
    def custom_constraints(self):
        if self._custom_constraints is None:
            self._custom_constraints = self._find_custom_constraints()
        return self._custom_constraints

    def _find_custom_constraints(self):
        g = self.graph
        constraint_component_set = set(g.subjects(RDF_type, SH_ConstraintComponent))
        constraint_subclasses = set(g.subjects(RDFS_subClassOf, SH_ConstraintComponent))
        for sc in iter(constraint_subclasses):
            subclass_components = set(g.subjects(RDF_type, sc))
            constraint_component_set.update(subclass_components)
        components = set()
        for c in iter(constraint_component_set):
            if c.startswith(SH):
                # ignore all constraint components from shacl.ttl, these are all hardcoded into PySHACL
                continue
            components.add(CustomConstraintComponentFactory(self, c))
        return components

    def add_shacl_function(self, uri: Union[str, 'RDFNode'], function, optionals):
        uri_str = str(uri)
        if uri_str in self._shacl_functions:
            warnings.warn(Warning("SHACLFunction {} is already registered.".format(uri)))
        else:
            self._shacl_functions[uri_str] = (function, optionals)

    def get_shacl_function(self, uri: Union[str, 'RDFNode']):
        uri_str = str(uri)
        try:
            f = self._shacl_functions[uri_str]
        except LookupError:
            raise KeyError("SHACLFunction {} not found.".format(uri))
        return f

    def remove_shacl_function(self, uri, function):
        uri = str(uri)
        try:
            f, _ = self.get_shacl_function(uri)
            if f != function:
                warnings.warn(
                    Warning("Cannot remove a different function than what was registered for {}.".format(uri))
                )
                return
        except KeyError:
            return  # Not registered
        del self._shacl_functions[uri]

    def add_shacl_target_type(self, uri: Union[str, 'RDFNode'], tt):
        uri_str = str(uri)
        if uri_str in self._shacl_target_types:
            warnings.warn(Warning("SHACL TargetType {} is already registered.".format(uri)))
        else:
            self._shacl_target_types[uri_str] = tt

    def get_shacl_target_type(self, uri: Union[str, 'RDFNode']):
        uri_str = str(uri)
        try:
            tt = self._shacl_target_types[uri_str]
        except LookupError:
            raise KeyError("SHACL TargetType {} not found.".format(uri))
        return tt

    @property
    def shapes(self):
        """

        :returns: List[Shape]
        :rtype: List[pyshacl.shape.Shape]
        """
        if len(self._node_shape_cache) < 1:
            self._build_node_shape_cache()
        return self._node_shape_cache.values()

    def shapes_from_uris(self, shapes_uris: List[rdflib.URIRef]):
        """
        :param shapes_uris:
        :type shapes_uris: List[rdflib.URIRef]
        :returns: List[Shape]
        :rtype: List[Shape]
        """
        if len(self._node_shape_cache) < 1:
            self._build_node_shape_cache_from_list(shapes_uris)
        return [self._node_shape_cache[s] for s in shapes_uris]

    def is_filtered_out_shape(self, node) -> bool:
        return isinstance(node, rdflib.URIRef) and node in self._filtered_out_shapes

    def lookup_shape_from_node(self, node) -> Shape:
        # This will throw a KeyError if it is not found. This is intentionally not caught here.
        return self._node_shape_cache[node]

    """
    A shape is an IRI or blank node s that fulfills at least one of the following conditions in the shapes graph:

        s is a SHACL instance of sh:NodeShape or sh:PropertyShape.
        s is subject of a triple that has sh:targetClass, sh:targetNode, sh:targetObjectsOf or sh:targetSubjectsOf as predicate.
        s is subject of a triple that has a parameter as predicate.
        s is a value of a shape-expecting, non-list-taking parameter such as sh:node, or a member of a SHACL list that is a value of a shape-expecting and list-taking parameter such as sh:or.
    """

    def _build_node_shape_cache(self):
        """
        :returns: None
        :rtype: NoneType
        """
        g = self.graph
        self._filtered_out_shapes = set()
        defined_node_shapes = set(g.subjects(RDF_type, SH_NodeShape))
        if self.debug:
            self.logger.debug(f"Found {len(defined_node_shapes)} SHACL Shapes defined with type sh:NodeShape.")
        for s in defined_node_shapes:
            path_vals = list(g.objects(s, SH_path))
            if len(path_vals) > 0:
                # TODO:coverage: we don't have any tests for invalid shapes
                raise ShapeLoadError(
                    "A shape defined as a NodeShape cannot be the subject of a 'sh:path' predicate.",
                    "https://www.w3.org/TR/shacl/#node-shapes",
                )
        defined_prop_shapes = set(g.subjects(RDF_type, SH_PropertyShape))
        if self.debug:
            self.logger.debug(f"Found {len(defined_prop_shapes)} SHACL Shapes defined with type sh:PropertyShape.")
        found_prop_shapes_paths = dict()
        for s in defined_prop_shapes:
            if s in defined_node_shapes:
                # TODO:coverage: we don't have any tests for invalid shapes
                raise ShapeLoadError(
                    "A shape defined as a NodeShape cannot also be defined as a PropertyShape.",
                    "https://www.w3.org/TR/shacl/#node-shapes",
                )
            path_vals = list(g.objects(s, SH_path))
            if len(path_vals) < 1:
                # TODO:coverage: we don't have any tests for invalid shapes
                raise ShapeLoadError(
                    "A shape defined as a PropertyShape must include one `sh:path` property.",
                    "https://www.w3.org/TR/shacl/#property-shapes",
                )
            elif len(path_vals) > 1:
                # TODO:coverage: we don't have any tests for invalid shapes
                raise ShapeLoadError(
                    "A shape defined as a PropertyShape cannot have more than one 'sh:path' property.",
                    "https://www.w3.org/TR/shacl/#property-shapes",
                )
            found_prop_shapes_paths[s] = path_vals[0]
        if self.debug:
            self.logger.debug(f"Found {len(found_prop_shapes_paths)} property paths to follow.")
        has_target_class = {s for s, o in g.subject_objects(SH_targetClass)}
        has_target_node = {s for s, o in g.subject_objects(SH_targetNode)}
        has_target_objects_of = {s for s, o in g.subject_objects(SH_targetObjectsOf)}
        has_target_subjects_of = {s for s, o in g.subject_objects(SH_targetSubjectsOf)}
        subject_shapes = set(has_target_class).union(
            set(has_target_node).union(set(has_target_objects_of).union(set(has_target_subjects_of)))
        )
        # implicit shapes: their subjects must be shapes
        subject_of_property = {s for s, o in g.subject_objects(SH_property)}
        subject_of_node = {s for s, o in g.subject_objects(SH_node)}
        subject_shapes = subject_shapes.union(set(subject_of_property).union(set(subject_of_node)))
        if self.debug:
            self.logger.debug(f"Found {len(subject_shapes)} implied SHACL Shapes based on their properties.")

        # shape-expecting properties, their values must be shapes.
        value_of_property = {o for s, o in g.subject_objects(SH_property)}
        value_of_node = {o for s, o in g.subject_objects(SH_node)}
        value_of_not = {o for s, o in g.subject_objects(SH_not)}
        value_of_qvs = {o for s, o in g.subject_objects(SH_qualifiedValueShape)}
        if self._advanced:
            value_of_filter_shape = {
                o for _s, o in g.subject_objects(SH_filterShape) if isinstance(o, (rdflib.BNode, rdflib.URIRef))
            }
            value_of_condition = set()
            for _s, cond_obj in g.subject_objects(SH_condition):
                if isinstance(cond_obj, (rdflib.BNode, rdflib.URIRef)) and (cond_obj, RDF_first, None) in g:
                    for item in g.items(cond_obj):
                        if isinstance(item, (rdflib.BNode, rdflib.URIRef)):
                            value_of_condition.add(item)
                elif isinstance(cond_obj, (rdflib.BNode, rdflib.URIRef)) and cond_obj != rdflib.RDF.nil:
                    value_of_condition.add(cond_obj)
        else:
            value_of_filter_shape = set()
            value_of_condition = set()
        value_of_shape_expecting = set(value_of_property).union(
            set(value_of_node).union(
                set(value_of_not).union(set(value_of_qvs).union(set(value_of_filter_shape).union(value_of_condition)))
            )
        )

        value_of_and = {o for s, o in g.subject_objects(SH_and)}
        value_of_or = {o for s, o in g.subject_objects(SH_or)}
        value_of_xone = {o for s, o in g.subject_objects(SH_xone)}
        value_of_s_list_expecting = set(value_of_and).union(set(value_of_or).union(set(value_of_xone)))

        for lst in value_of_s_list_expecting:
            list_contents = set(g.items(lst))
            if len(list_contents) < 1:
                # TODO:coverage: we don't have any tests for invalid shape lists
                raise ShapeLoadError(
                    "A Shape-Expecting & List-Expecting predicate should get a well-formed RDF list with 1 or more members.",
                    "https://www.w3.org/TR/shacl/#shapes-recursion",
                )
            for s in list_contents:
                value_of_shape_expecting.add(s)

        if self.debug:
            self.logger.debug(
                f"Found {len(value_of_shape_expecting)} implied SHACL Shapes used as values in shape-expecting constraints."
            )
        found_node_shapes = set()
        found_prop_shapes = set()
        for s in subject_shapes:
            if s in defined_node_shapes or s in defined_prop_shapes:
                continue
            path_vals = list(g.objects(s, SH_path))
            if len(path_vals) < 1:
                found_node_shapes.add(s)
            elif len(path_vals) > 1:
                # TODO:coverage: we don't have any tests for invalid implicit shapes
                raise ShapeLoadError(
                    "An implicit PropertyShape cannot have more than one 'sh:path' predicate.",
                    "https://www.w3.org/TR/shacl/#property-shapes",
                )
            else:
                # TODO:coverage: we don't have this case where an implicit shape is a property shape.
                found_prop_shapes.add(s)
                found_prop_shapes_paths[s] = path_vals[0]
        for s in value_of_shape_expecting:
            if (
                s in defined_node_shapes
                or s in defined_prop_shapes
                or s in found_prop_shapes
                or s in found_node_shapes
            ):
                continue
            path_vals = list(g.objects(s, SH_path))
            if len(path_vals) < 1:
                found_node_shapes.add(s)
            elif len(path_vals) > 1:
                # TODO:coverage: we don't have any tests for invalid implicit shapes
                raise ShapeLoadError(
                    "An implicit PropertyShape cannot have more than one 'sh:path' predicate.",
                    "https://www.w3.org/TR/shacl/#property-shapes",
                )
            else:
                found_prop_shapes.add(s)
                found_prop_shapes_paths[s] = path_vals[0]
        node_shape_count = 0
        property_shape_count = 0
        for node_shape in defined_node_shapes.union(found_node_shapes):
            if node_shape in self._node_shape_cache:
                # TODO:coverage: we don't have any tests where a shape is loaded twice
                raise ShapeLoadError("That shape has already been loaded!", "None")
            s = Shape(self, node_shape, p=False, logger=self.logger)
            self._node_shape_cache[node_shape] = s
            node_shape_count += 1
        for prop_shape in defined_prop_shapes.union(found_prop_shapes):
            if prop_shape in self._node_shape_cache:
                # TODO:coverage: we don't have any tests where a shape is loaded twice
                raise ShapeLoadError("That shape has already been loaded!", "None")
            prop_shape_path = found_prop_shapes_paths[prop_shape]
            s = Shape(self, prop_shape, p=True, path=prop_shape_path, logger=self.logger)
            self._node_shape_cache[prop_shape] = s
            property_shape_count += 1
        if self.debug:
            self.logger.debug(
                f"Cached {node_shape_count} unique NodeShapes and {property_shape_count} unique PropertyShapes."
            )

    def _build_node_shape_cache_from_list(self, shapes_list: List[rdflib.URIRef]):
        """
        :returns: None
        :rtype: NoneType
        """
        g = self.graph
        gathered_node_shapes = set()
        gathered_prop_shapes = set()
        found_prop_shapes_paths: Dict[Union[rdflib.URIRef, rdflib.BNode], Union[rdflib.URIRef, rdflib.BNode]] = dict()

        def _collect_expr_filter_shapes(expr_node, visited_exprs: set) -> List[Union[rdflib.URIRef, rdflib.BNode]]:
            found: List[Union[rdflib.URIRef, rdflib.BNode]] = []
            if not isinstance(expr_node, rdflib.BNode) or expr_node in visited_exprs:
                return found
            visited_exprs.add(expr_node)
            for fs in g.objects(expr_node, SH_filterShape):
                if isinstance(fs, (rdflib.BNode, rdflib.URIRef)):
                    found.append(fs)
            for n_expr in g.objects(expr_node, SH_nodes):
                found.extend(_collect_expr_filter_shapes(n_expr, visited_exprs))
            for list_pred in (SH_union, SH_intersection):
                for lst in g.objects(expr_node, list_pred):
                    for item in g.items(lst):
                        found.extend(_collect_expr_filter_shapes(item, visited_exprs))
            for pred, obj in g.predicate_objects(expr_node):
                if pred in (SH_filterShape, SH_nodes, SH_union, SH_intersection):
                    continue
                if isinstance(obj, (rdflib.BNode, rdflib.URIRef)) and (obj, RDF_first, None) in g:
                    for item in g.items(obj):
                        found.extend(_collect_expr_filter_shapes(item, visited_exprs))
            return found

        def _gather_shapes(shapes_nodes: Sequence[Union[rdflib.URIRef, rdflib.BNode]], recurse_depth: int = 0):
            nonlocal gathered_node_shapes, gathered_prop_shapes, found_prop_shapes_paths
            if recurse_depth > 10:
                raise ShapeLoadError(
                    "Specified shape has too many levels of attached bnodes.",
                    "https://www.w3.org/TR/shacl/#shapes-graph",
                )
            shape_expecting_preds: List[rdflib.URIRef] = [
                SH_and,
                SH_not,
                SH_or,
                SH_xone,
                SH_property,
                SH_node,
                SH_qualifiedValueShape,
            ]
            if self._advanced:
                shape_expecting_preds.extend((SH_filterShape, SH_condition))
            for s in shapes_nodes:
                if s in gathered_node_shapes or s in gathered_prop_shapes:
                    continue
                all_po = list(g.predicate_objects(s))
                if len(all_po) < 1:
                    if recurse_depth < 1:
                        raise ShapeLoadError(
                            "Shape listed in use_shapes does not exist in the SHACL ShapesGraph.",
                            "https://www.w3.org/TR/shacl/#shapes-graph",
                        )
                    else:
                        if isinstance(s, (rdflib.BNode, rdflib.URIRef)):
                            gathered_node_shapes.add(s)
                        continue
                has_class = any(RDF_type == _p for _p, _o in all_po)
                has_shape_expecting_p: Dict[rdflib.URIRef, bool] = {}
                for _p in shape_expecting_preds:
                    if any(_p == _p2 for _p2, _o in all_po):
                        has_shape_expecting_p[_p] = True

                knows_class = False
                if has_class:
                    all_classes = list(g.objects(s, RDF_type))
                    for c in all_classes:
                        if c == SH_PropertyShape:
                            knows_class = True
                            gathered_prop_shapes.add(s)
                            break
                        elif c == SH_NodeShape:
                            knows_class = True
                            gathered_node_shapes.add(s)
                            break
                    else:
                        knows_class = False
                if not knows_class:
                    for po_p, po_o in all_po:
                        if po_p == SH_path:
                            if not isinstance(po_o, (rdflib.BNode, rdflib.URIRef)):
                                raise ShapeLoadError(
                                    "Found a path property with a value that is not a URIRef or BNode.",
                                    "https://www.w3.org/TR/shacl/#property-paths",
                                )
                            has_path = True
                            found_prop_shapes_paths[s] = po_o
                            break
                    else:
                        has_path = False
                    if has_path:
                        gathered_prop_shapes.add(s)
                    else:
                        is_property_of = len(list(g.subjects(SH_property, s))) > 0
                        if is_property_of:
                            gathered_prop_shapes.add(s)
                        else:
                            gathered_node_shapes.add(s)
                _found_child_shapes: List[Union[rdflib.URIRef, rdflib.BNode]] = []
                if has_shape_expecting_p:
                    for _p in has_shape_expecting_p.keys():
                        property_entries = list(g.objects(s, _p))
                        for p_e in property_entries:
                            if _p in (SH_or, SH_xone, SH_and):
                                # These are list-expecting variants of shape-expecting constraints.
                                for item in g.items(p_e):
                                    if isinstance(item, rdflib.BNode):
                                        _found_child_shapes.append(item)
                            elif _p == SH_condition:
                                if isinstance(p_e, (rdflib.BNode, rdflib.URIRef)) and (p_e, RDF_first, None) in g:
                                    for item in g.items(p_e):
                                        if isinstance(item, (rdflib.BNode, rdflib.URIRef)):
                                            _found_child_shapes.append(item)
                                elif isinstance(p_e, (rdflib.BNode, rdflib.URIRef)) and p_e != rdflib.RDF.nil:
                                    _found_child_shapes.append(p_e)
                            elif _p == SH_filterShape:
                                if isinstance(p_e, (rdflib.BNode, rdflib.URIRef)):
                                    _found_child_shapes.append(p_e)
                            elif isinstance(p_e, rdflib.BNode):
                                _found_child_shapes.append(p_e)
                if self._advanced:
                    visited_exprs: set = set()
                    for expr_node in g.objects(s, SH_expression):
                        _found_child_shapes.extend(_collect_expr_filter_shapes(expr_node, visited_exprs))
                    for rule_node in g.objects(s, SH_rule):
                        for cond_obj in g.objects(rule_node, SH_condition):
                            if (
                                isinstance(cond_obj, (rdflib.BNode, rdflib.URIRef))
                                and (cond_obj, RDF_first, None) in g
                            ):
                                for item in g.items(cond_obj):
                                    if isinstance(item, (rdflib.BNode, rdflib.URIRef)):
                                        _found_child_shapes.append(item)
                            elif isinstance(cond_obj, (rdflib.BNode, rdflib.URIRef)) and cond_obj != rdflib.RDF.nil:
                                _found_child_shapes.append(cond_obj)
                        for expr_pred in (SH_subject, SH_predicate, SH_object):
                            for expr_node in g.objects(rule_node, expr_pred):
                                _found_child_shapes.extend(_collect_expr_filter_shapes(expr_node, visited_exprs))
                if len(_found_child_shapes) > 0:
                    _gather_shapes(_found_child_shapes, recurse_depth=recurse_depth + 1)

        _gather_shapes(shapes_list)

        allowed_shapes = set(gathered_node_shapes).union(set(gathered_prop_shapes))
        allowed_shape_uris = {s for s in allowed_shapes if isinstance(s, rdflib.URIRef)}
        referenced_shape_uris: Set[rdflib.URIRef] = set()
        for _p in (SH_property, SH_node, SH_not, SH_qualifiedValueShape):
            referenced_shape_uris.update(o for o in g.objects(None, _p) if isinstance(o, rdflib.URIRef))
        for _p in (SH_and, SH_or, SH_xone):
            for list_node in g.objects(None, _p):
                for item in g.items(list_node):
                    if isinstance(item, rdflib.URIRef):
                        referenced_shape_uris.add(item)
        self._filtered_out_shapes = referenced_shape_uris.difference(allowed_shape_uris)

        for s in gathered_node_shapes:
            path_vals = list(g.objects(s, SH_path))
            if len(path_vals) > 0:
                # TODO:coverage: we don't have any tests for invalid shapes
                raise ShapeLoadError(
                    "A shape defined as a NodeShape cannot be the subject of a 'sh:path' predicate.",
                    "https://www.w3.org/TR/shacl/#node-shapes",
                )

        for s in gathered_prop_shapes:
            if s in gathered_node_shapes:
                # TODO:coverage: we don't have any tests for invalid shapes
                raise ShapeLoadError(
                    "A shape defined as a NodeShape cannot also be defined as a PropertyShape.",
                    "https://www.w3.org/TR/shacl/#node-shapes",
                )
            if s not in found_prop_shapes_paths:
                path_vals = list(g.objects(s, SH_path))
                if len(path_vals) < 1:
                    # TODO:coverage: we don't have any tests for invalid shapes
                    raise ShapeLoadError(
                        "A shape defined as a PropertyShape must include one `sh:path` property.",
                        "https://www.w3.org/TR/shacl/#property-shapes",
                    )
                elif len(path_vals) > 1:
                    # TODO:coverage: we don't have any tests for invalid shapes
                    raise ShapeLoadError(
                        "A shape defined as a PropertyShape cannot have more than one 'sh:path' property.",
                        "https://www.w3.org/TR/shacl/#property-shapes",
                    )
                else:
                    path_node = path_vals[0]
                    if not isinstance(path_node, (rdflib.BNode, rdflib.URIRef)):
                        raise ShapeLoadError(
                            "Found a path property with a value that is not a URIRef or BNode.",
                            "https://www.w3.org/TR/shacl/#property-paths",
                        )
                    found_prop_shapes_paths[s] = path_node

        node_shape_count = 0
        property_shape_count = 0
        for node_shape in gathered_node_shapes:
            if node_shape in self._node_shape_cache:
                # TODO:coverage: we don't have any tests where a shape is loaded twice
                raise ShapeLoadError("That shape has already been loaded!", "None")
            _s = Shape(self, node_shape, p=False, logger=self.logger)
            self._node_shape_cache[node_shape] = _s
            node_shape_count += 1
        for prop_shape in gathered_prop_shapes:
            if prop_shape in self._node_shape_cache:
                # TODO:coverage: we don't have any tests where a shape is loaded twice
                raise ShapeLoadError("That shape has already been loaded!", "None")
            prop_shape_path = found_prop_shapes_paths[prop_shape]
            _s = Shape(self, prop_shape, p=True, path=prop_shape_path, logger=self.logger)
            self._node_shape_cache[prop_shape] = _s
            property_shape_count += 1

        if self.debug:
            self.logger.debug(
                f"Cached {node_shape_count} unique NodeShapes and {property_shape_count} unique PropertyShapes."
            )
