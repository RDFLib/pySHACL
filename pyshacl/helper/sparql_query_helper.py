# -*- coding: utf-8 -*-
"""
https://www.w3.org/TR/shacl/#sparql-constraints
"""

import re
import sys
from typing import List, Optional

import rdflib
from rdflib import XSD
from rdflib.plugins.sparql.parser import expandUnicodeEscapes

from ..consts import (
    OWL_PFX,
    RDF_PFX,
    RDFS_PFX,
    SH,
    OWL_Ontology,
    RDF_type,
    SH_namespace,
    SH_prefix,
    SH_prefixes,
)
from ..errors import ConstraintLoadError, ReportableRuntimeError, ValidationFailure
from .path_helper import shacl_path_to_sparql_path

SH_declare = SH.declare
invalid_parameter_names = {'this', 'shapesGraph', 'currentShape', 'path', 'PATH', 'value'}

if sys.maxunicode == 0xFFFF:
    _PN_CHARS_BASE = (
        "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u1fff"
        "\u200c-\u200d\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufffd"
    )
else:
    _PN_CHARS_BASE = (
        "A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u1fff"
        "\u200c-\u200d\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufffd\U00010000-\U000effff"
    )
_PN_CHARS_U = "_" + _PN_CHARS_BASE
_PN_CHARS = "\\-0-9\u00b7\u0300-\u036f\u203f-\u2040" + _PN_CHARS_U
_VARNAME = f"[{_PN_CHARS_U}0-9][{_PN_CHARS_U}0-9\u00b7\u0300-\u036f\u203f-\u2040]*"
_PN_PREFIX = f"[{_PN_CHARS_BASE}](?:[{_PN_CHARS}\\.]*[{_PN_CHARS}])?"
_PN_LOCAL_ESC = r"""\\[_~\.\-!$&"'()*+,;=/?#@%]"""
_PERCENT = r"%[0-9A-Fa-f]{2}"
_PLX = f"(?:{_PN_LOCAL_ESC}|{_PERCENT})"
_PN_LOCAL = f"(?:[{_PN_CHARS_U}:0-9]|{_PLX})(?:(?:[{_PN_CHARS}\\.:]|{_PLX})*(?:[{_PN_CHARS}:]|{_PLX}))?"
_PNAME = f"(?:{_PN_PREFIX})?:(?:{_PN_LOCAL})?"
_BNODE_LABEL = f"_:[{_PN_CHARS_U}0-9](?:[{_PN_CHARS}\\.]*[{_PN_CHARS}])?"
_IRIREF = r'<[^<>"{}|^`\\\x00-\x20]*>'

_WS_RE = re.compile(r"\s+")
_LSTRING2_RE = re.compile(r'"""(?:\\.|[^"\\]|"(?!""))*"""', flags=re.DOTALL)
_LSTRING1_RE = re.compile(r"'''(?:\\.|[^'\\]|'(?!''))*'''", flags=re.DOTALL)
_STRING2_RE = re.compile(r'"(?:\\.|[^"\\\r\n])*"')
_STRING1_RE = re.compile(r"'(?:\\.|[^'\\\r\n])*'")
_COMMENT_RE = re.compile(r"#[^\r\n]*")
_IRIREF_RE = re.compile(_IRIREF)
_VAR_RE = re.compile(rf"[\?\$]{_VARNAME}")
_BNODE_RE = re.compile(_BNODE_LABEL)
_PNAME_RE = re.compile(_PNAME)
_NUMBER_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?")
_WORD_RE = re.compile(rf"[{_PN_CHARS_U}][{_PN_CHARS}]*")
_LANGTAG_RE = re.compile(r"@[A-Za-z]+(?:-[A-Za-z0-9]+)*")
_UNICODE_ESCAPE_FALLBACK_RE = re.compile(r"\\u([0-9A-Fa-f]{4})|\\U([0-9A-Fa-f]{8})")
_EXPR_PAREN_KEYWORDS = {'FILTER', 'BIND', 'HAVING', 'ASC', 'DESC', 'SELECT', 'DISTINCT', 'REDUCED', 'BY'}
_CONSTRAINT_CALL_KEYWORDS = {'FILTER', 'HAVING', 'BY'}


class SPARQLQueryHelper(object):
    bind_this_regex = re.compile(r"([\s{}()])[\$\?]this", flags=re.M)
    bind_value_regex = re.compile(r"([\s{}()])[\$\?]value", flags=re.M)
    bind_path_regex = re.compile(r"([\s{}()])[\$\?]PATH", flags=re.M)
    bind_sg_regex = re.compile(r"([\s{}()])[\$\?]shapesGraph", flags=re.M)
    bind_cs_regex = re.compile(r"([\s{}()])[\$\?]currentShape", flags=re.M)
    has_minus_regex = re.compile(rf"(?<![{_PN_CHARS}:\?\$])MINUS(?![{_PN_CHARS}])\s*\{{", flags=re.M | re.I)
    # Match keyword VALUES without catching predicate names like ex:allowedValues or variables like ?VALUES
    # Supports VALUES(?x), VALUES ?x, and VALUES { ... }
    has_values_regex = re.compile(
        rf"^(?!\s*#).*?(?<![{_PN_CHARS}:\?\$])VALUES(?![{_PN_CHARS}])(?:\s*(?:\(|[\?\$]{_VARNAME}|\{{|[{_PN_CHARS_U}]|\s))",
        flags=re.M | re.I,
    )
    has_service_regex = re.compile(
        rf"(?<![{_PN_CHARS}:\?\$])SERVICE(?![{_PN_CHARS}])(?:\s+SILENT(?![{_PN_CHARS}]))?(?:\s*(?:{_IRIREF}|[\?\$]{_VARNAME})|\s+{_PNAME})\s*\{{",
        flags=re.M | re.I,
    )
    has_nested_select_regex = re.compile(
        r"SELECT[\s\(\)\$\?\a-z]*\{[^\}]*SELECT\s+((?:(?:[\?\$]\w+\s+)|(?:\*\s+))+)", flags=re.M | re.I
    )
    has_as_var_regex = re.compile(r"[^\w]+AS[\s]+[\$\?](\w+)", flags=re.M | re.I)
    find_msg_subs = re.compile(r"({[\$\?]([^{}]+)})", flags=re.M)

    def __init__(self, shape, node, select_text, parameters=None, messages=None, deactivated=False):
        self._shape = None
        self.node = node
        self.select_text = select_text
        self.unbound_messages = messages or set()
        self.deactivated = deactivated
        self.parameters = [] if parameters is None else parameters
        self.param_bind_map = {}
        self.bound_messages = set()
        self.prefixes = {
            'rdf': RDF_PFX,
            'rdfs': RDFS_PFX,
            'owl': OWL_PFX,
        }
        if shape:
            self.shape = shape

    @property
    def shape(self):
        return self._shape

    @shape.setter
    def shape(self, newshape):
        self._shape = newshape
        if len(self.parameters) > 0:
            self.bind_params()
            self.bind_messages()

    @property
    def messages(self):
        if len(self.bound_messages) < 1:
            return self.unbound_messages
        return self.bound_messages

    def bind_params(self):
        bind_map = {}
        shape = self.shape
        for p in self.parameters:
            name = p.localname
            if name in invalid_parameter_names:
                # TODO:coverage: No test for this case
                raise ReportableRuntimeError("Parameter name {} cannot be used.".format(name))
            shape_params = set(shape.objects(p.path()))
            if len(shape_params) < 1:
                if not p.optional:
                    # TODO:coverage: No test for this case
                    raise ReportableRuntimeError("Shape does not have mandatory parameter {}.".format(str(p.path())))
                continue
            # TODO: Can shapes have more than one value for the predicate?
            # Just use one for now.
            # TODO: Check for sh:class and sh:nodeKind on the found param value
            bind_map[name] = next(iter(shape_params))
        self.param_bind_map = bind_map

    def bind_messages(self, param_map=None):
        # must call bind_params _before_ bind_messages
        if param_map is None:
            param_map = self.param_bind_map
        var_replacers = {}
        bound_messages = set()
        for m in self.unbound_messages:
            m_val = str(m.value)
            finds = self.find_msg_subs.findall(m_val)
            if len(finds) < 1:
                bound_messages.add(m)
                continue
            for f in finds:
                variable = f[1]
                if variable not in param_map.keys():
                    continue
                try:
                    replacer = var_replacers[variable]
                except KeyError:
                    replacer = re.compile(r"{[\$\?]" + variable + r"}", flags=re.M)
                    var_replacers[variable] = replacer
                m_val = replacer.sub(str(param_map[variable]), m_val, 1)
            bound_messages.add(rdflib.Literal(m_val, lang=m.language, datatype=m.datatype))
        self.bound_messages = bound_messages

    def collect_prefixes(self):
        sg = self.shape.sg.graph
        prefixes_vals = set(sg.objects(self.node, SH_prefixes))
        if len(prefixes_vals) < 1:
            return
        if isinstance(sg, rdflib.Dataset):
            default_graph = sg.default_graph
            g_name = default_graph.identifier
        else:
            g_name = sg.identifier
        if g_name:
            ng_declares = set(sg.objects(g_name, SH_declare))
        else:
            ng_declares = set()
        onts = set(sg.subjects(RDF_type, OWL_Ontology))
        ont_declares = set()
        for o in onts:
            ont_declares.update(set(sg.objects(o, SH_declare)))
        global_declares = ng_declares.union(ont_declares)

        for prefixes_val in iter(prefixes_vals):
            pfx_declares = set(sg.objects(prefixes_val, SH_declare))
            if pfx_declares and prefixes_val in onts:
                all_declares = pfx_declares.union(ng_declares)
            else:
                all_declares = global_declares.union(pfx_declares)
            for dec in iter(all_declares):
                if isinstance(dec, rdflib.Literal):
                    raise ConstraintLoadError(
                        "sh:declare value must be either a URIRef or a BNode.",
                        "https://www.w3.org/TR/shacl/#sparql-prefixes",
                    )
                prefix_vals = set(sg.objects(dec, SH_prefix))
                if len(prefix_vals) < 1 or len(prefix_vals) > 1:
                    raise ConstraintLoadError(
                        "sh:declare must have exactly one sh:prefix predicate.",
                        "https://www.w3.org/TR/shacl/#sparql-prefixes",
                    )
                prefix = next(iter(prefix_vals))
                if not (isinstance(prefix, rdflib.Literal) and isinstance(prefix.value, str)):
                    raise ConstraintLoadError(
                        "sh:prefix value must be an RDF Literal with type xsd:string.",
                        "https://www.w3.org/TR/shacl/#sparql-prefixes",
                    )
                prefix = str(prefix.value)
                namespace_vals = set(sg.objects(dec, SH_namespace))
                if len(namespace_vals) < 1 or len(namespace_vals) > 1:
                    raise ConstraintLoadError(
                        "sh:declare must have exactly one sh:namespace predicate.",
                        "https://www.w3.org/TR/shacl/#sparql-prefixes",
                    )
                namespace = next(iter(namespace_vals))  # type: rdflib.Literal
                if not (isinstance(namespace, rdflib.Literal) and namespace.datatype == XSD.anyURI):
                    if prefix == "sh" and isinstance(namespace.value, str):
                        # Known bug in shacl.ttl https://github.com/w3c/data-shapes/issues/125
                        pass
                    elif (
                        namespace.datatype == XSD.string
                        or namespace.language is not None
                        or isinstance(namespace.value, str)
                    ):
                        # Its now possible for namespace to be xsd:string or string literal
                        pass
                    else:
                        raise ConstraintLoadError(
                            "sh:namespace value must be an RDF Literal with type xsd:anyURI.\nLiteral: {} type={}".format(
                                namespace.value, namespace.datatype or namespace.language
                            ),
                            "https://www.w3.org/TR/shacl/#sparql-prefixes",
                        )
                namespace = rdflib.URIRef(str(namespace.value))
                self.prefixes[prefix] = namespace

    def apply_prefixes(self, sparql):
        prefix_string = ""
        for p, ns in self.prefixes.items():
            prefix_string += "PREFIX {}: <{}>\n".format(str(p), str(ns))
        return "{}\n{}".format(prefix_string, sparql)

    @classmethod
    def _node_to_sparql_text(cls, node):
        if isinstance(node, rdflib.Literal):
            if isinstance(node.value, str):
                node_text = "\"{}\"".format(node.value)
            else:
                node_text = str(node.value)
            if node.language:
                node_text = "{}@{}".format(node_text, str(node.language))
            elif node.datatype:
                node_text = "{}^^{}".format(node_text, cls._node_to_sparql_text(node.datatype))
            return node_text
        elif isinstance(node, rdflib.URIRef):
            return "<{}>".format(str(node))
        elif isinstance(node, rdflib.BNode):
            # I think this works to convert a BNode to its internal id.
            return str(node)
        elif isinstance(node, str):
            return node
        raise NotImplementedError("Cannot turn that kind of node into text.")

    @classmethod
    def _expand_unicode_escapes(cls, sparql_text: str) -> str:
        try:
            return expandUnicodeEscapes(sparql_text)
        except ValueError:

            def _replace(match: re.Match) -> str:
                hex_digits = match.group(1) or match.group(2)
                cp = int(hex_digits, 16)
                if 0 <= cp <= 0x10FFFF:
                    return chr(cp)
                return match.group(0)

            return _UNICODE_ESCAPE_FALLBACK_RE.sub(_replace, sparql_text)

    @classmethod
    def _strip_sparql_non_code(cls, sparql_text: str) -> str:
        text = cls._expand_unicode_escapes(sparql_text)
        n = len(text)
        pos = 0
        out: List[str] = []
        enclosure_stack: List[str] = []
        in_select_head = False
        expect_constraint_call = False
        prev_is_operand = False
        prev_kw: Optional[str] = None

        while pos < n:
            ch = text[pos]
            in_expr = bool(enclosure_stack and enclosure_stack[-1] == 'PAREN_EXPR')

            # Whitespace
            if ch.isspace():
                ws_m = _WS_RE.match(text, pos)
                assert ws_m is not None
                out.append(ws_m.group(0))
                pos = ws_m.end()
                continue

            # String literals (triple-quoted before single-quoted)
            if ch == '"':
                str_m = _LSTRING2_RE.match(text, pos) or _STRING2_RE.match(text, pos)
                if str_m is not None:
                    matched = str_m.group(0)
                    newlines = "".join(c for c in matched if c in "\r\n")
                    out.append(" " + newlines + " " if newlines else " ")
                    pos = str_m.end()
                    prev_is_operand = True
                    prev_kw = None
                    expect_constraint_call = False
                    continue

            if ch == "'":
                str_m = _LSTRING1_RE.match(text, pos) or _STRING1_RE.match(text, pos)
                if str_m is not None:
                    matched = str_m.group(0)
                    newlines = "".join(c for c in matched if c in "\r\n")
                    out.append(" " + newlines + " " if newlines else " ")
                    pos = str_m.end()
                    prev_is_operand = True
                    prev_kw = None
                    expect_constraint_call = False
                    continue

            # Line comments
            if ch == "#":
                com_m = _COMMENT_RE.match(text, pos)
                assert com_m is not None
                out.append(" ")
                pos = com_m.end()
                continue

            # Full IRIREF vs relational '<' / '<=' operator inside expressions
            if ch == "<":
                if in_expr and prev_is_operand:
                    if text.startswith("<=", pos):
                        out.append("<=")
                        pos += 2
                    else:
                        out.append("<")
                        pos += 1
                    prev_is_operand = False
                    prev_kw = None
                    continue
                iri_m = _IRIREF_RE.match(text, pos)
                if iri_m is not None:
                    out.append(" <IRI> ")
                    pos = iri_m.end()
                    prev_is_operand = True
                    prev_kw = None
                    continue
                if text.startswith("<=", pos):
                    out.append("<=")
                    pos += 2
                else:
                    out.append("<")
                    pos += 1
                prev_is_operand = False
                prev_kw = None
                continue

            # Variables (?var / $var)
            if ch in ("?", "$"):
                var_m = _VAR_RE.match(text, pos)
                if var_m is not None:
                    out.append(" ?VAR ")
                    pos = var_m.end()
                    prev_is_operand = True
                    prev_kw = None
                    expect_constraint_call = False
                    continue

            # Blank node labels (_:label)
            if ch == "_" and pos + 1 < n and text[pos + 1] == ":":
                bn_m = _BNODE_RE.match(text, pos)
                if bn_m is not None:
                    out.append(" ")
                    pos = bn_m.end()
                    prev_is_operand = True
                    prev_kw = None
                    expect_constraint_call = False
                    continue

            # Prefixed names (prefix:local or :local)
            pname_m = _PNAME_RE.match(text, pos)
            if pname_m is not None:
                out.append(" <PNAME> ")
                pos = pname_m.end()
                prev_is_operand = True
                prev_kw = None
                continue

            # Parentheses and braces
            if ch == "(":
                is_expr_paren = (
                    in_expr or in_select_head or expect_constraint_call or (prev_kw in _EXPR_PAREN_KEYWORDS)
                )
                enclosure_stack.append('PAREN_EXPR' if is_expr_paren else 'PAREN_OTHER')
                expect_constraint_call = False
                prev_is_operand = False
                prev_kw = None
                out.append("(")
                pos += 1
                continue

            if ch == ")":
                if enclosure_stack and enclosure_stack[-1] in ('PAREN_EXPR', 'PAREN_OTHER'):
                    enclosure_stack.pop()
                prev_is_operand = True
                prev_kw = None
                expect_constraint_call = False
                out.append(")")
                pos += 1
                continue

            if ch == "{":
                enclosure_stack.append('BRACE')
                in_select_head = False
                expect_constraint_call = False
                prev_is_operand = False
                prev_kw = None
                out.append("{")
                pos += 1
                continue

            if ch == "}":
                if enclosure_stack and enclosure_stack[-1] == 'BRACE':
                    enclosure_stack.pop()
                expect_constraint_call = False
                prev_is_operand = False
                prev_kw = None
                out.append("}")
                pos += 1
                continue

            if ch == "]":
                prev_is_operand = True
                prev_kw = None
                out.append("]")
                pos += 1
                continue

            # Numeric literals
            num_m = _NUMBER_RE.match(text, pos)
            if num_m is not None:
                out.append(num_m.group(0))
                pos = num_m.end()
                prev_is_operand = True
                prev_kw = None
                expect_constraint_call = False
                continue

            # Bare keywords / identifiers
            word_m = _WORD_RE.match(text, pos)
            if word_m is not None:
                word = word_m.group(0)
                out.append(word)
                pos = word_m.end()
                kw_upper = word.upper()
                if kw_upper == 'SELECT':
                    in_select_head = True
                elif kw_upper in ('WHERE', 'FROM'):
                    in_select_head = False
                if kw_upper in _CONSTRAINT_CALL_KEYWORDS:
                    expect_constraint_call = True
                if kw_upper in ('TRUE', 'FALSE'):
                    prev_is_operand = True
                    expect_constraint_call = False
                else:
                    prev_is_operand = False
                prev_kw = kw_upper
                continue

            # Language tags (@en, @en-US)
            if ch == "@":
                lang_m = _LANGTAG_RE.match(text, pos)
                if lang_m is not None:
                    out.append(" ")
                    pos = lang_m.end()
                    prev_is_operand = True
                    prev_kw = None
                    continue

            # Datatype separator ^^ and other operators / punctuation
            if text.startswith("^^", pos):
                out.append("^^")
                pos += 2
                prev_is_operand = False
                prev_kw = None
                continue

            if ch in (";", "."):
                expect_constraint_call = False
            out.append(ch)
            pos += 1
            prev_is_operand = False
            prev_kw = None

        return "".join(out)

    def check_invalid_sparql(self, sparql_text, valuenode=None, extravars=None):
        expanded_text = self._expand_unicode_escapes(sparql_text)
        sanitized_text = self._strip_sparql_non_code(expanded_text)
        has_minus = self.has_minus_regex.search(sanitized_text)
        if has_minus:
            raise ValidationFailure("A SPARQL Constraint must not contain a MINUS clause.")
        has_values = self.has_values_regex.search(sanitized_text)
        if has_values:
            raise ValidationFailure("A SPARQL Constraint must not contain a VALUES clause.")
        has_service = self.has_service_regex.search(sanitized_text)
        if has_service:
            raise ValidationFailure("A SPARQL Constraint must not contain a federated query (SERVICE).")
        potentially_prebound_variables = {'this', 'shapesGraph', 'currentShape'}
        if valuenode is not None:
            potentially_prebound_variables.add('value')
        if extravars is not None and len(extravars) > 0:
            potentially_prebound_variables.update(extravars)
        has_nested_select = self.has_nested_select_regex.search(expanded_text)
        if has_nested_select:
            var_string = has_nested_select.group(1)
            vars = var_string.split()
            if len(vars) == 0:
                raise ValidationFailure("Ill-formed nested SELECT statement found.")
            stripped_vars = [v.lstrip('$?').rstrip() for v in vars]
            if len(stripped_vars) == 1 and stripped_vars[0] == "*":
                raise ValidationFailure(
                    "Using 'SELECT *' in a nested SELECT query does not select potentially pre-bound variables.\n"
                    "See https://github.com/w3c/data-shapes/issues/84."
                )
            for p in potentially_prebound_variables:
                if p not in stripped_vars:
                    # these are optional:
                    if p == "shapesGraph" or p == "currentShape":
                        continue
                    elif p == "this":
                        raise ValidationFailure(
                            "All potentially pre-bound variables must be selected from a nested SELECT query.\n"
                            "Don't forget to include variable `$this` in your SELECT arguments."
                        )
                    else:
                        raise ValidationFailure(
                            "All potentially pre-bound variables must be selected from a nested SELECT query.\n"
                            "Potentially pre-bound variables for this query are: {}.".format(
                                ", ".join(potentially_prebound_variables)
                            )
                        )
        has_as_var = self.has_as_var_regex.search(expanded_text)
        if has_as_var:
            var_name = has_as_var.group(1)
            if var_name in potentially_prebound_variables:
                raise ValidationFailure(
                    "Cannot use AS to re-bind potentially pre-bound variables such as {}".format(var_name)
                )
        return True

    def pre_bind_variables(self, thisnode, valuenode=None, extravars=None):
        new_query_text = "" + self.select_text
        _ = self.check_invalid_sparql(new_query_text, valuenode=valuenode, extravars=extravars)
        init_bindings = {}
        found_this = self.bind_this_regex.search(new_query_text)
        if found_this:
            init_bindings['this'] = thisnode

        if valuenode:
            found_value = self.bind_value_regex.search(new_query_text)
            if found_value:
                init_bindings['value'] = valuenode

        found_cs = self.bind_cs_regex.search(new_query_text)
        if found_cs:
            init_bindings['currentShape'] = self.shape.node
        path = self.shape.path()
        if path:
            path_string = shacl_path_to_sparql_path(self.shape.sg, path, prefixes=self.prefixes)
            new_query_text = self.bind_path_regex.sub(r"\g<1>{}".format(path_string), new_query_text)
        else:
            found_path = self.bind_path_regex.search(new_query_text)
            if found_path:
                raise ReportableRuntimeError(
                    "SPARQL Constraint text has $PATH in it, but no path is known on this Shape."
                )
        # TODO: work out how to get shapesGraph binding from shape.sg
        #  shapes_graph = self.shape.sg
        shapes_graph = False
        if shapes_graph:
            found_sg = self.bind_sg_regex.search(new_query_text)
            if found_sg:
                init_bindings['shapesGraph'] = shapes_graph
        else:
            found_sg = self.bind_sg_regex.search(new_query_text)
            if found_sg:
                raise NotImplementedError(
                    "SPARQL Constraint text has $shapesGraph in it, but Shapes Graph is not currently supported."
                )

        return init_bindings, new_query_text
