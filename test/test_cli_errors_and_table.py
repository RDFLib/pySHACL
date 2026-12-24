import argparse
import builtins
import gc
import io
import os
import subprocess
import sys
import warnings
from pathlib import Path
from unittest.mock import patch

import pytest
from rdflib import BNode, Graph, Literal, URIRef
from rdflib.namespace import RDF, SH

from pyshacl import cli
from pyshacl.errors import (
    ConstraintLoadError,
    ReportableRuntimeError,
    RuleLoadError,
    ShapeLoadError,
    ValidationFailure,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _run_cli_subprocess(args):
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{REPO_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(REPO_ROOT)
    return subprocess.run(
        [sys.executable, "-m", "pyshacl", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
    )


def test_cli_validate_each_invalid_shape_exits_2_without_traceback(tmp_path: Path):
    data1 = tmp_path / "d1.ttl"
    data2 = tmp_path / "d2.ttl"
    bad_shapes = tmp_path / "bad_shapes.ttl"

    data1.write_text("@prefix ex: <http://example.org/> .\nex:a a ex:Thing .\n", encoding="utf-8")
    data2.write_text("@prefix ex: <http://example.org/> .\nex:b a ex:Thing .\n", encoding="utf-8")
    # Invalid SHACL shape: sh:NodeShape with sh:path triggers ShapeLoadError
    bad_shapes.write_text(
        "@prefix sh: <http://www.w3.org/ns/shacl#> .\n"
        "@prefix ex: <http://example.org/> .\n"
        "ex:BadShape a sh:NodeShape ;\n"
        "    sh:path ex:p ;\n"
        "    sh:targetClass ex:Thing .\n",
        encoding="utf-8",
    )

    res = _run_cli_subprocess(["--validate-each", str(data1), str(data2), "-s", str(bad_shapes)])
    assert res.returncode == 2
    assert "Shape Load Error" in res.stderr
    assert "Traceback (most recent call last):" not in res.stderr


@pytest.mark.parametrize(
    "exc,expected_code,expected_stderr,expected_stdout",
    [
        (ShapeLoadError("bad shape", "http://example.org/spec"), 2, "Shape Load Error", None),
        (ConstraintLoadError("bad constraint", "http://example.org/spec"), 2, "Constraint Load Error", None),
        (RuleLoadError("bad rule", "http://example.org/spec"), 2, "Rule Load Error", None),
        (ReportableRuntimeError("bad runtime"), 2, "Runtime Error", None),
        (NotImplementedError("not yet"), 3, "not implemented", None),
        (ValidationFailure("validation failed"), 1, None, "Validation Failure"),
    ],
)
def test_cli_validate_each_handles_exceptions_in_results(
    tmp_path: Path, capsys, exc, expected_code, expected_stderr, expected_stdout
):
    data_file = tmp_path / "d1.ttl"
    out_file = tmp_path / "out.txt"
    data_file.write_text("@prefix ex: <http://example.org/> .\nex:a a ex:Thing .\n", encoding="utf-8")

    with patch.object(sys, "argv", ["pyshacl", "--validate-each", "-o", str(out_file), str(data_file)]):
        with patch.object(cli, "validate_each", return_value={0: (False, exc, str(exc))}):
            with pytest.raises(SystemExit) as exc_info:
                cli.main()

    assert exc_info.value.code == expected_code
    captured = capsys.readouterr()
    assert "Traceback (most recent call last):" not in captured.err
    if expected_stderr:
        assert expected_stderr in captured.err
    if expected_stdout:
        assert expected_stdout in out_file.read_text(encoding="utf-8")


def test_cli_validate_each_tracks_highest_severity_exit_code(tmp_path: Path, capsys):
    data1 = tmp_path / "d1.ttl"
    data2 = tmp_path / "d2.ttl"
    out_file = tmp_path / "out.txt"
    data1.write_text("@prefix ex: <http://example.org/> .\nex:a a ex:Thing .\n", encoding="utf-8")
    data2.write_text("@prefix ex: <http://example.org/> .\nex:b a ex:Thing .\n", encoding="utf-8")

    mock_results = {
        0: (False, ValidationFailure("vf"), "vf"),
        1: (False, ShapeLoadError("sle", "http://example.org/spec"), "sle"),
    }
    with patch.object(sys, "argv", ["pyshacl", "--validate-each", "-o", str(out_file), str(data1), str(data2)]):
        with patch.object(cli, "validate_each", return_value=mock_results):
            with pytest.raises(SystemExit) as exc_info:
                cli.main()

    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert "Shape Load Error" in captured.err
    assert "Validation Failure" in out_file.read_text(encoding="utf-8")


def test_write_validation_output_table_missing_optional_predicates():
    report_graph = Graph()
    report_node = BNode()
    result_node = BNode()
    report_graph.add((report_node, RDF.type, SH.ValidationReport))
    report_graph.add((report_node, SH.conforms, Literal(False)))
    report_graph.add((report_node, SH.result, result_node))
    report_graph.add((result_node, RDF.type, SH.ValidationResult))
    report_graph.add((result_node, SH.focusNode, URIRef("http://example.org/node1")))
    report_graph.add((result_node, SH.resultSeverity, SH.Violation))
    # Intentionally omit sh:sourceConstraintComponent, sh:sourceShape, sh:resultPath, sh:resultMessage, sh:value

    buf = io.StringIO()
    args = argparse.Namespace(format="table", output=buf)
    cli.write_validation_output(args, False, report_graph, "")

    table_out = buf.getvalue()
    assert "False" in table_out
    assert "Violation" in table_out
    assert "http://example.org/node1" in table_out
    assert "| - " in table_out or "| -" in table_out


def test_write_validation_output_table_empty_result_node():
    report_graph = Graph()
    report_node = BNode()
    result_node = BNode()
    report_graph.add((report_node, RDF.type, SH.ValidationReport))
    report_graph.add((report_node, SH.conforms, Literal(False)))
    report_graph.add((report_node, SH.result, result_node))
    report_graph.add((result_node, RDF.type, SH.ValidationResult))

    buf = io.StringIO()
    args = argparse.Namespace(format="table", output=buf)
    cli.write_validation_output(args, False, report_graph, "")

    table_out = buf.getvalue()
    assert "False" in table_out
    assert "| 1" in table_out
    assert "| -" in table_out


def test_cli_closes_opened_data_files_when_later_file_missing(tmp_path: Path, capsys):
    valid_file = tmp_path / "valid.ttl"
    missing_file = tmp_path / "does_not_exist.ttl"
    valid_file.write_text("@prefix ex: <http://example.org/> .\nex:a a ex:Thing .\n", encoding="utf-8")

    opened_handles = []
    real_open = builtins.open

    def tracking_open(file, mode='r', *args, **kwargs):
        handle = real_open(file, mode, *args, **kwargs)
        if str(file) == str(valid_file) and 'b' in mode:
            opened_handles.append(handle)
        return handle

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        with patch.object(builtins, "open", side_effect=tracking_open):
            with patch.object(sys, "argv", ["pyshacl", str(valid_file), str(missing_file)]):
                with pytest.raises(SystemExit) as exc_info:
                    cli.main()
        gc.collect()

    assert exc_info.value.code == 1
    assert len(opened_handles) == 1
    assert opened_handles[0].closed is True
    resource_warnings = [w for w in caught if issubclass(w.category, ResourceWarning)]
    assert resource_warnings == []
    captured = capsys.readouterr()
    assert "DataGraph file not found." in captured.err


def test_cli_closes_opened_data_files_when_later_file_unreadable(tmp_path: Path, capsys):
    valid_file = tmp_path / "valid.ttl"
    unreadable_file = tmp_path / "unreadable.ttl"
    valid_file.write_text("@prefix ex: <http://example.org/> .\nex:a a ex:Thing .\n", encoding="utf-8")
    unreadable_file.write_text("@prefix ex: <http://example.org/> .\nex:b a ex:Thing .\n", encoding="utf-8")

    opened_handles = []
    real_open = builtins.open

    def tracking_open(file, mode='r', *args, **kwargs):
        if str(file) == str(unreadable_file):
            raise PermissionError("Permission denied")
        handle = real_open(file, mode, *args, **kwargs)
        if str(file) == str(valid_file) and 'b' in mode:
            opened_handles.append(handle)
        return handle

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        with patch.object(builtins, "open", side_effect=tracking_open):
            with patch.object(sys, "argv", ["pyshacl", str(valid_file), str(unreadable_file)]):
                with pytest.raises(SystemExit) as exc_info:
                    cli.main()
        gc.collect()

    assert exc_info.value.code == 1
    assert len(opened_handles) == 1
    assert opened_handles[0].closed is True
    resource_warnings = [w for w in caught if issubclass(w.category, ResourceWarning)]
    assert resource_warnings == []
    captured = capsys.readouterr()
    assert "DataGraph file not readable." in captured.err
