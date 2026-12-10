# -*- coding: utf-8 -*-
#
import datetime
import decimal
import math
from typing import Any, Dict, List, Optional, Tuple

import rdflib
from rdflib import XSD
from rdflib.xsd_datetime import Duration, parse_datetime

from .consts import RDF_first, RDFS_Resource
from .stringify import stringify_node

_INTEGER_BOUNDS: Dict[rdflib.URIRef, Tuple[Optional[int], Optional[int]]] = {
    XSD.integer: (None, None),
    XSD.nonPositiveInteger: (None, 0),
    XSD.negativeInteger: (None, -1),
    XSD.nonNegativeInteger: (0, None),
    XSD.positiveInteger: (1, None),
    XSD.long: (-9223372036854775808, 9223372036854775807),
    XSD.int: (-2147483648, 2147483647),
    XSD.short: (-32768, 32767),
    XSD.byte: (-128, 127),
    XSD.unsignedLong: (0, 18446744073709551615),
    XSD.unsignedInt: (0, 4294967295),
    XSD.unsignedShort: (0, 65535),
    XSD.unsignedByte: (0, 255),
}

_FLOAT_DATATYPES = frozenset((XSD.float, XSD.double))
_NUMERIC_DATATYPES = frozenset(_INTEGER_BOUNDS) | _FLOAT_DATATYPES | frozenset((XSD.decimal,))

_STRING_DATATYPES = frozenset(
    (
        None,
        XSD.string,
        XSD.normalizedString,
        XSD.token,
        XSD.language,
        XSD.NMTOKEN,
        XSD.Name,
        XSD.NCName,
        XSD.ID,
        XSD.IDREF,
        XSD.ENTITY,
    )
)

_DATETIME_DATATYPES = frozenset((XSD.dateTime, XSD.dateTimeStamp))
_ZERO_TIMEDELTA = datetime.timedelta(0)


def compare_blank_node(graph1: rdflib.Graph, bnode1, graph2: rdflib.Graph, bnode2, recursion=0):
    if not isinstance(graph1, rdflib.Graph) or not isinstance(graph2, rdflib.Graph):
        raise RuntimeError("Comparing blank nodes, graph1 and graph2 must must be RDFLib Graphs")
    if not isinstance(bnode1, rdflib.BNode) or not isinstance(bnode2, rdflib.BNode):
        raise RuntimeError("Comparing blank nodes, bnode1 and bnode2 must must be RDFLib BNodes")
    if recursion >= 10:
        return 1  # Cannot compare this deep

    def compare_list(l_node1, l_node2):
        # TODO, determine if lists must be ordered
        list_1_items = list(graph1.items(l_node1))
        list_2_items = list(graph2.items(l_node2))
        if len(list_1_items) > len(list_2_items):
            return 1
        elif len(list_2_items) > len(list_1_items):
            return -1
        eq = 0
        for i1 in list_1_items:
            found = None
            for i2 in list_2_items:
                eq = compare_node(graph1, i1, graph2, i2, recursion=recursion + 1)
                if eq == 0:
                    found = i2
                    break
            if found is not None:
                list_2_items.remove(found)
            else:
                eq = 1
                break
        return eq

    predicates1 = set(graph1.predicates(bnode1))
    predicates2 = set(graph2.predicates(bnode2))
    in_ps1_but_not_in_ps2: List = list()
    in_ps2_but_not_in_ps1: List = list()
    pred_objs_in_bnode1_but_not_bnode2: List = list()
    pred_objs_in_bnode2_but_not_bnode1: List = list()

    def return_eq(direction):
        nonlocal graph1, graph2, recursion, in_ps2_but_not_in_ps1, in_ps1_but_not_in_ps2
        nonlocal pred_objs_in_bnode1_but_not_bnode2, pred_objs_in_bnode2_but_not_bnode1
        if direction == 0:
            return direction
        if recursion <= 1:
            # TODO: Add a way to turn off this wall of text
            if direction < 0:
                print("BNode1 is smaller.")
            else:
                print("BNode1 is larger.")
            print("BNode1:")
            print(stringify_node(graph1, bnode1))
            print("BNode2:")
            print(stringify_node(graph2, bnode2))
            if len(in_ps1_but_not_in_ps2) > 0:
                print("In predicates of BNode1, but not in predicates of BNode2:")
                for p in in_ps1_but_not_in_ps2:
                    print("predicate: {}".format(stringify_node(graph1, p)))
            if len(in_ps2_but_not_in_ps1) > 0:
                print("In predicates of BNode2, but not in predicates of BNode1:")
                for p in in_ps2_but_not_in_ps1:
                    print("predicate: {}".format(stringify_node(graph2, p)))
            if len(pred_objs_in_bnode1_but_not_bnode2) > 0:
                print("In predicate/objects of BNode1, but not in predicate/objects of BNode2:")
                for p, o in pred_objs_in_bnode1_but_not_bnode2:
                    print("predicate: {} object: {}".format(stringify_node(graph1, p), stringify_node(graph1, o)))
            if len(pred_objs_in_bnode2_but_not_bnode1) > 0:
                print("In predicate/objects of BNode2, but not in predicate/objects of BNode1:")
                for p, o in pred_objs_in_bnode2_but_not_bnode1:
                    print("predicate: {} object: {}".format(stringify_node(graph2, p), stringify_node(graph2, o)))
        return direction

    if len(predicates1) < 1 and len(predicates2) < 1:
        return return_eq(0)
    elif len(predicates1) < 1:
        return return_eq(-1)
    elif len(predicates2) < 1:
        return return_eq(1)

    if RDF_first in predicates1 and RDF_first in predicates2:
        return compare_list(bnode1, bnode2)
    elif RDF_first in predicates1:
        return return_eq(1)
    elif RDF_first in predicates2:
        return return_eq(-1)

    bnode1_eq = 0
    for p1 in predicates1:
        if isinstance(p1, rdflib.URIRef):
            if p1 in predicates2:
                o1_list = list(graph1.objects(bnode1, p1))
                o2_list = list(graph2.objects(bnode2, p1))

                for o1 in o1_list:
                    if o1 == RDFS_Resource:
                        continue
                    found = None
                    for o2 in o2_list:
                        eq = compare_node(graph1, o1, graph2, o2, recursion=recursion + 1)
                        if eq == 0:
                            found = o2
                            break
                    if found is not None:
                        o2_list.remove(found)
                    else:
                        pred_objs_in_bnode1_but_not_bnode2.append((p1, o1))

                if len(pred_objs_in_bnode1_but_not_bnode2) > 0:
                    bnode1_eq = 1
            else:
                in_ps1_but_not_in_ps2.append(p1)
                bnode1_eq = 1
        else:
            raise NotImplementedError("Don't know to compare non-uri predicates on a blank node.")

    bnode2_eq = 0
    for p2 in predicates2:
        if isinstance(p2, rdflib.URIRef):
            if p2 in predicates1:
                o1_list = list(graph1.objects(bnode1, p2))
                o2_list = list(graph2.objects(bnode2, p2))

                for o2 in o2_list:
                    if o2 == RDFS_Resource:
                        continue
                    found = None
                    for o1 in o1_list:
                        eq = compare_node(graph2, o2, graph1, o1, recursion=recursion + 1)
                        if eq == 0:
                            found = o1
                            break
                    if found is not None:
                        o1_list.remove(found)
                    else:
                        pred_objs_in_bnode2_but_not_bnode1.append((p2, o2))

                if len(pred_objs_in_bnode2_but_not_bnode1) > 0:
                    bnode2_eq = 1
            else:
                in_ps2_but_not_in_ps1.append(p2)
                bnode2_eq = 1
        else:
            raise NotImplementedError("Don't know to compare non-uri predicates on a blank node.")

    if bnode1_eq == 0 and bnode2_eq == 0:
        return return_eq(0)
    if bnode1_eq == 1 and bnode2_eq == 1:
        return return_eq(2)
    if bnode1_eq == -1 and bnode2_eq == -1:
        return return_eq(-2)
    if bnode1_eq == 1 and bnode2_eq == 0:
        return return_eq(1)
    if bnode1_eq == 0 and bnode2_eq == 1:
        return return_eq(-1)
    if bnode1_eq == 0 and bnode2_eq == -1:
        return return_eq(1)
    if bnode1_eq == -1 and bnode2_eq == 0:
        return return_eq(-1)
    return return_eq(bnode1_eq)


def _to_double(value: Any) -> float:
    try:
        return float(value)
    except OverflowError:
        return math.inf if value > 0 else -math.inf


def _extract_numeric_value(lit: rdflib.Literal) -> Tuple[bool, Any]:
    dt = lit.datatype
    val = lit.value
    if dt is not None and dt in _INTEGER_BOUNDS:
        lo, hi = _INTEGER_BOUNDS[dt]
        if type(val) is int and (lo is None or val >= lo) and (hi is None or val <= hi):
            return True, val
        return False, None
    if dt == XSD.decimal:
        if isinstance(val, decimal.Decimal):
            return (True, val) if val.is_finite() else (False, None)
        if getattr(lit, "ill_typed", None) is None and isinstance(val, (int, float)) and not isinstance(val, bool):
            if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
                return False, None
            return True, decimal.Decimal(val) if isinstance(val, int) else decimal.Decimal(str(val))
        return False, None
    if isinstance(val, (int, float, decimal.Decimal)) and not isinstance(val, bool):
        if isinstance(val, decimal.Decimal) and val.is_snan():
            return False, None
        return True, _to_double(val)
    return False, None


def _extract_datetime_value(lit: rdflib.Literal) -> Tuple[bool, Any]:
    if lit.datatype == XSD.dateTime:
        return (True, lit.value) if isinstance(lit.value, datetime.datetime) else (False, None)
    lexical = str(lit)
    if "T" not in lexical:
        return False, None
    try:
        parsed = parse_datetime(lexical)
    except (ValueError, TypeError):
        return False, None
    if isinstance(parsed, datetime.datetime) and parsed.tzinfo is not None:
        return True, parsed
    return False, None


def _extract_year_month_months(val: Any) -> Tuple[bool, Any]:
    if isinstance(val, Duration) and val.tdelta == _ZERO_TIMEDELTA:
        return True, val.years * 12 + val.months
    if isinstance(val, datetime.timedelta) and val == _ZERO_TIMEDELTA:
        return True, 0
    return False, None


def _extract_ordered_value(lit: rdflib.Literal) -> Tuple[bool, Optional[str], Any]:
    if getattr(lit, "ill_typed", False):
        return True, None, None
    if lit.language is not None:
        return False, None, None
    dt = lit.datatype
    if dt in _NUMERIC_DATATYPES:
        ok, val = _extract_numeric_value(lit)
        return (False, "numeric", val) if ok else (True, None, None)
    if dt in _STRING_DATATYPES:
        return False, "string", str(lit)
    if dt == XSD.anyURI:
        return (False, "anyURI", str(lit)) if isinstance(lit.value, str) else (True, None, None)
    if dt == XSD.boolean:
        return (False, "boolean", lit.value) if isinstance(lit.value, bool) else (True, None, None)
    if dt in _DATETIME_DATATYPES:
        ok, val = _extract_datetime_value(lit)
        return (False, "dateTime", val) if ok else (True, None, None)
    if dt == XSD.date:
        return (False, "date", lit.value) if type(lit.value) is datetime.date else (True, None, None)
    if dt == XSD.time:
        return (False, "time", lit.value) if isinstance(lit.value, datetime.time) else (True, None, None)
    if dt == XSD.dayTimeDuration:
        return (
            (False, "dayTimeDuration", lit.value) if isinstance(lit.value, datetime.timedelta) else (True, None, None)
        )
    if dt == XSD.yearMonthDuration:
        ok, val = _extract_year_month_months(lit.value)
        return (False, "yearMonthDuration", val) if ok else (True, None, None)
    return False, None, None


def _is_ill_typed(lit: rdflib.Literal) -> bool:
    return _extract_ordered_value(lit)[0]


def compare_literal(l1: Any, l2: Any) -> int:
    if not isinstance(l1, rdflib.Literal) or not isinstance(l2, rdflib.Literal):
        raise TypeError(f"Cannot compare non-literal values {l1!r} and {l2!r}.")
    ill1, fam1, v1 = _extract_ordered_value(l1)
    ill2, fam2, v2 = _extract_ordered_value(l2)
    if ill1 or ill2:
        raise TypeError(f"Cannot compare ill-typed literals {l1!r} and {l2!r}.")
    if fam1 is None or fam1 != fam2:
        raise TypeError(f"Literals {l1!r} and {l2!r} are not comparable.")
    if fam1 == "numeric":
        if (isinstance(v1, float) and math.isnan(v1)) or (isinstance(v2, float) and math.isnan(v2)):
            raise TypeError(f"Literals {l1!r} and {l2!r} are not comparable.")
        if l1.datatype in _FLOAT_DATATYPES or l2.datatype in _FLOAT_DATATYPES:
            v1 = _to_double(v1)
            v2 = _to_double(v2)
    if v1 > v2:
        return 1
    if v1 < v2:
        return -1
    if v1 == v2:
        return 0
    raise TypeError(f"Literals {l1!r} and {l2!r} are not comparable.")


def order_graph_literal(graph1: rdflib.Graph, lit1: rdflib.Literal, graph2: rdflib.Graph, lit2: rdflib.Literal):
    if not isinstance(graph1, rdflib.Graph) or not isinstance(graph2, rdflib.Graph):
        raise RuntimeError("Comparing ordered literals, graph1 and graph2 must must be RDFLib Graphs")
    if not isinstance(lit1, rdflib.Literal) or not isinstance(lit2, rdflib.Literal):
        raise RuntimeError("Comparing ordered literals, lit1 and lit2 must must be RDFLib Literals")
    ill1 = _is_ill_typed(lit1)
    ill2 = _is_ill_typed(lit2)
    if ill1 != ill2:
        return 1
    if lit1 == lit2:
        return 0
    if ill1:
        return 1
    try:
        if lit1.eq(lit2):
            return 0
    except (TypeError, NotImplementedError):
        pass
    try:
        return compare_literal(lit1, lit2)
    except (TypeError, NotImplementedError):
        return 1


def compare_node(graph1: rdflib.Graph, node1, graph2: rdflib.Graph, node2, recursion=0):
    if not isinstance(graph1, rdflib.Graph) or not isinstance(graph2, rdflib.Graph):
        raise RuntimeError("Comparing nodes, graph1 and graph2 must must be RDFLib Graphs")
    if not isinstance(node1, rdflib.term.Identifier) or not isinstance(node2, rdflib.term.Identifier):
        raise RuntimeError("Comparing nodes, node1 and node2 must must be RDFLib Identifiers")
    if isinstance(node1, rdflib.Literal) and isinstance(node2, rdflib.Literal):
        order = order_graph_literal(graph1, node1, graph2, node2)
    elif isinstance(node1, rdflib.Literal):
        order = 1  # node1 being a literal is greater
    elif isinstance(node2, rdflib.Literal):
        order = -1  # node2 being a literal is greater
    elif isinstance(node1, rdflib.BNode) and isinstance(node2, rdflib.BNode):
        order = compare_blank_node(graph1, node1, graph2, node2, recursion=recursion + 1)
    elif isinstance(node1, rdflib.BNode):
        order = 1  # node1 being a BNode is greater
    elif isinstance(node2, rdflib.BNode):
        order = -1  # node2 being a BNode is greater
    elif isinstance(node1, rdflib.URIRef) and isinstance(node2, rdflib.URIRef):
        s1 = str(node1)
        s2 = str(node2)
        if s1 > s2:
            order = 1
        elif s2 > s1:
            order = -1
        else:
            order = 0
    else:
        s1 = str(node1)
        s2 = str(node2)
        if s1 > s2:
            order = 1
        elif s2 > s1:
            order = -1
        else:
            order = 0
    return order
