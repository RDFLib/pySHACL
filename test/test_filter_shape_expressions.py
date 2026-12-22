# -*- coding: utf-8 -*-
import pytest
from rdflib import Graph, Literal, Namespace

from pyshacl import shacl_rules, validate
from pyshacl.errors import ReportableRuntimeError, RuleLoadError, ShapeLoadError

EX = Namespace("http://example.org/")


def test_filter_shape_in_sh_expression_conforms_and_fails():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:IsTrueShape a sh:NodeShape ;
        sh:in ( true ) .

    ex:FlagCheckShape a sh:NodeShape ;
        sh:targetClass ex:Item ;
        sh:expression [
            sh:filterShape ex:IsTrueShape ;
            sh:nodes [ sh:path ex:flag ] ;
        ] .
    """
    good_data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:item1 a ex:Item ;
        ex:flag true, false .
    """
    bad_data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:item2 a ex:Item ;
        ex:flag false .
    """
    sg = Graph().parse(data=shacl_ttl, format="turtle")

    conforms, _, _ = validate(Graph().parse(data=good_data_ttl, format="turtle"), shacl_graph=sg, advanced=True)
    assert conforms

    conforms, _, _ = validate(Graph().parse(data=bad_data_ttl, format="turtle"), shacl_graph=sg, advanced=True)
    assert not conforms


def test_filter_shape_in_sh_expression_with_focus_nodes_option():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:FlagCheckShape a sh:NodeShape ;
        sh:targetClass ex:Item ;
        sh:expression [
            sh:filterShape [ sh:in ( true ) ] ;
            sh:nodes [ sh:path ex:flag ] ;
        ] .
    """
    data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:item1 a ex:Item ;
        ex:flag true, false .
    ex:item2 a ex:Item ;
        ex:flag false .
    """
    sg = Graph().parse(data=shacl_ttl, format="turtle")
    dg = Graph().parse(data=data_ttl, format="turtle")

    # Selected item1 conforms only when sh:filterShape actually runs and filters out false
    conforms_selected, _, _ = validate(
        dg,
        shacl_graph=sg,
        advanced=True,
        focus_nodes=["http://example.org/item1"],
    )
    assert conforms_selected is True

    # Without focus_nodes, unselected item2 fails validation
    conforms_all, _, _ = validate(dg, shacl_graph=sg, advanced=True)
    assert conforms_all is False


def test_filter_shape_in_triple_rule_named_and_implicit_shape():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .
    @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

    ex:PositiveIntShape a sh:NodeShape ;
        sh:datatype xsd:integer ;
        sh:minExclusive 0 .

    ex:FilterRuleShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:rule [
            a sh:TripleRule ;
            sh:subject sh:this ;
            sh:predicate ex:posNamed ;
            sh:object [
                sh:filterShape ex:PositiveIntShape ;
                sh:nodes [ sh:path ex:val ] ;
            ] ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:subject sh:this ;
            sh:predicate ex:posImplicit ;
            sh:object [
                sh:filterShape [
                    sh:datatype xsd:integer ;
                    sh:minExclusive 0 ;
                ] ;
                sh:nodes [ sh:path ex:val ] ;
            ] ;
        ] .
    """
    data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:a ex:val 5, -2, 0, "hello", 12 .
    """
    out = shacl_rules(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
    )
    assert set(out.objects(EX.a, EX.posNamed)) == {Literal(5), Literal(12)}
    assert set(out.objects(EX.a, EX.posImplicit)) == {Literal(5), Literal(12)}


def test_filter_shape_implicit_empty_bnode_and_property_shape():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:FilterVariantsShape a sh:NodeShape ;
        sh:targetNode ex:root ;
        sh:rule [
            a sh:TripleRule ;
            sh:subject sh:this ;
            sh:predicate ex:allChildren ;
            sh:object [
                sh:filterShape [] ;
                sh:nodes [ sh:path ex:child ] ;
            ] ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:subject sh:this ;
            sh:predicate ex:highScoreChild ;
            sh:object [
                sh:filterShape [
                    sh:path ex:score ;
                    sh:minInclusive 10 ;
                ] ;
                sh:nodes [ sh:path ex:child ] ;
            ] ;
        ] .
    """
    data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:root ex:child ex:c1, ex:c2 .
    ex:c1 ex:score 15 .
    ex:c2 ex:score 5 .
    """
    out = shacl_rules(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
    )
    assert set(out.objects(EX.root, EX.allChildren)) == {EX.c1, EX.c2}
    assert set(out.objects(EX.root, EX.highScoreChild)) == {EX.c1}


def test_filter_shape_nested_in_union_and_intersection():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:NestedExprShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:expression [
            sh:intersection (
                [
                    sh:filterShape [ sh:in ( true ) ] ;
                    sh:nodes [ sh:path ex:flag1 ] ;
                ]
                [
                    sh:union (
                        [
                            sh:filterShape [ sh:in ( true ) ] ;
                            sh:nodes [ sh:path ex:flag2 ] ;
                        ]
                        [
                            sh:filterShape [ sh:in ( true ) ] ;
                            sh:nodes [ sh:path ex:flag3 ] ;
                        ]
                    ) ;
                ]
            ) ;
        ] .
    """
    data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:a ex:flag1 true, false ;
        ex:flag2 false ;
        ex:flag3 true .
    """
    conforms, _, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
        advanced=True,
    )
    assert conforms


def test_expression_constraint_no_stray_print_on_error(capsys):
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:BrokenExprShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:expression [
            sh:filterShape [ sh:in ( true ) ] ;
        ] .
    """
    data_ttl = "@prefix ex: <http://example.org/> . ex:a a ex:Thing ."
    with pytest.raises(ReportableRuntimeError, match="does not have sh:nodes"):
        validate(
            Graph().parse(data=data_ttl, format="turtle"),
            shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
            advanced=True,
        )
    captured = capsys.readouterr()
    assert captured.out == ""


def test_implicit_untyped_condition_direct_empty_and_rdf_list():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:ConditionRuleShape a sh:NodeShape ;
        sh:targetNode ex:a, ex:b, ex:c ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition [ sh:class ex:Eligible ] ;
            sh:subject sh:this ;
            sh:predicate ex:directMatched ;
            sh:object true ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition [] ;
            sh:subject sh:this ;
            sh:predicate ex:emptyMatched ;
            sh:object true ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition (
                [ sh:class ex:Eligible ]
                [ sh:property [ sh:path ex:score ; sh:minInclusive 10 ] ]
            ) ;
            sh:subject sh:this ;
            sh:predicate ex:listMatched ;
            sh:object true ;
        ] .
    """
    data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:a a ex:Eligible ; ex:score 20 .
    ex:b a ex:Eligible ; ex:score 5 .
    ex:c a ex:Other ; ex:score 20 .
    """
    out = shacl_rules(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
    )
    assert set(out.subjects(EX.directMatched, Literal(True))) == {EX.a, EX.b}
    assert set(out.subjects(EX.emptyMatched, Literal(True))) == {EX.a, EX.b, EX.c}
    assert set(out.subjects(EX.listMatched, Literal(True))) == {EX.a}


def test_use_shapes_with_filter_shape_and_condition():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .
    @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

    ex:ActiveShape a sh:NodeShape ;
        sh:targetNode ex:a, ex:b ;
        sh:expression [
            sh:filterShape [ sh:in ( true ) ] ;
            sh:nodes [ sh:path ex:ok ] ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition ( [ sh:class ex:Eligible ] [] ) ;
            sh:subject sh:this ;
            sh:predicate ex:posVal ;
            sh:object [
                sh:filterShape [
                    sh:datatype xsd:integer ;
                    sh:minExclusive 0 ;
                ] ;
                sh:nodes [ sh:path ex:val ] ;
            ] ;
        ] .

    ex:UnrelatedFailingShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:property [
            sh:path ex:missingRequired ;
            sh:minCount 1 ;
        ] .
    """
    data_ttl = """
    @prefix ex: <http://example.org/> .
    ex:a a ex:Eligible ; ex:ok true ; ex:val 7, -3 .
    ex:b a ex:Other ; ex:ok true ; ex:val 9 .
    """
    sg = Graph().parse(data=shacl_ttl, format="turtle")

    conforms, _, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=sg,
        advanced=True,
        use_shapes=["http://example.org/ActiveShape"],
    )
    assert conforms

    out = shacl_rules(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=sg,
        use_shapes=["http://example.org/ActiveShape"],
    )
    assert set(out.objects(EX.a, EX.posVal)) == {Literal(7)}
    assert set(out.objects(EX.b, EX.posVal)) == set()


def test_recursive_filter_shape_respects_max_validation_depth_in_validate_and_triple_rule():
    recursive_validate_shacl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:LoopFilterShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:expression [
            sh:filterShape ex:LoopFilterShape ;
            sh:nodes sh:this ;
        ] .
    """
    data_ttl = "@prefix ex: <http://example.org/> . ex:a a ex:Thing ."
    with pytest.raises(ReportableRuntimeError, match="Validation path too deep"):
        validate(
            Graph().parse(data=data_ttl, format="turtle"),
            shacl_graph=Graph().parse(data=recursive_validate_shacl, format="turtle"),
            advanced=True,
            max_validation_depth=3,
        )

    # Also verify TripleRule passes self.executor (respecting max_validation_depth & allow_warnings)
    recursive_rule_shacl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:LoopFilter a sh:NodeShape ;
        sh:expression [
            sh:filterShape ex:LoopFilter ;
            sh:nodes sh:this ;
        ] .

    ex:RuleShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:rule [
            a sh:TripleRule ;
            sh:subject sh:this ;
            sh:predicate ex:out ;
            sh:object [
                sh:filterShape ex:LoopFilter ;
                sh:nodes sh:this ;
            ] ;
        ] .
    """
    with pytest.raises(ReportableRuntimeError, match="Validation path too deep"):
        validate(
            Graph().parse(data=data_ttl, format="turtle"),
            shacl_graph=Graph().parse(data=recursive_rule_shacl, format="turtle"),
            advanced=True,
            max_validation_depth=3,
        )

    warn_rule_shacl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:WarnFilter a sh:NodeShape ;
        sh:severity sh:Warning ;
        sh:class ex:Special .

    ex:WarnRuleShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:rule [
            a sh:TripleRule ;
            sh:subject sh:this ;
            sh:predicate ex:tagged ;
            sh:object [
                sh:filterShape ex:WarnFilter ;
                sh:nodes sh:this ;
            ] ;
        ] ;
        sh:property [
            sh:path ex:tagged ;
            sh:minCount 1 ;
        ] .
    """
    # With allow_warnings=True, WarnFilter conforms so the TripleRule infers ex:tagged and validation passes
    conforms_allow, _, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=warn_rule_shacl, format="turtle"),
        advanced=True,
        allow_warnings=True,
    )
    assert conforms_allow is True

    # With allow_warnings=False, WarnFilter rejects ex:a so ex:tagged is not inferred and validation fails
    conforms_deny, _, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=warn_rule_shacl, format="turtle"),
        advanced=True,
        allow_warnings=False,
    )
    assert conforms_deny is False


def test_advanced_false_ignores_inactive_filter_shape_and_condition_dependencies():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:MalformedInactiveFilter
        sh:path ex:p1 ;
        sh:path ex:p2 .

    ex:MalformedInactiveCondition
        sh:path ex:c1 ;
        sh:path ex:c2 .

    ex:CoreShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:property [
            sh:path ex:name ;
            sh:minCount 1 ;
        ] ;
        sh:expression [
            sh:filterShape ex:MalformedInactiveFilter ;
            sh:nodes sh:this ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition ex:MalformedInactiveCondition ;
            sh:subject sh:this ;
            sh:predicate ex:out ;
            sh:object true ;
        ] .
    """
    data_ttl = '@prefix ex: <http://example.org/> . ex:a ex:name "Alice" .'
    sg = Graph().parse(data=shacl_ttl, format="turtle")
    dg = Graph().parse(data=data_ttl, format="turtle")

    conforms_full, _, _ = validate(dg, shacl_graph=sg, advanced=False)
    assert conforms_full is True

    conforms_selected, _, _ = validate(
        dg,
        shacl_graph=sg,
        advanced=False,
        use_shapes=["http://example.org/CoreShape"],
    )
    assert conforms_selected is True


def test_literal_filter_shape_and_condition_are_rejected():
    bad_filter_shacl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:BadFilterShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:expression [
            sh:filterShape "not-a-shape" ;
            sh:nodes [ sh:path ex:flag ] ;
        ] .
    """
    bad_cond_shacl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:BadCondShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition ( "not-a-shape" ) ;
            sh:subject sh:this ;
            sh:predicate ex:derived ;
            sh:object true ;
        ] .
    """
    data_ttl = "@prefix ex: <http://example.org/> . ex:a ex:flag true ."
    dg = Graph().parse(data=data_ttl, format="turtle")

    with pytest.raises(ShapeLoadError, match="sh:filterShape"):
        validate(dg, shacl_graph=Graph().parse(data=bad_filter_shacl, format="turtle"), advanced=True)

    with pytest.raises(RuleLoadError, match="Rule Condition"):
        shacl_rules(dg, shacl_graph=Graph().parse(data=bad_cond_shacl, format="turtle"))


def test_use_shapes_harvests_filter_in_iri_headed_falsey_first_function_args():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .
    @prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

    ex:pickSecond a sh:SPARQLFunction ;
        sh:parameter [
            sh:path ex:arg1 ;
            sh:order 0 ;
        ] ;
        sh:parameter [
            sh:path ex:arg2 ;
            sh:order 1 ;
        ] ;
        sh:returnType xsd:boolean ;
        sh:select "SELECT $arg2 WHERE {}" .

    ex:ArgListHead rdf:first false ;
        rdf:rest (
            [
                sh:filterShape [ sh:in ( true ) ] ;
                sh:nodes [ sh:path ex:flag ] ;
            ]
        ) .

    ex:FnShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:expression [
            ex:pickSecond ex:ArgListHead ;
        ] .
    """
    data_ttl = "@prefix ex: <http://example.org/> . ex:a ex:flag true, false ."
    conforms, _, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shacl_ttl, format="turtle"),
        advanced=True,
        use_shapes=["http://example.org/FnShape"],
    )
    assert conforms is True


def test_use_shapes_enables_advanced_constraints_on_cached_dependencies():
    shacl_ttl = """
    @prefix ex: <http://example.org/> .
    @prefix sh: <http://www.w3.org/ns/shacl#> .

    ex:AlwaysFalseDepShape a sh:NodeShape ;
        sh:targetNode ex:unselectedFailingTarget ;
        sh:expression false .

    ex:OnlyTrueDepShape a sh:NodeShape ;
        sh:targetNode ex:unselectedFailingTarget ;
        sh:expression sh:this .

    ex:CondDepShape a sh:NodeShape ;
        sh:targetNode ex:unselectedFailingTarget ;
        sh:expression [ sh:path ex:mustBeTrue ] .

    ex:RejectingOuterShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:expression [
            sh:filterShape ex:AlwaysFalseDepShape ;
            sh:nodes [ sh:path ex:flag ] ;
        ] .

    ex:AcceptingOuterShape a sh:NodeShape ;
        sh:targetNode ex:a ;
        sh:expression [
            sh:filterShape ex:OnlyTrueDepShape ;
            sh:nodes [ sh:path ex:flag ] ;
        ] ;
        sh:rule [
            a sh:TripleRule ;
            sh:condition ex:CondDepShape ;
            sh:subject sh:this ;
            sh:predicate ex:ruleFired ;
            sh:object true ;
        ] .
    """
    failing_data = """
    @prefix ex: <http://example.org/> .
    ex:a ex:flag true ; ex:mustBeTrue false .
    ex:unselectedFailingTarget ex:mustBeTrue false .
    """
    passing_data = """
    @prefix ex: <http://example.org/> .
    ex:a ex:flag true, false ; ex:mustBeTrue true .
    ex:unselectedFailingTarget ex:mustBeTrue false .
    """
    sg = Graph().parse(data=shacl_ttl, format="turtle")

    # Under use_shapes=[RejectingOuterShape], AlwaysFalseDepShape must evaluate sh:expression false
    conforms_fail, _, _ = validate(
        Graph().parse(data=failing_data, format="turtle"),
        shacl_graph=sg,
        advanced=True,
        use_shapes=["http://example.org/RejectingOuterShape"],
    )
    assert conforms_fail is False

    # Under use_shapes=[AcceptingOuterShape], OnlyTrueDepShape filters out false so ex:a conforms,
    # while unselectedFailingTarget is NOT validated as a top-level shape
    conforms_pass, _, _ = validate(
        Graph().parse(data=passing_data, format="turtle"),
        shacl_graph=sg,
        advanced=True,
        use_shapes=["http://example.org/AcceptingOuterShape"],
    )
    assert conforms_pass is True

    # In shacl_rules with use_shapes, rule condition CondDepShape must also evaluate its sh:expression
    out_fail = shacl_rules(
        Graph().parse(data=failing_data, format="turtle"),
        shacl_graph=sg,
        use_shapes=["http://example.org/AcceptingOuterShape"],
    )
    assert not any(out_fail.triples((EX.a, EX.ruleFired, None)))

    out_pass = shacl_rules(
        Graph().parse(data=passing_data, format="turtle"),
        shacl_graph=sg,
        use_shapes=["http://example.org/AcceptingOuterShape"],
    )
    assert (EX.a, EX.ruleFired, Literal(True)) in out_pass
