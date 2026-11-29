from rdflib import RDF, SH, Graph, Namespace

from pyshacl import validate

EX = Namespace('https://example.org/museum/')

MUSEUM_GRAPH = '''
@prefix ex: <https://example.org/museum/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .

ex:painting ex:shownIn ex:northExhibition .
ex:northExhibition ex:heldAt ex:northGallery .
ex:sculpture ex:heldAt ex:southExhibition .
ex:southExhibition ex:shownIn ex:southGallery .

ex:InverseSequence
    a sh:PropertyShape ;
    sh:targetNode ex:northGallery, ex:southGallery ;
    sh:path [ sh:inversePath ( ex:shownIn ex:heldAt ) ] ;
    sh:minCount 1 .

ex:ReversedSequence
    a sh:PropertyShape ;
    sh:targetNode ex:northGallery, ex:southGallery ;
    sh:path ( [ sh:inversePath ex:heldAt ] [ sh:inversePath ex:shownIn ] ) ;
    sh:minCount 1 .
'''


def test_inverse_sequence_path_reverses_step_order():
    graph = Graph().parse(data=MUSEUM_GRAPH, format='turtle')
    conforms, report, _ = validate(graph, shacl_graph=graph)

    assert not conforms
    assert isinstance(report, Graph)
    violations = {
        (report.value(result, SH.sourceShape), report.value(result, SH.focusNode))
        for result in report.subjects(RDF.type, SH.ValidationResult)
    }
    assert violations == {
        (EX.InverseSequence, EX.southGallery),
        (EX.ReversedSequence, EX.southGallery),
    }
