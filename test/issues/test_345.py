"""
https://github.com/RDFLib/pySHACL/issues/345
"""

import datetime
import json

import pytest
from rdflib import RDF, SH, XSD, Graph, Literal, Namespace

import pyshacl
from pyshacl.rdfutil import compare_literal, order_graph_literal

EX = Namespace("http://example.org/")

ALL_RANGE_COMPONENTS = {
    SH.MinInclusiveConstraintComponent,
    SH.MinExclusiveConstraintComponent,
    SH.MaxInclusiveConstraintComponent,
    SH.MaxExclusiveConstraintComponent,
}

PREFIXES = """\
@prefix ex: <http://example.org/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""


def _result_components(report_graph: Graph):
    components = set()
    for result in report_graph.subjects(RDF.type, SH.ValidationResult):
        for component in report_graph.objects(result, SH.sourceConstraintComponent):
            components.add(component)
    return components


def _range_shapes_ttl(min_bound_ttl: str, max_bound_ttl: str) -> str:
    return f"""{PREFIXES}
ex:Shape a sh:NodeShape ;
    sh:targetNode ex:node ;
    sh:property [
        sh:path ex:val ;
        sh:minInclusive {min_bound_ttl} ;
        sh:minExclusive {min_bound_ttl} ;
        sh:maxInclusive {max_bound_ttl} ;
        sh:maxExclusive {max_bound_ttl} ;
    ] .
"""


def _validate_range_constraints(value_ttl: str, min_bound_ttl: str, max_bound_ttl: str):
    data_ttl = f"{PREFIXES}\nex:node ex:val {value_ttl} .\n"
    return pyshacl.validate(
        data_ttl,
        shacl_graph=_range_shapes_ttl(min_bound_ttl, max_bound_ttl),
        data_graph_format="turtle",
        shacl_graph_format="turtle",
    )


def _property_pair_shapes_ttl(constraint_pred: str) -> str:
    return f"""{PREFIXES}
ex:Shape a sh:NodeShape ;
    sh:targetNode ex:node ;
    sh:property [
        sh:path ex:first ;
        {constraint_pred} ex:second ;
    ] .
"""


def _validate_property_pair(constraint_pred: str, first_ttl: str, second_ttl: str, sparql_mode: bool = False):
    data_ttl = f"{PREFIXES}\nex:node ex:first {first_ttl} ; ex:second {second_ttl} .\n"
    return pyshacl.validate(
        data_ttl,
        shacl_graph=_property_pair_shapes_ttl(constraint_pred),
        data_graph_format="turtle",
        shacl_graph_format="turtle",
        sparql_mode=sparql_mode,
    )


@pytest.mark.parametrize(
    ("value_ttl", "min_bound_ttl", "max_bound_ttl"),
    [
        ('"0"^^xsd:positiveInteger', "1", "10"),
        ('"-5"^^xsd:nonNegativeInteger', "0", "10"),
        ('"2.5"^^xsd:positiveInteger', "1", "10"),
        ('"300"^^xsd:byte', "0", "100"),
        ('"9223372036854775808"^^xsd:long', "0", "10000000000000000000"),
        ('"-9223372036854775809"^^xsd:long', "-10000000000000000000", "0"),
        ('"18446744073709551616"^^xsd:unsignedLong', "0", "20000000000000000000"),
    ],
)
def test_345_ill_typed_derived_integers_fail_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl):
    conforms, report_graph, _ = _validate_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl)
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS


@pytest.mark.parametrize(
    ("value_ttl", "min_bound_ttl", "max_bound_ttl"),
    [
        ('"abc"^^xsd:decimal', "0", "100"),
        ('"abc"^^xsd:decimal', "0.0", "100.0"),
        ('"NaN"^^xsd:decimal', "0", "100"),
        ('"sNaN"^^xsd:decimal', "0", "100"),
        ('"INF"^^xsd:decimal', "0", "100"),
        ('"-INF"^^xsd:decimal', "0", "100"),
        ('"INF"^^xsd:decimal', "0.0", "100.0"),
        ('"-INF"^^xsd:decimal', "0.0", "100.0"),
    ],
)
def test_345_ill_typed_decimal_fails_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl):
    conforms, report_graph, _ = _validate_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl)
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS


def test_345_identical_ill_typed_value_and_bound_fail_range_constraints():
    conforms, report_graph, _ = _validate_range_constraints(
        '"abc"^^xsd:integer', '"abc"^^xsd:integer', '"abc"^^xsd:integer'
    )
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS


@pytest.mark.parametrize(
    ("value_ttl", "min_bound_ttl", "max_bound_ttl"),
    [
        ('"NaN"^^xsd:double', "0", "10"),
        ('"NaN"^^xsd:float', "0", "10"),
        ('"NaN"^^xsd:double', "0.0", "10.0"),
        ('"NaN"^^xsd:float', "0.0", "10.0"),
    ],
)
def test_345_nan_fails_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl):
    conforms, report_graph, _ = _validate_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl)
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS


@pytest.mark.parametrize(
    ("value_ttl", "min_bound_ttl", "max_bound_ttl"),
    [
        ('"b"@en', '"a"', '"z"'),
        ("5", '"2020-01-01"^^xsd:date', '"2020-12-31"^^xsd:date'),
        ("true", "0", "10"),
        ("5", "false", "true"),
        ('"5"^^ex:custom', "0", "10"),
        ('"0A"^^xsd:hexBinary', '"00"^^xsd:hexBinary', '"FF"^^xsd:hexBinary'),
        (
            '"http://example.org/m"^^xsd:anyURI',
            '"http://example.org/a"^^xsd:string',
            '"http://example.org/z"^^xsd:string',
        ),
        ('"http://example.org/m"^^xsd:anyURI', '"http://example.org/a"', '"http://example.org/z"'),
        ('"PT2H"^^xsd:duration', '"PT1H"^^xsd:duration', '"PT3H"^^xsd:duration'),
        ('"P1Y"^^xsd:duration', '"P1Y"^^xsd:duration', '"P1Y"^^xsd:duration'),
        ('"P1Y2D"^^xsd:yearMonthDuration', '"P1Y"^^xsd:yearMonthDuration', '"P2Y"^^xsd:yearMonthDuration'),
        ('"PT1H"^^xsd:yearMonthDuration', '"P0Y"^^xsd:yearMonthDuration', '"P1Y"^^xsd:yearMonthDuration'),
        (
            '"2020-06-15T12:00:00"^^xsd:dateTimeStamp',
            '"2020-01-01T00:00:00Z"^^xsd:dateTimeStamp',
            '"2020-12-31T23:59:59Z"^^xsd:dateTimeStamp',
        ),
        (
            '"2020-06-15T12:00:00"^^xsd:dateTimeStamp',
            '"2020-01-01T00:00:00"^^xsd:dateTime',
            '"2020-12-31T23:59:59"^^xsd:dateTime',
        ),
        (
            '"2020-06-15T12:00:00Z"^^xsd:dateTimeStamp',
            '"2020-01-01T00:00:00"^^xsd:dateTime',
            '"2020-12-31T23:59:59"^^xsd:dateTime',
        ),
    ],
)
def test_345_language_tagged_and_incompatible_datatypes_fail_range_constraints(
    value_ttl, min_bound_ttl, max_bound_ttl
):
    conforms, report_graph, _ = _validate_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl)
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS


@pytest.mark.parametrize(
    ("json_val", "xsd_type", "min_bound_ttl", "max_bound_ttl"),
    [
        (0, "xsd:positiveInteger", "0", "10"),
        (2.5, "xsd:positiveInteger", "1", "10"),
        (-5, "xsd:nonNegativeInteger", "-10", "10"),
        (300, "xsd:byte", "0", "500"),
        (True, "xsd:integer", "0", "10"),
        (0.5, "xsd:boolean", "false", "true"),
        (1, "xsd:date", '"2020-01-01"^^xsd:date', '"2020-12-31"^^xsd:date'),
    ],
)
def test_345_jsonld_ill_typed_native_values_fail(json_val, xsd_type, min_bound_ttl, max_bound_ttl):
    doc = {
        "@context": {
            "ex": "http://example.org/",
            "xsd": "http://www.w3.org/2001/XMLSchema#",
            "val": {"@id": "ex:val", "@type": xsd_type},
            "first": {"@id": "ex:first", "@type": xsd_type},
            "second": {"@id": "ex:second"},
        },
        "@id": "ex:node",
        "val": json_val,
        "first": json_val,
        "second": 100,
    }
    data_graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    conforms, report_graph, _ = pyshacl.validate(
        data_graph,
        shacl_graph=_range_shapes_ttl(min_bound_ttl, max_bound_ttl),
        shacl_graph_format="turtle",
    )
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS

    conforms_lt, report_lt, _ = pyshacl.validate(
        data_graph,
        shacl_graph=_property_pair_shapes_ttl("sh:lessThan"),
        shacl_graph_format="turtle",
    )
    assert not conforms_lt
    assert _result_components(report_lt) == {SH.LessThanConstraintComponent}


@pytest.mark.parametrize(
    ("json_val", "xsd_type", "min_bound_ttl", "max_bound_ttl"),
    [
        (2, "xsd:positiveInteger", "1", "10"),
        (12.5, "xsd:decimal", "1", "20"),
    ],
)
def test_345_jsonld_valid_native_values_conform(json_val, xsd_type, min_bound_ttl, max_bound_ttl):
    doc = {
        "@context": {
            "ex": "http://example.org/",
            "xsd": "http://www.w3.org/2001/XMLSchema#",
            "val": {"@id": "ex:val", "@type": xsd_type},
        },
        "@id": "ex:node",
        "val": json_val,
    }
    data_graph = Graph().parse(data=json.dumps(doc), format="json-ld")
    conforms, _, _ = pyshacl.validate(
        data_graph,
        shacl_graph=_range_shapes_ttl(min_bound_ttl, max_bound_ttl),
        shacl_graph_format="turtle",
    )
    assert conforms


def test_345_programmatic_ill_typed_literals_fail():
    data_graph = Graph()
    ill_pos = Literal(0, datatype=XSD.positiveInteger)
    data_graph.add((EX.node, EX.val, ill_pos))
    data_graph.add((EX.node, EX.first, ill_pos))
    data_graph.add((EX.node, EX.second, Literal(10)))

    conforms, report_graph, _ = pyshacl.validate(
        data_graph,
        shacl_graph=_range_shapes_ttl("-1", "10"),
        shacl_graph_format="turtle",
    )
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS

    conforms_lt, report_lt, _ = pyshacl.validate(
        data_graph,
        shacl_graph=_property_pair_shapes_ttl("sh:lessThan"),
        shacl_graph_format="turtle",
    )
    assert not conforms_lt
    assert _result_components(report_lt) == {SH.LessThanConstraintComponent}

    dt_as_date_graph = Graph()
    dt_as_date_graph.add((EX.node, EX.val, Literal(datetime.datetime(2020, 6, 15, 12, 0), datatype=XSD.date)))
    conforms_dt, report_dt, _ = pyshacl.validate(
        dt_as_date_graph,
        shacl_graph=_range_shapes_ttl('"2020-01-01"^^xsd:date', '"2020-12-31"^^xsd:date'),
        shacl_graph_format="turtle",
    )
    assert not conforms_dt
    assert _result_components(report_dt) == ALL_RANGE_COMPONENTS


@pytest.mark.parametrize("sparql_mode", [False, True])
@pytest.mark.parametrize(
    ("first_ttl", "second_ttl"),
    [
        ('"abc"^^xsd:decimal', "100"),
        ("100", '"0"^^xsd:positiveInteger'),
        ('"abc"^^xsd:decimal', "100.0"),
        ('"NaN"^^xsd:decimal', "100"),
        ('"sNaN"^^xsd:decimal', "100"),
        ('"INF"^^xsd:decimal', "100"),
        ('"-INF"^^xsd:decimal', "100"),
        ('"abc"^^xsd:integer', '"abc"^^xsd:integer'),
        ("true", "10"),
        ('"NaN"^^xsd:double', "10.0"),
        ("ex:nodeA", "10"),
        ('"a"', "ex:nodeB"),
        ("ex:a", "ex:b"),
        ("ex:a", "ex:a"),
        ("[]", "10"),
        ("10", "[]"),
        ("[]", "[]"),
        ('"PT1H"^^xsd:duration', '"PT2H"^^xsd:duration'),
        ('"P1Y"^^xsd:duration', '"P1Y"^^xsd:duration'),
    ],
)
def test_345_less_than_and_ltoe_fail_on_ill_typed_and_incompatible_pairs(first_ttl, second_ttl, sparql_mode):
    conforms_lt, report_lt, _ = _validate_property_pair("sh:lessThan", first_ttl, second_ttl, sparql_mode=sparql_mode)
    assert not conforms_lt
    assert _result_components(report_lt) == {SH.LessThanConstraintComponent}

    conforms_ltoe, report_ltoe, _ = _validate_property_pair(
        "sh:lessThanOrEquals", first_ttl, second_ttl, sparql_mode=sparql_mode
    )
    assert not conforms_ltoe
    assert _result_components(report_ltoe) == {SH.LessThanOrEqualsConstraintComponent}


@pytest.mark.parametrize("sparql_mode", [False, True])
def test_345_less_than_and_ltoe_bnode_with_no_compare_values_conforms(sparql_mode):
    data_ttl = f"{PREFIXES}\nex:node ex:first [] .\n"
    for constraint_pred in ("sh:lessThan", "sh:lessThanOrEquals"):
        conforms, _, _ = pyshacl.validate(
            data_ttl,
            shacl_graph=_property_pair_shapes_ttl(constraint_pred),
            data_graph_format="turtle",
            shacl_graph_format="turtle",
            sparql_mode=sparql_mode,
        )
        assert conforms


@pytest.mark.parametrize("sparql_mode", [False, True])
def test_345_less_than_and_ltoe_valid_pairs(sparql_mode):
    conforms_lt, _, _ = _validate_property_pair(
        "sh:lessThan", '"1"^^xsd:positiveInteger', "2", sparql_mode=sparql_mode
    )
    assert conforms_lt
    conforms_ltoe, _, _ = _validate_property_pair(
        "sh:lessThanOrEquals", '"1"^^xsd:positiveInteger', "2", sparql_mode=sparql_mode
    )
    assert conforms_ltoe

    conforms_eq_lt, report_eq_lt, _ = _validate_property_pair(
        "sh:lessThan", '"5"^^xsd:integer', '"5.0"^^xsd:decimal', sparql_mode=sparql_mode
    )
    assert not conforms_eq_lt
    assert _result_components(report_eq_lt) == {SH.LessThanConstraintComponent}

    conforms_eq_ltoe, _, _ = _validate_property_pair(
        "sh:lessThanOrEquals", '"5"^^xsd:integer', '"5.0"^^xsd:decimal', sparql_mode=sparql_mode
    )
    assert conforms_eq_ltoe


@pytest.mark.parametrize(
    ("value_ttl", "min_bound_ttl", "max_bound_ttl"),
    [
        ('"2"^^xsd:positiveInteger', "1", "10"),
        ('"5.5"^^xsd:decimal', "1", "10"),
        ('"5.0"^^xsd:float', "1", "10"),
        ('"5.0"^^xsd:double', "1", "10"),
        ('"m"', '"a"', '"z"'),
        ('"m"^^xsd:string', '"a"', '"z"'),
        ('"m"^^xsd:normalizedString', '"a"^^xsd:normalizedString', '"z"^^xsd:normalizedString'),
        ('"m"^^xsd:normalizedString', '"a"^^xsd:string', '"z"^^xsd:string'),
        ('"m"^^xsd:token', '"a"^^xsd:token', '"z"^^xsd:token'),
        ('"m"^^xsd:token', '"a"^^xsd:string', '"z"^^xsd:string'),
        ('"en"^^xsd:language', '"de"^^xsd:language', '"fr"^^xsd:language'),
        ('"en"^^xsd:language', '"de"^^xsd:string', '"fr"^^xsd:string'),
        (
            '"http://example.org/m"^^xsd:anyURI',
            '"http://example.org/a"^^xsd:anyURI',
            '"http://example.org/z"^^xsd:anyURI',
        ),
        ('"2020-06-15"^^xsd:date', '"2020-01-01"^^xsd:date', '"2020-12-31"^^xsd:date'),
        ('"12:00:00"^^xsd:time', '"09:00:00"^^xsd:time', '"17:00:00"^^xsd:time'),
        (
            '"2020-06-15T12:00:00Z"^^xsd:dateTime',
            '"2020-01-01T00:00:00Z"^^xsd:dateTime',
            '"2020-12-31T23:59:59Z"^^xsd:dateTime',
        ),
        (
            '"2020-06-15T12:00:00Z"^^xsd:dateTimeStamp',
            '"2020-01-01T00:00:00Z"^^xsd:dateTimeStamp',
            '"2020-12-31T23:59:59Z"^^xsd:dateTimeStamp',
        ),
        (
            '"2020-06-15T12:00:00Z"^^xsd:dateTimeStamp',
            '"2020-01-01T00:00:00Z"^^xsd:dateTime',
            '"2020-12-31T23:59:59+02:00"^^xsd:dateTime',
        ),
        ('"PT2H"^^xsd:dayTimeDuration', '"PT1H"^^xsd:dayTimeDuration', '"PT3H"^^xsd:dayTimeDuration'),
        ('"P2Y"^^xsd:yearMonthDuration', '"P1Y"^^xsd:yearMonthDuration', '"P10Y"^^xsd:yearMonthDuration'),
        ('"-P1Y"^^xsd:yearMonthDuration', '"-P2Y"^^xsd:yearMonthDuration', '"P0Y"^^xsd:yearMonthDuration'),
        ('"P0Y"^^xsd:yearMonthDuration', '"-P1M"^^xsd:yearMonthDuration', '"P1M"^^xsd:yearMonthDuration'),
    ],
)
def test_345_valid_range_comparisons_conform(value_ttl, min_bound_ttl, max_bound_ttl):
    conforms, _, _ = _validate_range_constraints(value_ttl, min_bound_ttl, max_bound_ttl)
    assert conforms


def test_345_year_month_duration_ordering():
    assert (
        compare_literal(Literal("P2Y", datatype=XSD.yearMonthDuration), Literal("P1Y", datatype=XSD.yearMonthDuration))
        == 1
    )
    assert (
        compare_literal(
            Literal("P10Y", datatype=XSD.yearMonthDuration), Literal("P2Y", datatype=XSD.yearMonthDuration)
        )
        == 1
    )
    assert (
        compare_literal(
            Literal("P1Y", datatype=XSD.yearMonthDuration), Literal("P12M", datatype=XSD.yearMonthDuration)
        )
        == 0
    )
    assert (
        compare_literal(
            Literal("-P2Y", datatype=XSD.yearMonthDuration), Literal("-P1Y", datatype=XSD.yearMonthDuration)
        )
        == -1
    )
    assert (
        compare_literal(Literal("P0Y", datatype=XSD.yearMonthDuration), Literal("P1M", datatype=XSD.yearMonthDuration))
        == -1
    )
    assert (
        compare_literal(
            Literal("-P0Y0M", datatype=XSD.yearMonthDuration), Literal("P0M", datatype=XSD.yearMonthDuration)
        )
        == 0
    )

    conforms_ltoe, _, _ = _validate_property_pair(
        "sh:lessThanOrEquals", '"P1Y"^^xsd:yearMonthDuration', '"P12M"^^xsd:yearMonthDuration'
    )
    assert conforms_ltoe
    conforms_lt, report_lt, _ = _validate_property_pair(
        "sh:lessThan", '"P1Y"^^xsd:yearMonthDuration', '"P12M"^^xsd:yearMonthDuration'
    )
    assert not conforms_lt
    assert _result_components(report_lt) == {SH.LessThanConstraintComponent}


@pytest.mark.parametrize(
    ("first_ttl", "second_ttl"),
    [
        ('"0.1"^^xsd:decimal', '"0.1e0"^^xsd:double'),
        ('"0.3"^^xsd:decimal', '"0.3e0"^^xsd:double'),
        ('"0.1"^^xsd:decimal', '"0.1"^^xsd:float'),
        (f'"{2**53 + 1}"^^xsd:integer', f'"{float(2**53)}"^^xsd:double'),
        (f'"{10**400}"^^xsd:integer', '"INF"^^xsd:double'),
    ],
)
def test_345_numeric_type_promotion_equality(first_ttl, second_ttl):
    conforms_ltoe, _, _ = _validate_property_pair("sh:lessThanOrEquals", first_ttl, second_ttl)
    assert conforms_ltoe
    conforms_lt, report_lt, _ = _validate_property_pair("sh:lessThan", first_ttl, second_ttl)
    assert not conforms_lt
    assert _result_components(report_lt) == {SH.LessThanConstraintComponent}


def test_345_valid_inf_boolean_and_datetime_tz_mismatch():
    data_inf = f'{PREFIXES}\nex:node ex:val "INF"^^xsd:double .\n'
    shapes_inf = f"""{PREFIXES}
ex:Shape a sh:NodeShape ;
    sh:targetNode ex:node ;
    sh:property [
        sh:path ex:val ;
        sh:minExclusive 10 ;
    ] .
"""
    conforms, _, _ = pyshacl.validate(
        data_inf, shacl_graph=shapes_inf, data_graph_format="turtle", shacl_graph_format="turtle"
    )
    assert conforms

    data_bool = f"{PREFIXES}\nex:node ex:val false .\n"
    shapes_bool = f"""{PREFIXES}
ex:Shape a sh:NodeShape ;
    sh:targetNode ex:node ;
    sh:property [
        sh:path ex:val ;
        sh:minInclusive false ;
        sh:maxInclusive true ;
        sh:maxExclusive true ;
    ] .
"""
    conforms, _, _ = pyshacl.validate(
        data_bool, shacl_graph=shapes_bool, data_graph_format="turtle", shacl_graph_format="turtle"
    )
    assert conforms

    conforms, report_graph, _ = _validate_range_constraints(
        '"2020-06-15T12:00:00"^^xsd:dateTime',
        '"2020-01-01T00:00:00Z"^^xsd:dateTime',
        '"2020-12-31T23:59:59Z"^^xsd:dateTime',
    )
    assert not conforms
    assert _result_components(report_graph) == ALL_RANGE_COMPONENTS


@pytest.mark.parametrize(
    ("lit1", "lit2"),
    [
        (Literal("c", datatype=XSD.byte), Literal("c", datatype=XSD.byte)),
        (Literal("300", datatype=XSD.byte), Literal("300", datatype=XSD.byte)),
        (Literal("foo", lang="en"), Literal("foo", lang="EN")),
        (Literal("5", datatype=EX.custom), Literal("5", datatype=EX.custom)),
        (Literal("NaN", datatype=XSD.double), Literal("NaN", datatype=XSD.double)),
        (Literal("01", datatype=XSD.integer, normalize=False), Literal("1", datatype=XSD.integer, normalize=False)),
        (Literal("5", datatype=XSD.integer), Literal("5.0", datatype=XSD.decimal)),
        (Literal('<a x="1" y="2"/>', datatype=RDF.XMLLiteral), Literal('<a y="2" x="1"/>', datatype=RDF.XMLLiteral)),
        (
            Literal("0a", datatype=XSD.hexBinary, normalize=False),
            Literal("0A", datatype=XSD.hexBinary, normalize=False),
        ),
        (
            Literal("QUI=", datatype=XSD.base64Binary, normalize=False),
            Literal("Q U I =", datatype=XSD.base64Binary, normalize=False),
        ),
        (
            Literal("P1Y", datatype=XSD.duration, normalize=False),
            Literal("P12M", datatype=XSD.duration, normalize=False),
        ),
        (
            Literal("P1Y", datatype=XSD.yearMonthDuration, normalize=False),
            Literal("P12M", datatype=XSD.yearMonthDuration, normalize=False),
        ),
        (Literal("hello"), Literal("hello", datatype=XSD.string)),
    ],
)
def test_345_order_graph_literal_matches_equal_literals(lit1, lit2):
    g1 = Graph()
    g2 = Graph()
    assert order_graph_literal(g1, lit1, g2, lit2) == 0


@pytest.mark.parametrize(
    ("lit1", "lit2"),
    [
        (Literal("a", datatype=XSD.byte), Literal("b", datatype=XSD.byte)),
        (Literal("foo", lang="en"), Literal("bar", lang="en")),
        (Literal("foo", lang="en"), Literal("foo", lang="fr")),
        (Literal("5", datatype=EX.custom), Literal("6", datatype=EX.custom)),
        (Literal("1", datatype=XSD.integer), Literal("2", datatype=XSD.integer)),
        (Literal("0", datatype=XSD.positiveInteger), Literal("0", datatype=XSD.integer)),
        (Literal("2", datatype=XSD.boolean), Literal(False)),
        (Literal(0, datatype=XSD.positiveInteger), Literal("0", datatype=XSD.integer)),
    ],
)
def test_345_order_graph_literal_returns_nonzero_for_unequal_literals(lit1, lit2):
    g1 = Graph()
    g2 = Graph()
    assert order_graph_literal(g1, lit1, g2, lit2) != 0


def test_345_compare_literal_contract():
    assert compare_literal(Literal(1), Literal(2)) == -1
    assert compare_literal(Literal(2), Literal(1)) == 1
    assert (
        compare_literal(
            Literal("01", datatype=XSD.integer, normalize=False), Literal("1", datatype=XSD.integer, normalize=False)
        )
        == 0
    )
    assert compare_literal(Literal("5", datatype=XSD.integer), Literal("5.0", datatype=XSD.decimal)) == 0
    assert compare_literal(Literal("0.1", datatype=XSD.decimal), Literal("0.1e0", datatype=XSD.double)) == 0
    assert compare_literal(Literal("0.3", datatype=XSD.decimal), Literal("0.3e0", datatype=XSD.double)) == 0
    assert compare_literal(Literal("0.1", datatype=XSD.decimal), Literal("0.1", datatype=XSD.float)) == 0
    assert compare_literal(Literal(2**53 + 1), Literal(float(2**53), datatype=XSD.double)) == 0
    assert compare_literal(Literal(2**53 + 1), Literal(2**53)) == 1
    assert compare_literal(Literal(10**400), Literal("INF", datatype=XSD.double)) == 0
    assert compare_literal(Literal(-(10**400)), Literal("-INF", datatype=XSD.double)) == 0
    assert compare_literal(Literal("9223372036854775807", datatype=XSD.long), Literal(0)) == 1
    assert compare_literal(Literal("-9223372036854775808", datatype=XSD.long), Literal(0)) == -1
    assert compare_literal(Literal("18446744073709551615", datatype=XSD.unsignedLong), Literal(0)) == 1
    assert compare_literal(Literal("a"), Literal("b", datatype=XSD.string)) == -1
    assert compare_literal(Literal("a", datatype=XSD.token), Literal("b", datatype=XSD.string)) == -1
    assert (
        compare_literal(
            Literal("http://example.org/a", datatype=XSD.anyURI), Literal("http://example.org/b", datatype=XSD.anyURI)
        )
        == -1
    )

    incomparable_pairs = [
        (EX.a, Literal(1)),
        (Literal(1), 1),
        (Literal("0", datatype=XSD.positiveInteger), Literal(1)),
        (Literal(0, datatype=XSD.positiveInteger), Literal(1)),
        (Literal("abc", datatype=XSD.decimal), Literal(100)),
        (Literal("NaN", datatype=XSD.decimal), Literal(0)),
        (Literal("INF", datatype=XSD.decimal), Literal(0)),
        (Literal("abc", datatype=XSD.integer), Literal("abc", datatype=XSD.integer)),
        (Literal("NaN", datatype=XSD.double), Literal(0)),
        (Literal("NaN", datatype=XSD.double), Literal("0.0", datatype=XSD.decimal)),
        (Literal("b", lang="en"), Literal("a")),
        (Literal(True), Literal(1)),
        (Literal("5", datatype=EX.custom), Literal(5)),
        (Literal("0A", datatype=XSD.hexBinary), Literal("FF", datatype=XSD.hexBinary)),
        (Literal("http://example.org/a", datatype=XSD.anyURI), Literal("http://example.org/b", datatype=XSD.string)),
        (Literal(123, datatype=XSD.anyURI), Literal("http://example.org/b", datatype=XSD.anyURI)),
        (Literal("PT1H", datatype=XSD.duration), Literal("PT2H", datatype=XSD.duration)),
        (Literal("P1Y", datatype=XSD.dayTimeDuration), Literal("PT1H", datatype=XSD.dayTimeDuration)),
        (Literal("P0Y", datatype=XSD.yearMonthDuration), Literal("PT0S", datatype=XSD.dayTimeDuration)),
        (
            Literal("2020-06-15T12:00:00", datatype=XSD.dateTimeStamp),
            Literal("2020-06-15T12:00:00Z", datatype=XSD.dateTimeStamp),
        ),
    ]
    for left, right in incomparable_pairs:
        with pytest.raises(TypeError):
            compare_literal(left, right)
