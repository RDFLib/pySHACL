# -*- coding: utf-8 -*-
#
"""sh:languageIn follows the basic filtering scheme of the SPARQL langMatches function"""

import pytest
from rdflib import Graph, Literal, Namespace

from pyshacl import validate

EX = Namespace("http://example.org/")

SHAPES = """
@prefix ex: <http://example.org/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .

ex:Shape a sh:NodeShape ;
    sh:targetNode ex:s ;
    sh:property [
        sh:path ex:label ;
        sh:languageIn ( "%s" ) ;
    ] .
"""


@pytest.mark.parametrize(
    "language_range, language_tag, expected",
    [
        ("en", "en", True),
        ("en", "en-US", True),
        ("en", "eng", False),
        ("EN", "en-us", True),
        ("zh-Hant", "zh-Hant", True),
        ("zh-Hant", "zh-Hant-TW", True),
        ("zh-Hant", "zh-hant-tw", True),
        ("zh-Hant", "zh-Hans-CN", False),
        ("zh-Hant", "zh", False),
        ("zh-TW", "zh-Hant-TW", False),
        ("*", "zh-Hant-TW", True),
    ],
)
def test_language_in_ranges(language_range, language_tag, expected):
    data = Graph()
    data.add((EX.s, EX.label, Literal("x", lang=language_tag)))
    query = 'ASK { ?s ?p ?o FILTER langMatches(lang(?o), "%s") }' % language_range
    assert data.query(query).askAnswer is expected

    conforms, _, _ = validate(data, shacl_graph=SHAPES % language_range, shacl_graph_format="turtle")
    assert conforms is expected
