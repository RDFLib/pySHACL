# -*- coding: utf-8 -*-
"""Regression tests for PathLike / long relative path loading (#276) and shacl_rules error URI."""

import io
import os
import sys
from pathlib import Path
from typing import Union

from rdflib import Graph, Namespace, URIRef

from pyshacl import shacl_rules, validate, validate_each
from pyshacl.consts import SH, RDF_type
from pyshacl.rdfutil import load_from_source

EX = Namespace("http://example.org/")

DATA_NT = (
    '<http://example.org/alice> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://example.org/Student> .\n'
)
DATA_NT_WITH_NAME = DATA_NT + '<http://example.org/alice> <http://example.org/name> "Alice" .\n'

SHAPES_TTL = """\
@prefix ex: <http://example.org/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .

ex:PersonShape a sh:NodeShape ;
    sh:targetClass ex:Person ;
    sh:property [
        sh:path ex:name ;
        sh:minCount 1 ;
    ] .
"""

ONT_JSONLD = """\
{
  "@context": {
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "ex": "http://example.org/"
  },
  "@id": "ex:Student",
  "rdfs:subClassOf": { "@id": "ex:Person" }
}
"""

ONT_OWL = """\
<?xml version="1.0"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
         xmlns:rdfs="http://www.w3.org/2000/01/rdf-schema#"
         xmlns:ex="http://example.org/">
  <rdf:Description rdf:about="http://example.org/Student">
    <rdfs:subClassOf rdf:resource="http://example.org/Person"/>
  </rdf:Description>
</rdf:RDF>
"""


class CustomPathLike:
    """Minimal os.PathLike returning either str or bytes from __fspath__."""

    def __init__(self, path: Union[str, bytes]):
        self._path = path

    def __fspath__(self) -> Union[str, bytes]:
        return self._path


def test_validate_mixed_format_pathlike_inputs(tmp_path: Path):
    data_nt = tmp_path / "data.nt"
    data_nt.write_text(DATA_NT, encoding="utf-8")

    data_nt_valid = tmp_path / "DATA_VALID.NT"
    data_nt_valid.write_text(DATA_NT_WITH_NAME, encoding="utf-8")

    shapes_ttl = tmp_path / "shapes.ttl"
    shapes_ttl.write_text(SHAPES_TTL, encoding="utf-8")

    ont_jsonld = tmp_path / "ontology.jsonld"
    ont_jsonld.write_text(ONT_JSONLD, encoding="utf-8")

    ont_owl_upper = tmp_path / "ONTOLOGY.OWL"
    ont_owl_upper.write_text(ONT_OWL, encoding="utf-8")

    # .nt data + .ttl shapes + .jsonld ont -> Student inferred as Person, missing ex:name -> fails
    conforms, _, report_text = validate(
        data_nt,
        shacl_graph=shapes_ttl,
        ont_graph=ont_jsonld,
        inference="rdfs",
    )
    assert conforms is False
    assert "Less than 1 values" in report_text

    # Uppercase .NT + .ttl + uppercase .OWL -> valid Student with ex:name -> conforms
    conforms_ok, _, _ = validate(
        data_nt_valid,
        shacl_graph=shapes_ttl,
        ont_graph=ont_owl_upper,
        inference="rdfs",
    )
    assert conforms_ok is True

    # Custom os.PathLike returning str and bytes
    conforms_str_pathlike, _, _ = validate(
        CustomPathLike(str(data_nt_valid)),
        shacl_graph=CustomPathLike(os.fsencode(shapes_ttl)),
        ont_graph=CustomPathLike(os.fsencode(ont_owl_upper)),
        inference="rdfs",
    )
    assert conforms_str_pathlike is True


def test_validate_long_relative_string_path_and_long_inline_rdf(tmp_path: Path, monkeypatch):
    nested = tmp_path / ("segment_alpha_" * 6) / ("segment_beta_" * 6)
    nested.mkdir(parents=True)

    data_file = nested / "data.nt"
    data_file.write_text(DATA_NT_WITH_NAME, encoding="utf-8")

    shapes_file = nested / "shapes.TTL"
    shapes_file.write_text(SHAPES_TTL, encoding="utf-8")

    rel_data = os.path.relpath(data_file, tmp_path)
    rel_shapes = os.path.relpath(shapes_file, tmp_path)
    assert len(rel_data) > 150
    assert not rel_data.startswith(("/", "./"))

    monkeypatch.chdir(tmp_path)
    conforms, _, _ = validate(rel_data, shacl_graph=rel_shapes)
    assert conforms is True

    # Long single-line inline RDF string (>150 chars, no newline, not an existing file)
    inline_rdf = (
        "PREFIX ex: <http://example.org/> ex:alice a ex:Person ; ex:name 'Alice' ; ex:note '" + ("x" * 200) + "' ."
    )
    assert len(inline_rdf) > 150
    assert "\n" not in inline_rdf
    conforms_inline, _, _ = validate(
        inline_rdf,
        data_graph_format="turtle",
        shacl_graph=shapes_file,
    )
    assert conforms_inline is True


def test_validate_each_and_combine_with_path_inputs(tmp_path: Path):
    valid_data = tmp_path / "valid.nt"
    valid_data.write_text(
        '<http://example.org/a> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://example.org/Person> .\n'
        '<http://example.org/a> <http://example.org/name> "Alice" .\n',
        encoding="utf-8",
    )
    invalid_data = tmp_path / "invalid.nt"
    invalid_data.write_text(
        '<http://example.org/b> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <http://example.org/Person> .\n',
        encoding="utf-8",
    )
    shapes = tmp_path / "shapes.ttl"
    shapes.write_text(SHAPES_TTL, encoding="utf-8")

    results = validate_each([valid_data, invalid_data], shacl_graph=shapes)
    assert len(results) == 2
    assert results[0][0] is True
    assert results[1][0] is False

    # Also verify validate() with multi_data_graphs_mode="combine"
    conforms_combined, _, _ = validate(
        [valid_data, invalid_data],
        shacl_graph=shapes,
        multi_data_graphs_mode="combine",
    )
    assert conforms_combined is False


def test_shacl_rules_with_path_inputs(tmp_path: Path):
    data_path = tmp_path / "data.nt"
    data_path.write_text(DATA_NT, encoding="utf-8")

    ont_path = tmp_path / "ont.jsonld"
    ont_path.write_text(ONT_JSONLD, encoding="utf-8")

    rules_path = tmp_path / "rules.ttl"
    rules_path.write_text(
        """\
@prefix ex: <http://example.org/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .

ex:PersonRuleShape a sh:NodeShape ;
    sh:targetClass ex:Person ;
    sh:rule [
        a sh:TripleRule ;
        sh:subject sh:this ;
        sh:predicate ex:inferred ;
        sh:object "yes" ;
    ] .
""",
        encoding="utf-8",
    )

    expanded = shacl_rules(
        data_path,
        shacl_graph=rules_path,
        ont_graph=ont_path,
        inference="rdfs",
    )
    assert isinstance(expanded, Graph)
    assert any(expanded.triples((EX.alice, EX.inferred, None)))


def test_shacl_rules_validation_failure_error_graph_serializes_cleanly():
    data_ttl = """\
@prefix ex: <http://example.org/> .
ex:alice a ex:Thing .
"""
    failing_rules_ttl = """\
@prefix ex: <http://example.org/> .
@prefix sh: <http://www.w3.org/ns/shacl#> .

ex:BadCondition a sh:NodeShape ;
    sh:sparql [
        sh:select "SELECT $this WHERE { $this a ?t . MINUS { $this ex:other ?o } }" ;
    ] .

ex:RuleShape a sh:NodeShape ;
    sh:targetClass ex:Thing ;
    sh:rule [
        a sh:TripleRule ;
        sh:subject sh:this ;
        sh:predicate ex:derived ;
        sh:object "true" ;
        sh:condition ex:BadCondition ;
    ] .
"""
    err_graph = shacl_rules(
        data_ttl,
        shacl_graph=failing_rules_ttl,
        data_graph_format="turtle",
        shacl_graph_format="turtle",
    )
    assert isinstance(err_graph, Graph)
    err_uri = URIRef("urn:rdflib:pyshacl:shacl-rules-error")
    assert (err_uri, RDF_type, SH.ValidationFailure) in err_graph

    turtle_out = err_graph.serialize(format="turtle")
    assert "urn:rdflib:pyshacl:shacl-rules-error" in turtle_out

    nt_out = err_graph.serialize(format="nt")
    assert "<urn:rdflib:pyshacl:shacl-rules-error>" in nt_out


def test_symlinked_directory_and_relative_file_symlink_base_uri_consistency(tmp_path: Path):
    real_dir = tmp_path / "real"
    real_dir.mkdir()
    data_file = real_dir / "data.ttl"
    data_file.write_text("<#alice> a <Person> .\n", encoding="utf-8")
    shapes_file = real_dir / "shapes.ttl"
    shapes_file.write_text(
        """\
@prefix sh: <http://www.w3.org/ns/shacl#> .

<#PersonShape> a sh:NodeShape ;
    sh:targetClass <Person> ;
    sh:targetNode <data.ttl#alice> ;
    sh:property [
        sh:path <name> ;
        sh:minCount 1 ;
    ] .
""",
        encoding="utf-8",
    )

    alias_dir = tmp_path / "alias"
    alias_dir.symlink_to(real_dir, target_is_directory=True)

    g_path = load_from_source(alias_dir / "data.ttl")
    g_str = load_from_source(str(alias_dir / "data.ttl"))
    assert set(g_path.subjects()) == set(g_str.subjects())
    expected_alice = URIRef(data_file.resolve().as_uri() + "#alice")
    assert expected_alice in set(g_path.subjects())

    # Mixing Path data with str shapes across symlinked directory must match targets and fail
    conforms, _, report_text = validate(
        alias_dir / "data.ttl",
        shacl_graph=str(alias_dir / "shapes.ttl"),
    )
    assert conforms is False
    assert "Less than 1 values" in report_text

    # Relative file symlink inside a subdirectory works for both Path and str
    sub_dir = tmp_path / "sub"
    sub_dir.mkdir()
    target_file = sub_dir / "target.ttl"
    target_file.write_text("<#bob> a <#Person> .\n", encoding="utf-8")
    link_file = sub_dir / "link.ttl"
    link_file.symlink_to("target.ttl")

    g_rel_path = load_from_source(link_file)
    g_rel_str = load_from_source(str(link_file))
    expected_bob = URIRef(target_file.resolve().as_uri() + "#bob")
    assert set(g_rel_path.subjects()) == {expected_bob}
    assert set(g_rel_str.subjects()) == {expected_bob}


def test_pathlike_dev_stdin_reads_piped_stdin_buffer(monkeypatch):
    class NonSeekableBuffer(io.BufferedIOBase):
        def __init__(self, payload: bytes):
            self._buf = io.BytesIO(payload)

        def read(self, size: int = -1) -> bytes:
            return self._buf.read(size)

        def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
            raise io.UnsupportedOperation("not seekable")

    class FakeStdin:
        def __init__(self, payload: bytes):
            self.buffer = NonSeekableBuffer(payload)

    ttl_bytes = b"@prefix ex: <http://example.org/> .\nex:alice a ex:Person .\n"
    monkeypatch.setattr(sys, "stdin", FakeStdin(ttl_bytes))

    loaded = load_from_source(Path("/dev/stdin"), rdf_format="turtle")
    assert (EX.alice, RDF_type, EX.Person) in loaded


def test_owl_files_preserve_turtle_detection_and_fallback_to_xml(tmp_path: Path):
    data_nt = tmp_path / "data.nt"
    data_nt.write_text(DATA_NT_WITH_NAME, encoding="utf-8")
    shapes_ttl = tmp_path / "shapes.ttl"
    shapes_ttl.write_text(SHAPES_TTL, encoding="utf-8")

    # Turtle-serialized .owl file starting with @prefix
    turtle_owl = tmp_path / "ontology_at_prefix.owl"
    turtle_owl.write_text(
        "@prefix ex: <http://example.org/> .\n@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        "ex:Student rdfs:subClassOf ex:Person .\n",
        encoding="utf-8",
    )
    conforms_ttl, _, _ = validate(
        DATA_NT,
        data_graph_format="nt",
        shacl_graph=shapes_ttl,
        ont_graph=turtle_owl,
        inference="rdfs",
    )
    assert conforms_ttl is False

    # Turtle-serialized .owl file starting with SPARQL-style PREFIX
    sparql_prefix_owl = tmp_path / "ontology_prefix.OWL"
    sparql_prefix_owl.write_text(
        "PREFIX ex: <http://example.org/>\nPREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\n"
        "ex:Student rdfs:subClassOf ex:Person .\n",
        encoding="utf-8",
    )
    conforms_prefix, _, _ = validate(
        DATA_NT,
        data_graph_format="nt",
        shacl_graph=shapes_ttl,
        ont_graph=sparql_prefix_owl,
        inference="rdfs",
    )
    assert conforms_prefix is False

    # RDF/XML .OWL starting with an XML comment (no <?xml or <rdf: on line 1) falls back to XML
    comment_xml_owl = tmp_path / "COMMENT_ONT.OWL"
    comment_xml_owl.write_text(
        "<!-- OWL ontology header comment -->\n" + ONT_OWL.split("\n", 1)[1],
        encoding="utf-8",
    )
    conforms_xml, _, _ = validate(
        data_nt,
        shacl_graph=shapes_ttl,
        ont_graph=comment_xml_owl,
        inference="rdfs",
    )
    assert conforms_xml is True
