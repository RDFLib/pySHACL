# -*- coding: utf-8 -*-
"""Regression tests for per-violation bound messages in SPARQL-based constraint components."""

from typing import Dict, List, Optional, Tuple

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import RDF

from pyshacl import validate
from pyshacl.constraints.sparql.sparql_based_constraint_components import BoundShapeValidatorComponent
from pyshacl.pytypes import SHACLExecutor
from pyshacl.shapes_graph import ShapesGraph

EX = Namespace("http://example.org/")
SH = Namespace("http://www.w3.org/ns/shacl#")


def _extract_result_messages(report_graph: Graph) -> List[Tuple[URIRef, Optional[object], List[str]]]:
    results = []
    for res in report_graph.subjects(RDF.type, SH.ValidationResult):
        focus = next(iter(report_graph.objects(res, SH.focusNode)))
        value = next(iter(report_graph.objects(res, SH.value)), None)
        messages = sorted(str(m) for m in report_graph.objects(res, SH.resultMessage))
        results.append((focus, value, messages))
    return results


def test_ask_validator_node_shape_does_not_accumulate_messages():
    data_ttl = """\
@prefix ex: <http://example.org/> .
ex:itemA a ex:Item .
ex:itemB a ex:Item .
ex:itemC a ex:Item .
"""
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:PrefixCheckComponent a sh:ConstraintComponent ;
    sh:parameter [ sh:path ex:expectedPrefix ; sh:datatype xsd:string ] ;
    sh:validator [
        a sh:SPARQLAskValidator ;
        sh:message "Node {$this} value {?value} does not start with {$expectedPrefix}" ;
        sh:ask "ASK { FILTER(STRSTARTS(STR($value), $expectedPrefix)) }" ;
    ] .

ex:ItemShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    ex:expectedPrefix "http://other.org/" .
"""
    conforms, report_graph, _ = validate(
        data_ttl, shacl_graph=shapes_ttl, data_graph_format="turtle", shacl_graph_format="turtle"
    )
    assert not conforms
    results = _extract_result_messages(report_graph)
    assert len(results) == 3

    by_focus: Dict[URIRef, List[str]] = {focus: msgs for focus, _, msgs in results}
    assert set(by_focus.keys()) == {EX.itemA, EX.itemB, EX.itemC}
    for focus, msgs in by_focus.items():
        assert msgs == [f"Node {focus} value {focus} does not start with http://other.org/"]


def test_ask_validator_property_shape_multiple_values_do_not_accumulate_messages():
    data_ttl = """\
@prefix ex: <http://example.org/> .
ex:itemA a ex:Item ; ex:code "bad1", "bad2" .
ex:itemB a ex:Item ; ex:code "bad3" .
"""
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:PrefixCheckComponent a sh:ConstraintComponent ;
    sh:parameter [ sh:path ex:expectedPrefix ; sh:datatype xsd:string ] ;
    sh:validator [
        a sh:SPARQLAskValidator ;
        sh:message "Value {?value} on {$this} must start with {$expectedPrefix}" ;
        sh:ask "ASK { FILTER(STRSTARTS(STR($value), $expectedPrefix)) }" ;
    ] .

ex:ItemShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    sh:property [
        sh:path ex:code ;
        ex:expectedPrefix "ok" ;
    ] .
"""
    conforms, report_graph, _ = validate(
        data_ttl, shacl_graph=shapes_ttl, data_graph_format="turtle", shacl_graph_format="turtle"
    )
    assert not conforms
    results = _extract_result_messages(report_graph)
    assert len(results) == 3
    for _, _, msgs in results:
        assert len(msgs) == 1

    observed = sorted((focus, msgs[0]) for focus, _, msgs in results)
    expected = sorted(
        [
            (EX.itemA, f"Value bad1 on {EX.itemA} must start with ok"),
            (EX.itemA, f"Value bad2 on {EX.itemA} must start with ok"),
            (EX.itemB, f"Value bad3 on {EX.itemB} must start with ok"),
        ]
    )
    assert observed == expected


def test_select_property_validator_does_not_accumulate_messages():
    data_ttl = """\
@prefix ex: <http://example.org/> .
ex:itemA a ex:Item ; ex:code "bad1", "bad2" .
ex:itemB a ex:Item ; ex:code "bad3", "bad4" .
"""
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:SelectPrefixComponent a sh:ConstraintComponent ;
    sh:parameter [ sh:path ex:expectedPrefix ; sh:datatype xsd:string ] ;
    sh:propertyValidator [
        a sh:SPARQLSelectValidator ;
        sh:message "Property value {?value} on {$this} failed prefix {$expectedPrefix}" ;
        sh:select '''
            SELECT DISTINCT $this ?value
            WHERE {
                $this $PATH ?value .
                FILTER(!STRSTARTS(STR(?value), $expectedPrefix))
            }
        ''' ;
    ] .

ex:ItemShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    sh:property [
        sh:path ex:code ;
        ex:expectedPrefix "ok" ;
    ] .
"""
    conforms, report_graph, _ = validate(
        data_ttl, shacl_graph=shapes_ttl, data_graph_format="turtle", shacl_graph_format="turtle"
    )
    assert not conforms
    results = _extract_result_messages(report_graph)
    assert len(results) == 4
    for focus, val, msgs in results:
        assert val is not None
        assert msgs == [f"Property value {val} on {focus} failed prefix ok"]


def test_select_node_validator_does_not_accumulate_messages():
    data_ttl = """\
@prefix ex: <http://example.org/> .
ex:itemA a ex:Item ; ex:code "bad1" .
ex:itemB a ex:Item ; ex:code "bad2" .
"""
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:SelectNodeComponent a sh:ConstraintComponent ;
    sh:parameter [ sh:path ex:requiredCode ; sh:datatype xsd:string ] ;
    sh:nodeValidator [
        a sh:SPARQLSelectValidator ;
        sh:message "Node {$this} missing required code {$requiredCode}" ;
        sh:prefixes [ sh:declare [ sh:prefix "ex" ; sh:namespace "http://example.org/"^^xsd:anyURI ] ] ;
        sh:select '''
            SELECT DISTINCT $this
            WHERE {
                $this ex:code ?c .
                FILTER NOT EXISTS { $this ex:code $requiredCode }
            }
        ''' ;
    ] .

ex:ItemShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    ex:requiredCode "good" .
"""
    conforms, report_graph, _ = validate(
        data_ttl, shacl_graph=shapes_ttl, data_graph_format="turtle", shacl_graph_format="turtle"
    )
    assert not conforms
    results = _extract_result_messages(report_graph)
    assert len(results) == 2
    by_focus = {focus: msgs for focus, _, msgs in results}
    assert by_focus == {
        EX.itemA: [f"Node {EX.itemA} missing required code good"],
        EX.itemB: [f"Node {EX.itemB} missing required code good"],
    }


def test_repeated_validations_reusing_shapes_graph_do_not_accumulate_messages():
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:AskComponent a sh:ConstraintComponent ;
    sh:parameter [ sh:path ex:expectedAsk ; sh:datatype xsd:string ] ;
    sh:validator [
        a sh:SPARQLAskValidator ;
        sh:message "ASK value {?value} on {$this} != {$expectedAsk}" ;
        sh:ask "ASK { FILTER(STR($value) = $expectedAsk) }" ;
    ] .

ex:SelectComponent a sh:ConstraintComponent ;
    sh:parameter [ sh:path ex:expectedSel ; sh:datatype xsd:string ] ;
    sh:propertyValidator [
        a sh:SPARQLSelectValidator ;
        sh:message "SELECT value {?value} on {$this} != {$expectedSel}" ;
        sh:select '''
            SELECT DISTINCT $this ?value
            WHERE {
                $this $PATH ?value .
                FILTER(STR(?value) != $expectedSel)
            }
        ''' ;
    ] .

ex:ItemShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    sh:property [
        sh:path ex:askCode ;
        ex:expectedAsk "ok" ;
    ] ;
    sh:property [
        sh:path ex:selCode ;
        ex:expectedSel "ok" ;
    ] .
"""
    shapes_raw = Graph().parse(data=shapes_ttl, format="turtle")

    for run_idx in range(3):
        data_ttl = f"""\
@prefix ex: <http://example.org/> .
ex:node{run_idx} a ex:Item ;
    ex:askCode "ask_bad_{run_idx}_a", "ask_bad_{run_idx}_b" ;
    ex:selCode "sel_bad_{run_idx}_a", "sel_bad_{run_idx}_b" .
"""
        data_g = Graph().parse(data=data_ttl, format="turtle")
        conforms, report_graph, _ = validate(data_g, shacl_graph=shapes_raw)
        assert not conforms
        results = _extract_result_messages(report_graph)
        assert len(results) == 4
        for _, _, msgs in results:
            assert len(msgs) == 1
        node_uri = EX[f"node{run_idx}"]
        observed_msgs = sorted(msgs[0] for _, _, msgs in results)
        expected_msgs = sorted(
            [
                f"ASK value ask_bad_{run_idx}_a on {node_uri} != ok",
                f"ASK value ask_bad_{run_idx}_b on {node_uri} != ok",
                f"SELECT value sel_bad_{run_idx}_a on {node_uri} != ok",
                f"SELECT value sel_bad_{run_idx}_b on {node_uri} != ok",
            ]
        )
        assert observed_msgs == expected_msgs


def test_constraint_base_messages_list_is_not_mutated_in_place():
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:AskComponent a sh:ConstraintComponent ;
    sh:parameter [ sh:path ex:expected ; sh:datatype xsd:string ] ;
    sh:validator [
        a sh:SPARQLAskValidator ;
        sh:message "Bound {?value} on {$this}" ;
        sh:ask "ASK { FILTER(STR($value) = $expected) }" ;
    ] .

ex:ItemShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    ex:expected "ok" .
"""
    data_g = Graph().parse(
        data="@prefix ex: <http://example.org/> .\nex:a a ex:Item .\nex:b a ex:Item .\n",
        format="turtle",
    )
    sg = ShapesGraph(Graph().parse(data=shapes_ttl, format="turtle"))
    shape = next(s for s in sg.shapes if s.node == EX.ItemShape)
    custom_constraint = next(iter(shape.find_custom_constraints()))
    component = custom_constraint.make_validator_for_shape(shape)
    assert isinstance(component, BoundShapeValidatorComponent)

    shared_base_messages = [Literal("Component-level message")]

    class _ConstraintProxy:
        def __init__(self, wrapped):
            self._wrapped = wrapped
            self.node = wrapped.node
            self.messages = shared_base_messages

    component.constraint = _ConstraintProxy(component.constraint)
    executor = SHACLExecutor()
    for _ in range(2):
        conforms, reports = component.evaluate(executor, data_g, {EX.a: [EX.a], EX.b: [EX.b]}, [])
        assert not conforms
        assert len(reports) == 2
        assert shared_base_messages == [Literal("Component-level message")]
        for _, _, triples in reports:
            result_msgs = [str(o) for _, p, o in triples if p == SH.resultMessage]
            assert len(result_msgs) == 2
            assert "Component-level message" in result_msgs
