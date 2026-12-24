# -*- coding: utf-8 -*-
import pytest
from rdflib import Graph, Literal, Namespace
from rdflib.namespace import XSD

from pyshacl import shacl_rules
from pyshacl.errors import RuleLoadError
from pyshacl.pytypes import SHACLExecutor
from pyshacl.rules import gather_rules
from pyshacl.shapes_graph import ShapesGraph

EX = Namespace("http://example.org/")


def test_triple_rule_apply_preserves_target_and_condition_isolation():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:HasMark a sh:NodeShape ;
        sh:property [
            sh:path ex:marked ;
            sh:hasValue true ;
        ] .

    ex:ChainShape a sh:NodeShape ;
        sh:targetNode ex:n1, ex:n2, ex:n3 ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition ex:HasMark ;
            sh:subject [ sh:path ex:next ] ;
            sh:predicate ex:marked ;
            sh:object true ;
        ] .
    """
    data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:n1 ex:marked true ; ex:next ex:n2 .
    ex:n2 ex:next ex:n3 .
    ex:n3 ex:next ex:n4 .
    """
    # Per SHACL-AF 8.3, triples inferred for one target node inside a single rule
    # execution are not visible when checking other target nodes of the same rule.
    sg = ShapesGraph(Graph().parse(data=shacl_ttl, format="turtle"))
    _ = sg.shapes
    executor = SHACLExecutor(advanced_mode=True, iterate_rules=True)
    rule = next(iter(gather_rules(executor, sg).values()))[0]

    dg_direct = Graph().parse(data=data_ttl, format="turtle")
    added = rule.apply(dg_direct)
    assert added == 1
    assert set(dg_direct.subjects(EX.marked, Literal(True))) == {EX.n1, EX.n2}


def test_shacl_rule_deactivated_false_and_true():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .
    @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

    ex:RuleDeactivatedShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:rule [
            a sh:TripleRule ;
            sh:deactivated "false"^^xsd:boolean ;
            sh:subject sh:this ;
            sh:predicate ex:activeRan ;
            sh:object true ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:deactivated "true"^^xsd:boolean ;
            sh:subject sh:this ;
            sh:predicate ex:deactivatedRan ;
            sh:object true ;
        ] .
    """
    data_ttl = "@prefix ex: <http://example.org/> . ex:a a ex:Thing ."
    out = shacl_rules(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
    )
    assert (EX.a, EX.activeRan, Literal(True)) in out
    assert (EX.a, EX.deactivatedRan, Literal(True)) not in out


@pytest.mark.parametrize(
    "deactivated_clause",
    [
        'sh:deactivated "false" ;',
        "sh:deactivated ex:false ;",
        "sh:deactivated true, false ;",
        'sh:deactivated "abcd"^^<http://www.w3.org/2001/XMLSchema#boolean> ;',
        'sh:deactivated "TRUE"^^<http://www.w3.org/2001/XMLSchema#boolean> ;',
        'sh:deactivated ""^^<http://www.w3.org/2001/XMLSchema#boolean> ;',
    ],
)
def test_shacl_rule_invalid_deactivated_raises_rule_load_error(deactivated_clause):
    shacl_ttl = f"""
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:BadDeactivatedShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:rule [
            a sh:TripleRule ;
            {deactivated_clause}
            sh:subject sh:this ;
            sh:predicate ex:ran ;
            sh:object true ;
        ] .
    """
    data_ttl = "@prefix ex: <http://example.org/> . ex:a a ex:Thing ."
    with pytest.raises(RuleLoadError):
        shacl_rules(
            Graph().parse(data=data_ttl, format="turtle"),
            shacl_graph=shacl_ttl,
            shacl_graph_format="turtle",
        )


def test_shacl_rule_ill_typed_boolean_in_preparsed_graph_raises_rule_load_error():
    sg = Graph().parse(
        data="""
        @prefix ex: <http://example.org/> .
        @prefix sh: <http://www.w3.org/ns/shacl#> .

        ex:BadRule a sh:TripleRule ;
            sh:subject sh:this ;
            sh:predicate ex:ran ;
            sh:object true .

        ex:BadDeactivatedShape a sh:NodeShape ;
            sh:targetNode ex:a ;
            sh:rule ex:BadRule .
        """,
        format="turtle",
    )
    SH = Namespace("http://www.w3.org/ns/shacl#")
    sg.add((EX.BadRule, SH.deactivated, Literal("abcd", datatype=XSD.boolean)))
    dg = Graph().parse(data="@prefix ex: <http://example.org/> . ex:a a ex:Thing .", format="turtle")
    with pytest.raises(RuleLoadError):
        shacl_rules(dg, shacl_graph=sg)


@pytest.mark.parametrize(
    "rule_body,expected_msg",
    [
        ("sh:predicate ex:p ; sh:object ex:o ;", "No sh:subject"),
        ("sh:subject sh:this, ex:s2 ; sh:predicate ex:p ; sh:object ex:o ;", "Too many sh:subject"),
        ("sh:subject sh:this ; sh:object ex:o ;", "No sh:predicate"),
        ("sh:subject sh:this ; sh:predicate ex:p, ex:p2 ; sh:object ex:o ;", "Too many sh:predicate"),
        ("sh:subject sh:this ; sh:predicate ex:p ;", "No sh:object"),
        ("sh:subject sh:this ; sh:predicate ex:p ; sh:object ex:o, ex:o2 ;", "Too many sh:object"),
    ],
)
def test_triple_rule_malformed_raises_rule_load_error(rule_body, expected_msg):
    shacl_ttl = f"""
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:BadRuleShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:rule [
            a sh:TripleRule ;
            {rule_body}
        ] .
    """
    data_ttl = "@prefix ex: <http://example.org/> . ex:a a ex:Thing ."
    with pytest.raises(RuleLoadError, match=expected_msg) as exc_info:
        shacl_rules(
            Graph().parse(data=data_ttl, format="turtle"),
            shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
        )
    assert isinstance(exc_info.value, RuntimeError)
    assert exc_info.value.link == "https://www.w3.org/TR/shacl-af/#TripleRule"
