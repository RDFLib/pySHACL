from pathlib import Path

from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import SH

from pyshacl import validate
from pyshacl.extras.js.loader import extract_functions


def test_extract_functions_single_line_with_nested_parens_and_braces():
    js = b"""
function check($value) { if ($value.isLiteral()) { return true; } }
var checkVar = function($this, $value) { if ($value.isLiteral()) { return true; } };
const checkConst = function inner($x) { if ($x.isURI()) { return false; } };
let checkLet = function() { if (true) { return true; } };
"""
    fns = extract_functions(js)
    assert fns['check'] == ('$value',)
    assert fns['checkVar'] == ('$this', '$value')
    assert fns['checkConst'] == ('$x',)
    assert fns['checkLet'] == ()
    assert 'inner' not in fns


def test_extract_functions_named_fn_expr_does_not_leak_or_overwrite():
    js = b"""
function helper($a, $b) { return true; }
const wrapper = function helper($x) { return false; };
var another = function leakedName($y) { return true; };
"""
    fns = extract_functions(js)
    assert fns == {
        'helper': ('$a', '$b'),
        'wrapper': ('$x',),
        'another': ('$y',),
    }
    assert 'leakedName' not in fns


def test_extract_functions_multiline_and_empty_params():
    js = b"""
function multi(
    $this, // focus node
    $value /* value node */
) {
    return $value.isLiteral();
}
var multiExpr = function (
    $a ,
    $b ,
) {
    return true;
};
function emptyParens() { return true; }
function whitespaceParens(   ) { return true; }
function multilineEmpty(
) { return true; }
"""
    fns = extract_functions(js)
    assert fns['multi'] == ('$this', '$value')
    assert fns['multiExpr'] == ('$a', '$b')
    assert fns['emptyParens'] == ()
    assert fns['whitespaceParens'] == ()
    assert fns['multilineEmpty'] == ()


def test_extract_functions_ignores_commented_out_declarations_and_string_literals():
    js = b"""
var pred = "http://example.org/ex#prop"; function realFn($this) {
    var fake1 = "function realFn($wrongString) { return false; }";
    var fake2 = 'function phantomFromString($z) { return false; }';
    var fake3 = `var phantomTemplate = function($w) { return false; };`;
    return true;
}
var other = '/* not a comment */';
// function realFn($wrongLineComment) { return false; }
/*
 * function realFn($wrongBlockComment) { return false; }
 * var ghostFn = function($x) { return false; };
 */
// var ghostVar = function($y) { return false; };
"""
    fns = extract_functions(js)
    assert fns == {'realFn': ('$this',)}
    assert 'ghostFn' not in fns
    assert 'ghostVar' not in fns
    assert 'phantomFromString' not in fns
    assert 'phantomTemplate' not in fns


def test_e2e_js_single_line_multiline_and_commented_duplicate(tmp_path: Path):
    js_file = tmp_path / "constraints.js"
    js_file.write_text(
        """\
var EX_VAL = TermFactory.namedNode("http://example.org/val");

function singleLineCheck($this) { var it = $data.find($this, EX_VAL, null); for (var t = it.next(); t; t = it.next()) { if (!t.object.isLiteral()) { return false; } } return true; }
// function singleLineCheck($corrupted) { return true; }
/* function singleLineCheck($alsoCorrupted) { return true; } */

function multiLineCheck(
    $this
) {
    var it = $data.find($this, EX_VAL, null);
    for (var t = it.next(); t; t = it.next()) {
        if (!t.object.isLiteral()) {
            return false;
        }
    }
    return true;
}
""",
        encoding="utf-8",
    )
    js_uri = js_file.as_uri()
    shapes_ttl = f"""\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:SingleLineShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    sh:js [
        a sh:JSConstraint ;
        sh:message "Single-line check failed." ;
        sh:jsLibrary [ sh:jsLibraryURL "{js_uri}"^^xsd:anyURI ] ;
        sh:jsFunctionName "singleLineCheck" ;
    ] ;
    sh:js [
        a sh:JSConstraint ;
        sh:message "Multi-line check failed." ;
        sh:jsLibrary [ sh:jsLibraryURL "{js_uri}"^^xsd:anyURI ] ;
        sh:jsFunctionName "multiLineCheck" ;
    ] .
"""
    data_ttl = """\
@prefix ex: <http://example.org/> .

ex:good a ex:Item ;
    ex:val "hello" .

ex:bad a ex:Item ;
    ex:val ex:notALiteral .
"""
    conforms, report_graph, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shapes_ttl, format="turtle"),
        advanced=True,
        js=True,
    )
    assert not conforms
    results = list(report_graph.objects(None, SH.result))
    assert len(results) == 2
    messages = {str(report_graph.value(r, SH.resultMessage)) for r in results}
    assert messages == {"Single-line check failed.", "Multi-line check failed."}
    focus_nodes = {report_graph.value(r, SH.focusNode) for r in results}
    assert focus_nodes == {URIRef("http://example.org/bad")}


def test_e2e_js_target_accepts_blank_nodes_and_literals(tmp_path: Path):
    js_file = tmp_path / "targets.js"
    js_file.write_text(
        """\
var RDF_TYPE = TermFactory.namedNode("http://www.w3.org/1999/02/22-rdf-syntax-ns#type");
var EX_THING = TermFactory.namedNode("http://example.org/Thing");
var EX_TAG = TermFactory.namedNode("http://example.org/tag");

function findThingSubjects() {
    var spo = $data.find(null, RDF_TYPE, EX_THING);
    var accum = [];
    for (var t = spo.next(); t; t = spo.next()) {
        accum.push(t.subject);
    }
    return accum;
}

function findTagObjects() {
    var spo = $data.find(null, EX_TAG, null);
    var accum = [];
    for (var t = spo.next(); t; t = spo.next()) {
        accum.push(t.object);
    }
    return accum;
}
""",
        encoding="utf-8",
    )
    js_uri = js_file.as_uri()
    shapes_ttl = f"""\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:ThingShape a sh:NodeShape ;
    sh:target [
        a sh:JSTarget ;
        sh:jsFunctionName "findThingSubjects" ;
        sh:jsLibrary [ sh:jsLibraryURL "{js_uri}"^^xsd:anyURI ] ;
    ] ;
    sh:property [
        sh:path ex:name ;
        sh:minCount 1 ;
    ] .

ex:TagLiteralShape a sh:NodeShape ;
    sh:target [
        a sh:JSTarget ;
        sh:jsFunctionName "findTagObjects" ;
        sh:jsLibrary [ sh:jsLibraryURL "{js_uri}"^^xsd:anyURI ] ;
    ] ;
    sh:datatype xsd:integer .
"""
    data_ttl = """\
@prefix ex: <http://example.org/> .

_:blankInvalid a ex:Thing .
_:blankValid a ex:Thing ;
    ex:name "Valid Blank" .
ex:uriValid a ex:Thing ;
    ex:name "Valid URI" ;
    ex:tag "not-an-int" .
"""
    conforms, report_graph, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shapes_ttl, format="turtle"),
        advanced=True,
        js=True,
    )
    assert not conforms
    focus_nodes = [report_graph.value(r, SH.focusNode) for r in report_graph.objects(None, SH.result)]
    assert any(isinstance(n, BNode) for n in focus_nodes)
    assert Literal("not-an-int") in focus_nodes
    assert len(focus_nodes) == 2


def test_e2e_js_target_type_accepts_blank_nodes(tmp_path: Path):
    js_file = tmp_path / "target_type.js"
    js_file.write_text(
        """\
var EX_IN_GROUP = TermFactory.namedNode("http://example.org/inGroup");

function findInGroup($group) {
    var spo = $data.find(null, EX_IN_GROUP, $group);
    var accum = [];
    for (var t = spo.next(); t; t = spo.next()) {
        accum.push(t.subject);
    }
    return accum;
}
""",
        encoding="utf-8",
    )
    js_uri = js_file.as_uri()
    shapes_ttl = f"""\
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:InGroupTargetType a sh:JSTargetType ;
    rdfs:subClassOf sh:Target ;
    sh:parameter [
        sh:path ex:group ;
        sh:nodeKind sh:IRI ;
    ] ;
    sh:jsFunctionName "findInGroup" ;
    sh:jsLibrary [ sh:jsLibraryURL "{js_uri}"^^xsd:anyURI ] .

ex:GroupMemberShape a sh:NodeShape ;
    sh:target [
        a ex:InGroupTargetType ;
        ex:group ex:Alpha ;
    ] ;
    sh:property [
        sh:path ex:memberId ;
        sh:minCount 1 ;
    ] .
"""
    data_ttl = """\
@prefix ex: <http://example.org/> .

_:blankMember ex:inGroup ex:Alpha .
ex:namedMember ex:inGroup ex:Alpha ;
    ex:memberId "m-1" .
"""
    conforms, report_graph, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shapes_ttl, format="turtle"),
        advanced=True,
        js=True,
    )
    assert not conforms
    focus_nodes = [report_graph.value(r, SH.focusNode) for r in report_graph.objects(None, SH.result)]
    assert len(focus_nodes) == 1
    assert isinstance(focus_nodes[0], BNode)


def test_extract_functions_handles_crlf_continuations_regex_literals_unicode_and_hoisting():
    # 1. Escaped CRLF line continuations in both double- and single-quoted strings
    js_crlf = (
        b'function realFn($this) { return true; }\r\n'
        b'var s1 = "line1 \\\r\nfunction realFn($corrupted1) { return false; }";\r\n'
        b"var s2 = 'line1 \\\r\nfunction realFn($corrupted2) { return false; }';\r\n"
    )
    assert extract_functions(js_crlf) == {'realFn': ('$this',)}

    # 2. RegExp literals containing slashes, quotes, comment markers, and char classes,
    #    alongside division expressions before line comments
    js_regex = b"""
var slash = /\\//;
var charClass = /[/'"/*]/g;
function check($this) {
    var avg = (10 + 20) / 2; // function check($corruptedComment) {}
    if ($this) /"function fakeInRegex($x) {}"/.test("x");
    return /'function fakeAfterReturn($y) {}'/.test("y");
}
"""
    assert extract_functions(js_regex) == {'check': ('$this',)}

    # 3. Unicode identifiers in declarations, assignments, and named function expressions
    js_unicode = """
function café($this) { return true; }
var vérifier = function interne($this, $value) { return true; };
""".encode("utf-8")
    assert extract_functions(js_unicode) == {
        'café': ('$this',),
        'vérifier': ('$this', '$value'),
    }

    # 4. Hoisting precedence: runtime assignment overrides later hoisted function declaration,
    #    while source order is preserved within declarations and within assignments
    js_hoist = b"""
var check = function($this) { return true; };
function check($other) { return false; }
function dupDecl($first) { return true; }
function dupDecl($second) { return true; }
var dupAssign = function($a) { return true; };
var dupAssign = function($b) { return true; };
"""
    assert extract_functions(js_hoist) == {
        'check': ('$this',),
        'dupDecl': ('$second',),
        'dupAssign': ('$b',),
    }


def test_e2e_js_unicode_and_hoisting_precedence(tmp_path: Path):
    js_file = tmp_path / "unicode_and_hoist.js"
    js_file.write_text(
        """\
var slash = /\\//;
function café($this) {
    return $this.isURI();
}
var hoistedCheck = function($this) {
    return $this.isURI();
};
function hoistedCheck($unusedOther) {
    return false;
}
""",
        encoding="utf-8",
    )
    js_uri = js_file.as_uri()
    shapes_ttl = f"""\
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .

ex:CheckShape a sh:NodeShape ;
    sh:targetClass ex:Item ;
    sh:js [
        a sh:JSConstraint ;
        sh:jsLibrary [ sh:jsLibraryURL "{js_uri}"^^xsd:anyURI ] ;
        sh:jsFunctionName "café" ;
    ] ;
    sh:js [
        a sh:JSConstraint ;
        sh:jsLibrary [ sh:jsLibraryURL "{js_uri}"^^xsd:anyURI ] ;
        sh:jsFunctionName "hoistedCheck" ;
    ] .
"""
    data_ttl = """\
@prefix ex: <http://example.org/> .
ex:good a ex:Item .
"""
    conforms, _, _ = validate(
        Graph().parse(data=data_ttl, format="turtle"),
        shacl_graph=Graph().parse(data=shapes_ttl, format="turtle"),
        advanced=True,
        js=True,
    )
    assert conforms is True
