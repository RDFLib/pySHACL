# -*- coding: utf-8 -*-
#
"""
https://github.com/RDFLib/pySHACL/issues/344
"""

from rdflib import BNode, Graph, Literal, Namespace

from pyshacl import shacl_rules


def test_sparql_function_blank_node_argument():
    ex = Namespace("http://example.org/")
    blank = BNode()
    data = Graph()
    data.add((ex.s, ex.p, blank))
    data.add((ex.s, ex.p, ex.o))
    shapes = """
        @prefix ex: <http://example.org/> .
        @prefix sh: <http://www.w3.org/ns/shacl#> .

        ex:Shape a sh:NodeShape ;
            sh:targetNode ex:s ;
            sh:rule [
                a sh:SPARQLRule ;
                sh:construct '''
                    PREFIX ex: <http://example.org/>
                    CONSTRUCT { ?value ex:blank ?flag }
                    WHERE {
                        $this ex:p ?value .
                        BIND(ex:isBlank(?value) AS ?flag)
                    }
                '''
            ] .

        ex:isBlank a sh:SPARQLFunction ;
            sh:parameter [ sh:path ex:arg ] ;
            sh:select "SELECT (isBlank($arg) AS ?result) WHERE {}" .
    """
    result = shacl_rules(data, shacl_graph=shapes, shacl_graph_format="turtle", inplace=True)
    assert (blank, ex.blank, Literal(True)) in result
    assert (ex.o, ex.blank, Literal(False)) in result
