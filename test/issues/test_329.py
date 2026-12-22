# -*- coding: utf-8 -*-
"""
https://github.com/RDFLib/pySHACL/issues/329
"""

import pytest
import rdflib

import pyshacl
from pyshacl.errors import ValidationFailure
from pyshacl.helper.sparql_query_helper import SPARQLQueryHelper


def _make_helper(query: str) -> SPARQLQueryHelper:
    return SPARQLQueryHelper(None, rdflib.BNode(), query)


ALLOWED_QUERIES = [
    pytest.param(
        "SELECT $this WHERE { $this ex:inService ?v . }",
        id="prefixed-name-inService",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:CustomerService <http://example.org/a> . }",
        id="prefixed-name-CustomerService-before-iri",
    ),
    pytest.param(
        "SELECT $this WHERE { $this service:foo ?v . }",
        id="prefix-named-service",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:p ?service . }",
        id="question-var-service",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:p $service . }",
        id="dollar-var-service",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <http://example.org/SERVICE> ?v . }",
        id="iri-containing-SERVICE",
    ),
    pytest.param(
        'SELECT $this WHERE { $this ex:label "SERVICE <http://example.org/>" . }',
        id="double-quoted-string-SERVICE",
    ),
    pytest.param(
        'SELECT $this WHERE { $this ex:label "SERVICE <http://example.org/> { ?s ?p ?o }" . }',
        id="double-quoted-string-SERVICE-clause",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:label 'SERVICE <http://example.org/> { ?s ?p ?o }' . }",
        id="single-quoted-string-SERVICE-clause",
    ),
    pytest.param(
        'SELECT $this WHERE { $this ex:label """line1\nSERVICE <http://example.org/> { ?s ?p ?o }\nline3""" . }',
        id="triple-double-quoted-string-SERVICE",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:label '''line1\nMINUS { ?s ?p ?o }\nline3''' . }",
        id="triple-single-quoted-string-MINUS",
    ),
    pytest.param(
        r'SELECT $this WHERE { $this ex:label "escaped \"SERVICE <http://example.org/> { ?s ?p ?o }\"" . }',
        id="escaped-quote-string-SERVICE",
    ),
    pytest.param(
        "SELECT $this WHERE {\n# SERVICE <http://example.org/>\n$this ex:p ?v .\n}",
        id="comment-SERVICE",
    ),
    pytest.param(
        "SELECT $this WHERE {\n# SERVICE <http://example.org/> { ?s ?p ?o }\n$this ex:p ?v .\n}",
        id="comment-SERVICE-clause",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:hasMinus ?v . }",
        id="prefixed-name-hasMinus",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:minus ?v . }",
        id="prefixed-localname-minus",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:p ?minus . }",
        id="question-var-minus",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:p $minus . }",
        id="dollar-var-minus",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <http://example.org/MINUS> ?v . }",
        id="iri-containing-MINUS",
    ),
    pytest.param(
        'SELECT $this WHERE { $this ex:label "MINUS { ?s ?p ?o }" . }',
        id="string-containing-MINUS",
    ),
    pytest.param(
        "SELECT $this WHERE {\n# MINUS { ?s ?p ?o }\n$this ex:p ?v .\n}",
        id="comment-MINUS",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:a ?a ; ex:b ?b ; ex:c ?c . FILTER(?a < ?b && ?b > ?c) $this ex:inService ?v . }",
        id="comparison-operators-with-inService",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:a ?a ; ex:b ?b ; ex:c ?c . FILTER(?a < ?b) . $this ex:inService ?v . FILTER(?b > ?c) }",
        id="inService-between-lt-and-gt-comparisons",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:a ex:foo.minus { $this ex:b ?y } }",
        id="prefixed-name-with-dot-minus-before-group",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:a ex:foo.service <http://example.org/a> }",
        id="prefixed-name-with-dot-service-before-iri",
    ),
    pytest.param(
        "SELECT $this WHERE { FILTER(?x<'a>b' && ?y>'c') $this ex:inService ?v . }",
        id="tight-lt-single-quoted-string-with-gt",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <http://example.org/O'Brien> ?v . }",
        id="iri-containing-apostrophe",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <urn:O'Brien> ?v . }",
        id="urn-iri-containing-apostrophe",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <O'Brien> ?v . FILTER(<O'Brien> != <urn:O'Neil>) }",
        id="relative-iri-containing-apostrophe",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:foo\u00b7MINUS { $this ex:b ?y } }",
        id="prefixed-name-middle-dot-minus",
    ),
    pytest.param(
        r"SELECT $this WHERE { $this ex:a\#b ?v . }",
        id="prefixed-name-escaped-hash",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?VALUES<urn:o> }",
        id="var-named-VALUES-adjacent-to-iri",
    ),
    pytest.param(
        "SELECT $this WHERE { $this $VALUES <urn:o> . $this ?e\u0301\u00b7VALUES ?o . }",
        id="dollar-and-unicode-var-VALUES",
    ),
]


DISALLOWED_SERVICE_QUERIES = [
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . SERVICE <http://example.org/ep> { ?s ?p ?o } }",
        id="service-iri",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . SERVICE<http://example.org/ep>{ ?s ?p ?o } }",
        id="service-iri-no-spaces",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . SERVICE SILENT <http://example.org/ep> { ?s ?p ?o } }",
        id="service-silent-iri",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?ep . SERVICE ?ep { ?s ?p ?o } }",
        id="service-question-var",
    ),
    pytest.param(
        "SELECT $this WHERE { SERVICE?x{ ?s ?p ?o } }",
        id="service-question-var-no-spaces",
    ),
    pytest.param(
        "SELECT $this WHERE { SERVICE$x{ ?s ?p ?o } }",
        id="service-dollar-var-no-spaces",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p $ep . SERVICE $ep { ?s ?p ?o } }",
        id="service-dollar-var",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?ep . SERVICE SILENT ?ep { ?s ?p ?o } }",
        id="service-silent-var",
    ),
    pytest.param(
        "SELECT $this WHERE { SERVICE SILENT?x{ ?s ?p ?o } }",
        id="service-silent-question-var-no-spaces",
    ),
    pytest.param(
        "SELECT $this WHERE { SERVICE SILENT$x{ ?s ?p ?o } }",
        id="service-silent-dollar-var-no-spaces",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . SERVICE ex:ep { ?s ?p ?o } }",
        id="service-prefixed-name",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . SERVICE :ep { ?s ?p ?o } }",
        id="service-empty-prefix-name",
    ),
    pytest.param(
        "SELECT $this WHERE { FILTER(?x<'a>b') SERVICE <http://example.org/ep> { $this ex:p 'ok' } }",
        id="service-after-tight-lt-single-quoted-string-with-gt",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <http://example.org/O'Brien> ?v . SERVICE <http://example.org/ep> { ?s ?p 'o' } }",
        id="service-after-iri-with-apostrophe",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <urn:O'Brien> ?v . SERVICE <http://example.org/ep> { ?s ?p 'o' } }",
        id="service-after-urn-iri-with-apostrophe",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <O'Brien> ?v . SERVICE <http://example.org/ep> { ?s ?p 'o' } }",
        id="service-after-relative-iri-with-apostrophe",
    ),
    pytest.param(
        "SELECT $this WHERE { SERVICE ex:e\u00b7p { $this ?p ?o } }",
        id="service-prefixed-name-middle-dot",
    ),
    pytest.param(
        r"SELECT $this WHERE { $this ex:a\#b ?v . SERVICE <http://example.org/ep> { ?s ?p ?o } }",
        id="service-after-escaped-hash-prefixed-name",
    ),
    pytest.param(
        "SELECT $this WHERE { SERVICE ?e\u0301 { ?s ?p ?o } }",
        id="service-combining-mark-var-endpoint",
    ),
    pytest.param(
        "SELECT $this WHERE { SERVICE $e\u00b71 { ?s ?p ?o } }",
        id="service-middle-dot-dollar-var-endpoint",
    ),
    pytest.param(
        r"SELECT $this WHERE { SERVICE <http://example.org/\u0065p> { ?s ?p ?o } }",
        id="service-unicode-escaped-iri",
    ),
    pytest.param(
        r"SELECT $this WHERE { \u0053ERVICE <http://example.org/ep> { ?s ?p ?o } }",
        id="service-unicode-escaped-keyword",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . service <http://example.org/ep> { ?s ?p ?o } }",
        id="service-lowercase",
    ),
    pytest.param(
        "SELECT $this WHERE {\n# harmless comment\nSERVICE <http://example.org/ep> { ?s ?p ?o }\n}",
        id="service-after-comment-line",
    ),
    pytest.param(
        'SELECT $this WHERE { $this ex:p "http://example.org/#hash" . SERVICE <http://example.org/ep> { ?s ?p ?o } }',
        id="service-after-hash-in-string",
    ),
    pytest.param(
        "SELECT $this WHERE { $this <http://example.org/#hash> ?v . SERVICE <http://example.org/ep> { ?s ?p ?o } }",
        id="service-after-hash-in-iri",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:a ?a ; ex:b ?b ; ex:c ?c . FILTER(?a < ?b) . SERVICE <http://example.org/ep> { ?s ?p ?o } . FILTER(?b > ?c) }",
        id="service-between-lt-and-gt-comparisons",
    ),
]


DISALLOWED_MINUS_QUERIES = [
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . MINUS { ?s ?p ?o } }",
        id="minus-inline",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . MINUS\n{ ?s ?p ?o } }",
        id="minus-newline-brace",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ?p ?o . minus { ?s ?p ?o } }",
        id="minus-lowercase",
    ),
    pytest.param(
        "SELECT $this WHERE {\n# harmless comment\nMINUS { ?s ?p ?o }\n}",
        id="minus-after-comment-line",
    ),
    pytest.param(
        "SELECT $this WHERE { $this ex:a ?x.MINUS { ?s ?p ?o } }",
        id="minus-after-var-dot-no-space",
    ),
    pytest.param(
        "SELECT $this WHERE { FILTER(?x<'a>b') MINUS { $this ex:p 'ok' } }",
        id="minus-after-tight-lt-single-quoted-string-with-gt",
    ),
    pytest.param(
        "SELECT $this WHERE { FILTER(?x<('a>b')) MINUS { $this ex:p 'ok' } }",
        id="minus-after-tight-lt-paren-single-quoted-string-with-gt",
    ),
    pytest.param(
        "SELECT $this WHERE { FILTER(?x<STR('a>b')) MINUS { $this ex:p 'ok' } }",
        id="minus-after-tight-lt-func-single-quoted-string-with-gt",
    ),
    pytest.param(
        "SELECT $this WHERE { FILTER(?x<1&&'a>b') MINUS { $this ex:p 'ok' } }",
        id="minus-after-tight-lt-expr-single-quoted-string-with-gt",
    ),
    pytest.param(
        "SELECT $this WHERE { FILTER(?x<xsd:string('a>b')) MINUS { $this ex:p 'ok' } }",
        id="minus-after-tight-lt-prefixed-func-single-quoted-string-with-gt",
    ),
    pytest.param(
        r"SELECT $this WHERE { $this ?p ?o . \U0000004dINUS { ?s ?p ?o } }",
        id="minus-unicode-escaped-keyword",
    ),
]


def test_329_disallowed_unicode_escaped_values_raises():
    query = r"SELECT $this WHERE { \u0056ALUES ?x { 1 } }"
    helper = _make_helper(query)
    with pytest.raises(ValidationFailure, match="VALUES"):
        helper.check_invalid_sparql(query)


def test_329_direct_regexes_handle_unicode_vars_and_values_var():
    assert SPARQLQueryHelper.has_values_regex.search("SELECT $this WHERE { $this ?VALUES<urn:o> }") is None
    assert SPARQLQueryHelper.has_service_regex.search("SERVICE ?e\u0301 { ?s ?p ?o }") is not None
    assert SPARQLQueryHelper.has_service_regex.search("SERVICE ex:e\u00b7p { $this ?p ?o }") is not None


@pytest.mark.parametrize("query", ALLOWED_QUERIES)
def test_329_allowed_sparql_queries_pass_validation(query: str):
    helper = _make_helper(query)
    assert helper.check_invalid_sparql(query) is True


@pytest.mark.parametrize("query", DISALLOWED_SERVICE_QUERIES)
def test_329_disallowed_service_queries_raise(query: str):
    helper = _make_helper(query)
    with pytest.raises(ValidationFailure, match="SERVICE"):
        helper.check_invalid_sparql(query)


@pytest.mark.parametrize("query", DISALLOWED_MINUS_QUERIES)
def test_329_disallowed_minus_queries_raise(query: str):
    helper = _make_helper(query)
    with pytest.raises(ValidationFailure, match="MINUS"):
        helper.check_invalid_sparql(query)


def test_329_regex_attributes_preserved_for_backwards_compatibility():
    assert hasattr(SPARQLQueryHelper, "has_service_regex")
    assert hasattr(SPARQLQueryHelper, "has_minus_regex")


def test_329_end_to_end_validate_allows_rdf_terms_containing_service_and_minus():
    data_ttl = """\
@prefix ex: <http://example.org/> .
@prefix service: <http://example.org/service/> .

ex:item1
    a ex:Item ;
    ex:inService true ;
    ex:CustomerService <http://example.org/a> ;
    service:foo "bar" ;
    ex:hasMinus false ;
    ex:a 1 ;
    ex:b 2 ;
    ex:c 1 .
"""
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix service: <http://example.org/service/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:ItemShape
    a sh:NodeShape ;
    sh:targetClass ex:Item ;
    sh:sparql [
        a sh:SPARQLConstraint ;
        sh:message "Expected violation from valid SPARQL constraint" ;
        sh:prefixes [
            sh:declare [ sh:prefix "ex" ; sh:namespace "http://example.org/"^^xsd:anyURI ] ;
            sh:declare [ sh:prefix "service" ; sh:namespace "http://example.org/service/"^^xsd:anyURI ] ;
        ] ;
        sh:select '''
            # SERVICE <http://example.org/>
            # MINUS { ?s ?p ?o }
            SELECT $this
            WHERE {
                $this ex:inService ?service ;
                      ex:CustomerService <http://example.org/a> ;
                      service:foo ?foo ;
                      ex:hasMinus ?minus ;
                      ex:a ?a ;
                      ex:b ?b ;
                      ex:c ?c .
                FILTER(?a < ?b && ?b > ?c)
                FILTER("SERVICE <http://example.org/>" != "MINUS { ?s ?p ?o }")
            }
        ''' ;
    ] .
"""
    data_g = rdflib.Graph().parse(data=data_ttl, format="turtle")
    shapes_g = rdflib.Graph().parse(data=shapes_ttl, format="turtle")
    conforms, report_graph, results_text = pyshacl.validate(data_g, shacl_graph=shapes_g)
    assert not conforms
    assert not isinstance(report_graph, ValidationFailure)
    assert "Expected violation from valid SPARQL constraint" in results_text


def test_329_end_to_end_validate_rejects_service_silent():
    data_ttl = """\
@prefix ex: <http://example.org/> .
ex:item1 a ex:Item .
"""
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .

ex:ItemShape
    a sh:NodeShape ;
    sh:targetClass ex:Item ;
    sh:sparql [
        a sh:SPARQLConstraint ;
        sh:select '''
            SELECT $this WHERE {
                SERVICE SILENT <http://example.org/ep> { ?s ?p ?o }
            }
        ''' ;
    ] .
"""
    data_g = rdflib.Graph().parse(data=data_ttl, format="turtle")
    shapes_g = rdflib.Graph().parse(data=shapes_ttl, format="turtle")
    conforms, report_graph, results_text = pyshacl.validate(data_g, shacl_graph=shapes_g)
    assert not conforms
    assert isinstance(report_graph, ValidationFailure)
    assert "SERVICE" in str(report_graph)
