from rdflib import BNode, Graph, Literal, Namespace

from pyshacl import shacl_rules


def test_js_function_blank_node_argument(tmp_path):
    ex = Namespace("http://example.org/")
    blank = BNode()
    data = Graph()
    data.add((ex.s, ex.p, blank))
    data.add((ex.s, ex.p, ex.o))
    library = tmp_path / "isBlank.js"
    library.write_text("function isBlank($arg) { return $arg.isBlankNode(); }", encoding="utf-8")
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

        ex:isBlank a sh:JSFunction ;
            sh:parameter [ sh:path ex:arg ] ;
            sh:jsLibrary [ sh:jsLibraryURL "%s" ] ;
            sh:jsFunctionName "isBlank" .
    """ % library.as_uri()
    result = shacl_rules(data, shacl_graph=shapes, shacl_graph_format="turtle", inplace=True, js=True)
    assert (blank, ex.blank, Literal(True)) in result
    assert (ex.o, ex.blank, Literal(False)) in result
