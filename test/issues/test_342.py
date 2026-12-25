import pytest
from rdflib import RDF, SH, Graph, Namespace

from pyshacl import validate
from pyshacl.errors import ShapeLoadError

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


@pytest.mark.parametrize('steps', [10, 11, 40])
@pytest.mark.parametrize('inverse', [False, True])
def test_long_sequence_path(steps, inverse):
    graph = Graph()
    for i in range(steps):
        graph.add((EX[f'room{i}'], EX[f'door{i}'], EX[f'room{i + 1}']))
    sequence = '( ' + ' '.join(f'ex:door{i}' for i in range(steps)) + ' )'
    path = f'[ sh:inversePath {sequence} ]' if inverse else sequence
    start, end = (f'room{steps}', 'room0') if inverse else ('room0', f'room{steps}')
    shapes = Graph().parse(
        data=f'''
        @prefix ex: <https://example.org/museum/> .
        @prefix sh: <http://www.w3.org/ns/shacl#> .

        ex:LongSequence
            a sh:PropertyShape ;
            sh:targetNode ex:{start}, ex:painting ;
            sh:path {path} ;
            sh:hasValue ex:{end} .
        ''',
        format='turtle',
    )
    conforms, report, _ = validate(graph, shacl_graph=shapes)

    assert not conforms
    assert isinstance(report, Graph)
    assert set(report.objects(None, SH.focusNode)) == {EX.painting}


def test_looping_sequence_path_is_reported():
    shapes = Graph().parse(
        data='''
        @prefix ex: <https://example.org/museum/> .
        @prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
        @prefix sh: <http://www.w3.org/ns/shacl#> .

        ex:LoopingSequence
            a sh:PropertyShape ;
            sh:targetNode ex:painting ;
            sh:path _:list ;
            sh:minCount 1 .

        _:list rdf:first ex:shownIn ; rdf:rest _:list .
        ''',
        format='turtle',
    )
    with pytest.raises(ShapeLoadError, match='must not contain a loop'):
        validate(Graph().parse(data=MUSEUM_GRAPH, format='turtle'), shacl_graph=shapes)
