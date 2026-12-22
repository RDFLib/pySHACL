# -*- coding: utf-8 -*-
#
"""
https://github.com/RDFLib/pySHACL/issues/339
Tests xsd:gYear and xsd:gYearMonth comparisons and SHACL value range constraints.
"""

import datetime

import pytest
import rdflib
from rdflib.namespace import XSD

import pyshacl
from pyshacl.rdfutil.compare import _days_before_year, compare_literal, order_graph_literal


def _validate_range(data_ttl: str, shapes_ttl: str) -> bool:
    conforms, _, _ = pyshacl.validate(
        data_ttl,
        shacl_graph=shapes_ttl,
        data_graph_format="turtle",
        shacl_graph_format="turtle",
    )
    return conforms


def test_339_issue_repro_gyear_range():
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:YearShape a sh:NodeShape ;
    sh:targetNode ex:item ;
    sh:property [
        sh:path ex:year ;
        sh:minInclusive "2000"^^xsd:gYear ;
        sh:maxInclusive "2020"^^xsd:gYear ;
    ] .
"""
    valid_data = """\
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:item ex:year "2010"^^xsd:gYear .
"""
    below_data = """\
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:item ex:year "1999"^^xsd:gYear .
"""
    above_data = """\
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:item ex:year "2021"^^xsd:gYear .
"""
    assert _validate_range(valid_data, shapes_ttl) is True
    assert _validate_range(below_data, shapes_ttl) is False
    assert _validate_range(above_data, shapes_ttl) is False


@pytest.mark.parametrize(
    "constraint,bound,value,expected",
    [
        # xsd:gYear across all 4 range constraints
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"2000"^^xsd:gYear', True),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"2001"^^xsd:gYear', True),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"1999"^^xsd:gYear', False),
        ("sh:maxInclusive", '"2020"^^xsd:gYear', '"2020"^^xsd:gYear', True),
        ("sh:maxInclusive", '"2020"^^xsd:gYear', '"2019"^^xsd:gYear', True),
        ("sh:maxInclusive", '"2020"^^xsd:gYear', '"2021"^^xsd:gYear', False),
        ("sh:minExclusive", '"2000"^^xsd:gYear', '"2001"^^xsd:gYear', True),
        ("sh:minExclusive", '"2000"^^xsd:gYear', '"2000"^^xsd:gYear', False),
        ("sh:minExclusive", '"2000"^^xsd:gYear', '"1999"^^xsd:gYear', False),
        ("sh:maxExclusive", '"2020"^^xsd:gYear', '"2019"^^xsd:gYear', True),
        ("sh:maxExclusive", '"2020"^^xsd:gYear', '"2020"^^xsd:gYear', False),
        ("sh:maxExclusive", '"2020"^^xsd:gYear', '"2021"^^xsd:gYear', False),
        # xsd:gYearMonth across all 4 range constraints
        ("sh:minInclusive", '"2020-05"^^xsd:gYearMonth', '"2020-05"^^xsd:gYearMonth', True),
        ("sh:minInclusive", '"2020-05"^^xsd:gYearMonth', '"2020-06"^^xsd:gYearMonth', True),
        ("sh:minInclusive", '"2020-05"^^xsd:gYearMonth', '"2020-04"^^xsd:gYearMonth', False),
        ("sh:maxInclusive", '"2020-05"^^xsd:gYearMonth', '"2020-05"^^xsd:gYearMonth', True),
        ("sh:maxInclusive", '"2020-05"^^xsd:gYearMonth', '"2020-04"^^xsd:gYearMonth', True),
        ("sh:maxInclusive", '"2020-05"^^xsd:gYearMonth', '"2020-06"^^xsd:gYearMonth', False),
        ("sh:minExclusive", '"2020-05"^^xsd:gYearMonth', '"2020-06"^^xsd:gYearMonth', True),
        ("sh:minExclusive", '"2020-05"^^xsd:gYearMonth', '"2020-05"^^xsd:gYearMonth', False),
        ("sh:maxExclusive", '"2020-05"^^xsd:gYearMonth', '"2020-04"^^xsd:gYearMonth', True),
        ("sh:maxExclusive", '"2020-05"^^xsd:gYearMonth', '"2020-05"^^xsd:gYearMonth', False),
        # Negative, year zero, and 5-digit years
        ("sh:minExclusive", '"-0500"^^xsd:gYear', '"-0001"^^xsd:gYear', True),
        ("sh:minExclusive", '"-0001"^^xsd:gYear', '"0000"^^xsd:gYear', True),
        ("sh:minExclusive", '"0000"^^xsd:gYear', '"0001"^^xsd:gYear', True),
        ("sh:maxExclusive", '"10000"^^xsd:gYear', '"9999"^^xsd:gYear', True),
        ("sh:minExclusive", '"9999"^^xsd:gYear', '"10000"^^xsd:gYear', True),
        ("sh:minExclusive", '"-10000-12"^^xsd:gYearMonth', '"-9999-01"^^xsd:gYearMonth', True),
        ("sh:maxExclusive", '"12000-01"^^xsd:gYearMonth', '"11999-12"^^xsd:gYearMonth', True),
        # Timezone comparisons
        ("sh:minInclusive", '"2010Z"^^xsd:gYear', '"2010+00:00"^^xsd:gYear', True),
        ("sh:maxInclusive", '"2010Z"^^xsd:gYear', '"2010-00:00"^^xsd:gYear', True),
        ("sh:maxExclusive", '"2010Z"^^xsd:gYear', '"2010+02:00"^^xsd:gYear', True),
        ("sh:minExclusive", '"2010Z"^^xsd:gYear', '"2010-02:00"^^xsd:gYear', True),
        ("sh:minExclusive", '"2010Z"^^xsd:gYear', '"2010+02:00"^^xsd:gYear', False),
        ("sh:minExclusive", '"2010"^^xsd:gYear', '"2011Z"^^xsd:gYear', True),
        ("sh:maxExclusive", '"2011Z"^^xsd:gYear', '"2010"^^xsd:gYear', True),
        # Indeterminate zoned vs unzoned fails all 4 range constraints
        ("sh:minInclusive", '"2010Z"^^xsd:gYear', '"2010"^^xsd:gYear', False),
        ("sh:maxInclusive", '"2010Z"^^xsd:gYear', '"2010"^^xsd:gYear', False),
        ("sh:minExclusive", '"2010+14:00"^^xsd:gYear', '"2010"^^xsd:gYear', False),
        ("sh:maxExclusive", '"2010-14:00"^^xsd:gYear', '"2010"^^xsd:gYear', False),
        ("sh:minInclusive", '"2010-05Z"^^xsd:gYearMonth', '"2010-05"^^xsd:gYearMonth', False),
        # Cross-type mismatches fail
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"2010-01"^^xsd:gYearMonth', False),
        ("sh:minInclusive", '"2000-01"^^xsd:gYearMonth', '"2010"^^xsd:gYear', False),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"2010"^^xsd:integer', False),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"2010"', False),
        # Ill-typed lexical forms fail
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"99"^^xsd:gYear', False),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"02010"^^xsd:gYear', False),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"+2010"^^xsd:gYear', False),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"2010+14:01"^^xsd:gYear', False),
        ("sh:minInclusive", '"2000"^^xsd:gYear', '"not-a-year"^^xsd:gYear', False),
        ("sh:minInclusive", '"not-a-year"^^xsd:gYear', '"not-a-year"^^xsd:gYear', False),
        ("sh:minInclusive", '"2000-01"^^xsd:gYearMonth', '"2010-13"^^xsd:gYearMonth', False),
        ("sh:minInclusive", '"2000-01"^^xsd:gYearMonth', '"2010-00"^^xsd:gYearMonth', False),
        ("sh:minInclusive", '"2000-01"^^xsd:gYearMonth', '"2010-1"^^xsd:gYearMonth', False),
    ],
)
def test_339_shacl_range_constraints(constraint, bound, value, expected):
    shapes_ttl = f"""\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:S a sh:NodeShape ;
    sh:targetNode ex:a ;
    sh:property [
        sh:path ex:p ;
        {constraint} {bound} ;
    ] .
"""
    data_ttl = f"""\
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:a ex:p {value} .
"""
    assert _validate_range(data_ttl, shapes_ttl) is expected


def test_339_compare_literal_direct_and_timezones():
    # Equal instants
    assert compare_literal(rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal("2010", datatype=XSD.gYear)) == 0
    assert (
        compare_literal(rdflib.Literal("2010Z", datatype=XSD.gYear), rdflib.Literal("2010+00:00", datatype=XSD.gYear))
        == 0
    )
    assert (
        compare_literal(
            rdflib.Literal("2010-03Z", datatype=XSD.gYearMonth),
            rdflib.Literal("2010-03-00:00", datatype=XSD.gYearMonth),
        )
        == 0
    )

    # Positive offset starts earlier in UTC than Z; negative offset starts later
    assert (
        compare_literal(rdflib.Literal("2010+02:00", datatype=XSD.gYear), rdflib.Literal("2010Z", datatype=XSD.gYear))
        == -1
    )
    assert (
        compare_literal(rdflib.Literal("2010-02:00", datatype=XSD.gYear), rdflib.Literal("2010Z", datatype=XSD.gYear))
        == 1
    )
    assert (
        compare_literal(
            rdflib.Literal("2010-06+14:00", datatype=XSD.gYearMonth),
            rdflib.Literal("2010-06-14:00", datatype=XSD.gYearMonth),
        )
        == -1
    )

    # Zoned vs unzoned far apart is comparable
    assert (
        compare_literal(rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal("2011Z", datatype=XSD.gYear)) == -1
    )
    assert (
        compare_literal(rdflib.Literal("2011Z", datatype=XSD.gYear), rdflib.Literal("2010", datatype=XSD.gYear)) == 1
    )
    assert (
        compare_literal(
            rdflib.Literal("2010-02", datatype=XSD.gYearMonth),
            rdflib.Literal("2010-03Z", datatype=XSD.gYearMonth),
        )
        == -1
    )

    # Extreme years (negative, zero, 5+ digits)
    assert (
        compare_literal(rdflib.Literal("-10000", datatype=XSD.gYear), rdflib.Literal("-0001", datatype=XSD.gYear)) == -1
    )
    assert (
        compare_literal(rdflib.Literal("-0001", datatype=XSD.gYear), rdflib.Literal("0000", datatype=XSD.gYear)) == -1
    )
    assert (
        compare_literal(rdflib.Literal("9999", datatype=XSD.gYear), rdflib.Literal("10000", datatype=XSD.gYear)) == -1
    )


@pytest.mark.parametrize(
    "lit1,lit2",
    [
        # Indeterminate zoned vs unzoned
        (rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal("2010Z", datatype=XSD.gYear)),
        (rdflib.Literal("2010Z", datatype=XSD.gYear), rdflib.Literal("2010", datatype=XSD.gYear)),
        (rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal("2010+14:00", datatype=XSD.gYear)),
        (rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal("2010-14:00", datatype=XSD.gYear)),
        (rdflib.Literal("2010-05", datatype=XSD.gYearMonth), rdflib.Literal("2010-05Z", datatype=XSD.gYearMonth)),
        # Cross-type
        (rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal("2010-01", datatype=XSD.gYearMonth)),
        (rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal(2010)),
        (rdflib.Literal("2010", datatype=XSD.gYear), rdflib.Literal("2010")),
        # Ill-typed lexical forms
        (rdflib.Literal("99", datatype=XSD.gYear), rdflib.Literal("2010", datatype=XSD.gYear)),
        (rdflib.Literal("02010", datatype=XSD.gYear), rdflib.Literal("2010", datatype=XSD.gYear)),
        (rdflib.Literal("+2010", datatype=XSD.gYear), rdflib.Literal("2010", datatype=XSD.gYear)),
        (rdflib.Literal("2010\n", datatype=XSD.gYear), rdflib.Literal("2010", datatype=XSD.gYear)),
        (rdflib.Literal("2010z", datatype=XSD.gYear), rdflib.Literal("2010Z", datatype=XSD.gYear)),
        (rdflib.Literal("2010+14:01", datatype=XSD.gYear), rdflib.Literal("2010Z", datatype=XSD.gYear)),
        (rdflib.Literal("2010+02:60", datatype=XSD.gYear), rdflib.Literal("2010Z", datatype=XSD.gYear)),
        (rdflib.Literal("2010-00", datatype=XSD.gYearMonth), rdflib.Literal("2010-01", datatype=XSD.gYearMonth)),
        (rdflib.Literal("2010-13", datatype=XSD.gYearMonth), rdflib.Literal("2010-01", datatype=XSD.gYearMonth)),
        (rdflib.Literal("bad", datatype=XSD.gYear), rdflib.Literal("bad", datatype=XSD.gYear)),
    ],
)
def test_339_compare_literal_raises_type_error(lit1, lit2):
    with pytest.raises(TypeError):
        compare_literal(lit1, lit2)


def test_339_order_graph_literal_safe():
    g = rdflib.Graph()
    assert order_graph_literal(g, rdflib.Literal("2010Z", datatype=XSD.gYear), g, rdflib.Literal("2010+00:00", datatype=XSD.gYear)) == 0
    assert order_graph_literal(g, rdflib.Literal("2010", datatype=XSD.gYear), g, rdflib.Literal("2010Z", datatype=XSD.gYear)) != 0
    assert order_graph_literal(g, rdflib.Literal("2010", datatype=XSD.gYear), g, rdflib.Literal("2010-01", datatype=XSD.gYearMonth)) != 0
    assert order_graph_literal(g, rdflib.Literal("bad", datatype=XSD.gYear), g, rdflib.Literal("2010", datatype=XSD.gYear)) != 0


def test_339_proleptic_gregorian_days_matches_datetime():
    # Year 0000 is a leap year (366 days), so _days_before_year(1) == 366,
    # whereas datetime.date(1, 1, 1).toordinal() == 1 (constant offset 365).
    for y in (1, 2, 4, 5, 100, 101, 400, 401, 1999, 2000, 2001, 2024, 9999):
        assert _days_before_year(y) - 365 == datetime.date(y, 1, 1).toordinal()
    # Verify negative leap years (-4 and -400 are leap; -1 and -100 are not)
    assert _days_before_year(1) - _days_before_year(0) == 366
    assert _days_before_year(0) - _days_before_year(-1) == 365
    assert _days_before_year(-3) - _days_before_year(-4) == 366
    assert _days_before_year(-99) - _days_before_year(-100) == 365
    assert _days_before_year(-399) - _days_before_year(-400) == 366


def test_339_gyear_range_with_owlrl_inference():
    # owlrl registers _strTogYear/_strTogYearMonth into rdflib._toPythonMapping,
    # causing 4-digit unzoned values to cast to Python str while 0000/10000/zoned
    # values remain None. Range constraints must still compare them properly.
    shapes_ttl = """\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:S a sh:NodeShape ;
    sh:targetNode ex:a ;
    sh:property [
        sh:path ex:year ;
        sh:minExclusive "0000"^^xsd:gYear ;
        sh:maxExclusive "10000"^^xsd:gYear ;
        sh:maxExclusive "2011Z"^^xsd:gYear ;
    ] ;
    sh:property [
        sh:path ex:ym ;
        sh:minExclusive "2010-01"^^xsd:gYearMonth ;
        sh:maxExclusive "2010-03Z"^^xsd:gYearMonth ;
    ] .
"""
    data_ttl = """\
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:a ex:year "2010"^^xsd:gYear ;
     ex:ym "2010-02"^^xsd:gYearMonth .
"""
    conforms, _, _ = pyshacl.validate(
        data_ttl,
        shacl_graph=shapes_ttl,
        data_graph_format="turtle",
        shacl_graph_format="turtle",
        inference="owlrl",
    )
    assert conforms is True

