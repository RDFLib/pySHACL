# -*- coding: utf-8 -*-
#
"""
https://github.com/RDFLib/pySHACL/issues/342
https://github.com/RDFLib/pySHACL/issues/306
Tests SPARQL property path generation from SHACL paths (parenthesization and prefix shortening).
"""

import pytest
import rdflib
from rdflib.plugins.sparql.parser import parseQuery

import pyshacl
from pyshacl.consts import SH_path
from pyshacl.helper.path_helper import shacl_path_to_sparql_path
from pyshacl.shapes_graph import ShapesGraph

EX_PREFIXES = {"ex": "http://example.org/"}


def _path_from_turtle(path_expr: str, prefixes=None) -> str:
    ttl = f"""\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix sub: <http://example.org/sub/> .

ex:S a sh:PropertyShape ;
    sh:path {path_expr} .
"""
    g = rdflib.Graph().parse(data=ttl, format="turtle")
    sg = ShapesGraph(g)
    path_node = next(g.objects(rdflib.URIRef("http://example.org/S"), SH_path))
    return shacl_path_to_sparql_path(sg, path_node, prefixes=prefixes)


@pytest.mark.parametrize(
    "shacl_path_ttl,expected_sparql",
    [
        ("ex:p", "ex:p"),
        ("[ sh:inversePath ex:p ]", "^ex:p"),
        ("[ sh:zeroOrMorePath ex:p ]", "ex:p*"),
        ("[ sh:zeroOrOnePath ex:p ]", "ex:p?"),
        ("[ sh:oneOrMorePath ex:p ]", "ex:p+"),
        ("( ex:p ex:q )", "ex:p / ex:q"),
        ("[ sh:alternativePath ( ex:p ex:q ) ]", "ex:p | ex:q"),
        # Compound operands inside unary path operators must be parenthesized
        ("[ sh:inversePath [ sh:inversePath ex:p ] ]", "^(^ex:p)"),
        ("[ sh:inversePath [ sh:inversePath [ sh:inversePath ex:p ] ] ]", "^(^(^ex:p))"),
        ("[ sh:zeroOrMorePath [ sh:zeroOrMorePath ex:p ] ]", "(ex:p*)*"),
        ("[ sh:oneOrMorePath [ sh:zeroOrOnePath ex:p ] ]", "(ex:p?)+"),
        ("[ sh:zeroOrOnePath [ sh:oneOrMorePath ex:p ] ]", "(ex:p+)?"),
        ("[ sh:zeroOrMorePath [ sh:inversePath ex:p ] ]", "(^ex:p)*"),
        ("[ sh:zeroOrOnePath [ sh:inversePath ex:p ] ]", "(^ex:p)?"),
        ("[ sh:oneOrMorePath [ sh:inversePath ex:p ] ]", "(^ex:p)+"),
        ("[ sh:inversePath [ sh:oneOrMorePath ex:p ] ]", "^(ex:p+)"),
        ("[ sh:inversePath [ sh:zeroOrMorePath ex:p ] ]", "^(ex:p*)"),
        ("[ sh:inversePath [ sh:zeroOrOnePath ex:p ] ]", "^(ex:p?)"),
        # Sequence/alternative children must not get redundant double parens
        ("[ sh:inversePath ( ex:p ex:q ) ]", "^(ex:p / ex:q)"),
        ("[ sh:inversePath [ sh:alternativePath ( ex:p ex:q ) ] ]", "^(ex:p | ex:q)"),
        ("[ sh:oneOrMorePath [ sh:alternativePath ( ex:p ex:q ) ] ]", "(ex:p | ex:q)+"),
        ("[ sh:zeroOrMorePath ( ex:p ex:q ) ]", "(ex:p / ex:q)*"),
        ("[ sh:zeroOrOnePath ( ex:p ex:q ) ]", "(ex:p / ex:q)?"),
        ("[ sh:zeroOrMorePath [ sh:inversePath ( ex:p ex:q ) ] ]", "(^(ex:p / ex:q))*"),
        ("( [ sh:inversePath [ sh:inversePath ex:p ] ] ex:q )", "^(^ex:p) / ex:q"),
    ],
)
def test_342_shacl_path_to_sparql_path_parenthesization(shacl_path_ttl, expected_sparql):
    result = _path_from_turtle(shacl_path_ttl, prefixes=EX_PREFIXES)
    assert result == expected_sparql
    # Verify the generated path parses cleanly as a SPARQL 1.1 property path
    parseQuery(f"PREFIX ex: <http://example.org/> SELECT ?x ?y WHERE {{ ?x {result} ?y }}")


def test_342_prefix_shortening_longest_match_and_pn_local():
    # Longest matching namespace wins even if shorter namespace appears earlier in dict
    prefixes = {
        "ex": "http://example.org/",
        "sub": "http://example.org/sub/",
    }
    assert _path_from_turtle("<http://example.org/sub/prop>", prefixes=prefixes) == "sub:prop"
    assert _path_from_turtle("<http://example.org/prop>", prefixes=prefixes) == "ex:prop"
    assert _path_from_turtle("<http://example.org/>", prefixes=prefixes) == "ex:"
    assert _path_from_turtle("<http://example.org/a_b-c.1>", prefixes=prefixes) == "ex:a_b-c.1"

    # Local names invalid in unescaped SPARQL PN_LOCAL must fall back to full <IRI>
    only_ex = {"ex": "http://example.org/"}
    assert _path_from_turtle("<http://example.org/sub/prop>", prefixes=only_ex) == "<http://example.org/sub/prop>"
    assert _path_from_turtle("<http://example.org/a#b>", prefixes=only_ex) == "<http://example.org/a#b>"
    assert _path_from_turtle("<http://example.org/a.>", prefixes=only_ex) == "<http://example.org/a.>"
    assert _path_from_turtle("<http://example.org/.a>", prefixes=only_ex) == "<http://example.org/.a>"
    assert _path_from_turtle("<http://example.org/-a>", prefixes=only_ex) == "<http://example.org/-a>"

    # Parenthesized IRI containing parentheses in path should not confuse _is_parenthesized
    assert (
        _path_from_turtle("[ sh:inversePath ( <http://example.org/a(1)> <http://example.org/b> ) ]", prefixes=only_ex)
        == "^(<http://example.org/a(1)> / ex:b)"
    )


@pytest.mark.parametrize(
    "shacl_path_ttl,data_ttl,expected_conforms",
    [
        # Double inverse: :a ex:p :b means :a ^(^ex:p) :b matches (violation from SELECT)
        (
            "[ sh:inversePath [ sh:inversePath ex:p ] ]",
            "ex:a ex:p ex:b .",
            False,
        ),
        (
            "[ sh:inversePath [ sh:inversePath ex:p ] ]",
            "ex:b ex:p ex:a .",
            True,
        ),
        # Nested modifiers: (ex:p*)* and (ex:p?)+
        (
            "[ sh:zeroOrMorePath [ sh:zeroOrMorePath ex:p ] ]",
            "ex:a ex:p ex:b . ex:b ex:p ex:c .",
            False,
        ),
        (
            "[ sh:oneOrMorePath [ sh:zeroOrOnePath ex:p ] ]",
            "ex:a ex:p ex:b .",
            False,
        ),
        # Inverse inside modifier vs modifier inside inverse
        (
            "[ sh:zeroOrMorePath [ sh:inversePath ex:p ] ]",
            "ex:b ex:p ex:a .",
            False,
        ),
        (
            "[ sh:inversePath [ sh:oneOrMorePath ex:p ] ]",
            "ex:b ex:p ex:a .",
            False,
        ),
        # Sequence inside inverse: ^(ex:p / ex:q) traverses q^-1 then p^-1
        # If ex:c ex:p ex:b . ex:b ex:q ex:a . then ex:a ^(ex:p / ex:q) ex:c holds
        (
            "[ sh:inversePath ( ex:p ex:q ) ]",
            "ex:c ex:p ex:b . ex:b ex:q ex:a .",
            False,
        ),
        # If only ex:b ex:p ex:a . ex:b ex:q ex:c . then (^ex:p) / ex:q would match,
        # whereas ^(ex:p / ex:q) MUST NOT match!
        (
            "[ sh:inversePath ( ex:p ex:q ) ]",
            "ex:b ex:p ex:a . ex:b ex:q ex:c .",
            True,
        ),
        # Alternative inside oneOrMorePath
        (
            "[ sh:oneOrMorePath [ sh:alternativePath ( ex:p ex:q ) ] ]",
            "ex:a ex:q ex:b .",
            False,
        ),
        # Slash-containing IRI under declared prefix must emit <IRI>, not broken ex:sub/p
        (
            "[ sh:inversePath <http://example.org/sub/p> ]",
            "ex:b <http://example.org/sub/p> ex:a .",
            False,
        ),
    ],
)
def test_342_sparql_constraint_with_path_variable(shacl_path_ttl, data_ttl, expected_conforms):
    shapes_ttl = f"""\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .

ex:S a sh:NodeShape ;
    sh:targetNode ex:a ;
    sh:property [
        sh:path {shacl_path_ttl} ;
        sh:sparql [
            sh:prefixes [
                sh:declare [ sh:prefix "ex" ; sh:namespace "http://example.org/" ]
            ] ;
            sh:select "SELECT $this ?value WHERE {{ $this $PATH ?value . FILTER(?value != $this) }}" ;
        ] ;
    ] .
"""
    full_data_ttl = f"""\
@prefix ex: <http://example.org/> .
{data_ttl}
"""
    conforms, _, _ = pyshacl.validate(
        full_data_ttl,
        shacl_graph=shapes_ttl,
        data_graph_format="turtle",
        shacl_graph_format="turtle",
    )
    assert conforms is expected_conforms
