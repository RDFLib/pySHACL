# -*- coding: utf-8 -*-
"""Regression tests for blank-node stringification on Datasets, Oxigraph, and cache scoping."""

import gc

import pytest
from rdflib import RDF, BNode, Dataset, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection

from pyshacl import validate
from pyshacl.consts import SH
from pyshacl.graph_abstraction import DataGraph, has_oxigraph, ox_Store
from pyshacl.rdfutil.stringify import stringify_blank_node, stringify_node

EX = Namespace("http://example.org/")


def test_stringify_empty_bnode_in_dataset_and_rdflib_datagraph():
    b_empty = BNode("empty_node")

    g = Graph()
    assert stringify_node(g, b_empty) == "[ ]"
    assert stringify_blank_node(g, b_empty) == "[ ]"

    ds = Dataset(default_union=True)
    assert stringify_node(ds, b_empty) == "[ ]"

    dg_from_ds = DataGraph.from_rdflib(ds)
    assert stringify_node(dg_from_ds, b_empty) == "[ ]"

    dg_from_g = DataGraph.from_rdflib(g)
    assert stringify_node(dg_from_g, b_empty) == "[ ]"


def test_validate_empty_target_bnode_on_dataset_does_not_raise_lookup_error():
    ds = Dataset(default_union=True)
    ds.default_graph.add((EX.other, EX.prop, Literal("ok")))

    for constraint_ttl in (
        "sh:in ( ex:a ex:b )",
        "sh:hasValue ex:a",
        "sh:property [ sh:path ex:p ; sh:minCount 1 ]",
    ):
        shapes_ttl = f"""
        @prefix sh: <http://www.w3.org/ns/shacl#> .
        @prefix ex: <http://example.org/> .
        ex:TargetEmptyBNodeShape a sh:NodeShape ;
            sh:targetNode _:empty ;
            {constraint_ttl} .
        """
        conforms, report_graph, report_text = validate(
            ds,
            shacl_graph=shapes_ttl,
            shacl_graph_format="turtle",
        )
        assert conforms is False
        assert len(report_graph) > 0
        assert "[ ]" in report_text


def test_stringify_populated_bnode_in_dataset_named_graph():
    ds = Dataset(default_union=True)
    named = ds.graph(EX.graph1)
    outer = BNode("outer_ng")
    inner = BNode("inner_ng")
    named.add((outer, EX.child, inner))
    named.add((inner, EX.label, Literal("nested")))

    out = stringify_node(ds, outer)
    assert 'Literal("nested")' in out
    assert str(EX.child) in out
    assert str(EX.label) in out

    dg = DataGraph.from_rdflib(ds)
    assert stringify_node(dg, outer) == out


@pytest.mark.skipif(not has_oxigraph, reason="pyoxigraph is not installed")
def test_stringify_bnode_on_oxigraph_datagraph():
    from pyoxigraph import BlankNode, DefaultGraph, NamedNode, Quad
    from pyoxigraph import Literal as OxLiteral

    store = ox_Store()
    store.add(Quad(BlankNode("ox_def"), NamedNode(str(EX.p)), OxLiteral("in_default"), DefaultGraph()))
    store.add(Quad(BlankNode("ox_ng"), NamedNode(str(EX.p)), BlankNode("ox_inner"), NamedNode(str(EX.g1))))
    store.add(Quad(BlankNode("ox_inner"), NamedNode(str(EX.q)), OxLiteral("in_named"), NamedNode(str(EX.g1))))
    store.add(Quad(BlankNode("ox_l1"), NamedNode(str(RDF.first)), OxLiteral("first_item"), DefaultGraph()))
    store.add(Quad(BlankNode("ox_l1"), NamedNode(str(RDF.rest)), NamedNode(str(RDF.nil)), DefaultGraph()))

    ox_dg = DataGraph.from_oxigraph_store(store)

    assert stringify_node(ox_dg, BNode("ox_def")) == '[ <http://example.org/p> Literal("in_default") ]'
    assert (
        stringify_node(ox_dg, BNode("ox_ng"))
        == '[ <http://example.org/p> [ <http://example.org/q> Literal("in_named") ] ]'
    )
    assert stringify_node(ox_dg, BNode("ox_l1")) == '( Literal("first_item") )'
    assert stringify_node(ox_dg, BNode("ox_empty")) == "[ ]"

    # Validate end-to-end against Oxigraph store with an empty target BNode
    shapes_ttl = """
    @prefix sh: <http://www.w3.org/ns/shacl#> .
    @prefix ex: <http://example.org/> .
    ex:S a sh:NodeShape ;
        sh:targetNode _:missing ;
        sh:hasValue ex:expected .
    """
    conforms, _, report_text = validate(store, shacl_graph=shapes_ttl, shacl_graph_format="turtle")
    assert conforms is False
    assert "[ ]" in report_text


def test_stringify_blank_node_reflects_in_place_graph_mutations():
    assert not hasattr(stringify_blank_node, "dict_cache")

    g = Graph()
    b = BNode("mutable")
    g.add((b, EX.p, Literal("v1")))

    s1 = stringify_blank_node(g, b)
    assert 'Literal("v1")' in s1
    assert 'Literal("v2")' not in s1

    g.add((b, EX.q, Literal("v2")))
    s2 = stringify_blank_node(g, b)
    assert 'Literal("v1")' in s2
    assert 'Literal("v2")' in s2
    assert stringify_node(g, b) == s2

    g.remove((b, EX.p, Literal("v1")))
    s3 = stringify_blank_node(g, b)
    assert 'Literal("v1")' not in s3
    assert 'Literal("v2")' in s3

    g.remove((b, EX.q, Literal("v2")))
    assert stringify_blank_node(g, b) == "[ ]"


def test_stringify_blank_node_no_stale_output_on_graph_id_reuse():
    seen_ids = set()
    id_reused = False

    for i in range(100):
        g = Graph()
        g_id = id(g)
        if g_id in seen_ids:
            id_reused = True
        seen_ids.add(g_id)

        b = BNode("same_bnode_id")
        val = f"val-{i}"
        g.add((b, EX.p, Literal(val)))

        out_bn = stringify_blank_node(g, b)
        out_node = stringify_node(g, b)
        expected = f'[ <http://example.org/p> Literal("{val}") ]'
        assert out_bn == expected
        assert out_node == expected

        del g
        if i % 10 == 0:
            gc.collect()

    assert id_reused, "Expected Python allocator to reuse at least one Graph id()"


def test_stringify_dag_list_and_cycle_handling():
    g = Graph()
    shared = BNode("shared")
    root = BNode("root")
    g.add((shared, EX.name, Literal("leaf")))
    g.add((root, EX.left, shared))
    g.add((root, EX.right, shared))

    dag_out = stringify_node(g, root)
    assert dag_out.count('Literal("leaf")') == 2

    list_head = BNode("list_head")
    Collection(g, list_head, [Literal("a"), shared])
    list_out = stringify_node(g, list_head)
    assert list_out == '( Literal("a") [ <http://example.org/name> Literal("leaf") ] )'

    # Cyclic blank node must terminate with recursion sentinel
    c1 = BNode("c1")
    c2 = BNode("c2")
    g.add((c1, EX.next, c2))
    g.add((c2, EX.next, c1))
    cyc_out = stringify_node(g, c1)
    assert "<http://recursion.too.deep>" in cyc_out

    # Backwards-compatible positional/keyword calls work with explicit ns_manager
    ns_g = Graph()
    ns_g.bind("ex", EX)
    nb = BNode("nb")
    ns_g.add((nb, EX.p, URIRef(SH.NodeShape)))
    assert stringify_blank_node(ns_g, nb, ns_g.namespace_manager, 0) == "[ ex:p sh:NodeShape ]"
