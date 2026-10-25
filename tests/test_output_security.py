"""Security regressions for file output and CSV formula handling."""

from __future__ import annotations

import copy
import csv
import importlib
import re
import sys
import types
from pathlib import Path

import pandas as pd
import pytest

from lib import io as lib_io


ROOT = Path(__file__).resolve().parents[1]
FORMULA_VALUES = [
    "=1+1",
    "+SUM(1,1)",
    "-2+3",
    "@SUM(A1:A2)",
    "\t=1+1",
    "\r@SUM(A1:A2)",
]


def require_io(name: str):
    assert hasattr(lib_io, name), f"missing safe output API: {name}"
    return getattr(lib_io, name)


def write_batch_input(path: Path, metadata: dict[str, str] | None = None):
    metadata = metadata or {}
    pd.DataFrame(
        {
            "sequence_id": ["seq-valid"],
            "protein_sequence": ["MWWMW"],
            "organism": ["Escherichia coli general"],
            **{key: [value] for key, value in metadata.items()},
        }
    ).to_csv(path, index=False)


def configure_batch_stub(monkeypatch):
    module = importlib.import_module("batch_optimization")

    class FakeOutput:
        predicted_dna = "ATGTGGTGGATGTGGTGA"

    monkeypatch.setattr(
        module,
        "load_model_and_tokenizer",
        lambda *args, **kwargs: (object(), object()),
    )
    monkeypatch.setattr(
        module,
        "predict_dna_sequence_wrapper",
        lambda **kwargs: FakeOutput(),
    )
    monkeypatch.setattr(module, "get_model_provenance", lambda: {})
    config = copy.deepcopy(module.DEFAULT_CONFIG)
    config["model"]["device"] = "cpu"
    return module, config


@pytest.fixture
def server_module(monkeypatch):
    calls = []

    class FakeJobManager:
        def submit_job(self, script_path, args, job_name=None):
            calls.append(
                {"script_path": script_path, "args": args, "job_name": job_name}
            )
            return {"status": "submitted", "job_id": "abcdef12"}

    manager_module = types.ModuleType("jobs.manager")
    manager_module.job_manager = FakeJobManager()
    jobs_package = types.ModuleType("jobs")
    jobs_package.manager = manager_module
    monkeypatch.setitem(sys.modules, "jobs", jobs_package)
    monkeypatch.setitem(sys.modules, "jobs.manager", manager_module)
    sys.modules.pop("server", None)
    import server

    yield server, calls
    sys.modules.pop("server", None)


def test_save_text_rejects_symlink_without_overwriting_target(tmp_path):
    save_text = require_io("save_text")
    target = tmp_path / "target.txt"
    output = tmp_path / "output.txt"
    target.write_text("SENTINEL\n", encoding="utf-8")
    output.symlink_to(target)

    with pytest.raises(ValueError, match="symlink"):
        save_text("NEW CONTENT\n", output)

    assert target.read_text(encoding="utf-8") == "SENTINEL\n"
    assert output.is_symlink()


def test_save_text_rejects_symlinked_parent_directory(tmp_path):
    save_text = require_io("save_text")
    real_dir = tmp_path / "real"
    link_dir = tmp_path / "linked"
    real_dir.mkdir()
    link_dir.symlink_to(real_dir, target_is_directory=True)

    with pytest.raises(ValueError, match="symlink"):
        save_text("NEW CONTENT\n", link_dir / "output.txt")

    assert not (real_dir / "output.txt").exists()


def test_save_text_rejects_nested_symlink_component(tmp_path):
    save_text = require_io("save_text")
    victim = tmp_path / "victim"
    victim_subdir = victim / "sub"
    victim_subdir.mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(victim, target_is_directory=True)

    with pytest.raises(ValueError, match="symlink"):
        save_text("NEW CONTENT\n", link / "sub" / "output.txt")

    assert not (victim_subdir / "output.txt").exists()


def test_save_text_rejects_parent_traversal_component(tmp_path):
    save_text = require_io("save_text")
    anchor = tmp_path / "anchor"
    victim = anchor / "victim"
    destination = anchor / "destination"
    victim.mkdir(parents=True)
    destination.mkdir()
    base = tmp_path / "base"
    base.mkdir()
    (base / "link").symlink_to(victim, target_is_directory=True)
    ambiguous = base / "link" / ".." / "destination" / "output.txt"

    with pytest.raises(ValueError, match="parent traversal"):
        save_text("NEW CONTENT\n", ambiguous)

    assert not (destination / "output.txt").exists()


def test_save_text_atomically_replaces_regular_file(tmp_path):
    save_text = require_io("save_text")
    output = tmp_path / "output.txt"

    save_text("first\n", output)
    save_text("second\n", output)

    assert output.read_text(encoding="utf-8") == "second\n"
    assert output.is_file() and not output.is_symlink()


def test_save_text_preserves_existing_file_mode(tmp_path):
    save_text = require_io("save_text")
    output = tmp_path / "private.txt"
    output.write_text("first\n", encoding="utf-8")
    output.chmod(0o600)

    save_text("second\n", output)

    assert output.stat().st_mode & 0o777 == 0o600


def test_save_text_creates_owner_only_file(tmp_path):
    save_text = require_io("save_text")
    output = tmp_path / "new.txt"

    save_text("content\n", output)

    assert output.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("value", FORMULA_VALUES)
def test_escape_csv_cell_prefixes_formula_values(value):
    escape_csv_cell = require_io("escape_csv_cell")

    assert escape_csv_cell(value) == "'" + value


def test_escape_csv_cell_leaves_safe_values_unchanged():
    escape_csv_cell = require_io("escape_csv_cell")

    assert escape_csv_cell("MWWMW") == "MWWMW"
    assert escape_csv_cell("'=1+1") == "'=1+1"
    assert escape_csv_cell(-1.5) == -1.5


def test_save_dataframe_csv_escapes_without_mutating_dataframe(tmp_path):
    save_dataframe_csv = require_io("save_dataframe_csv")
    output = tmp_path / "result.csv"
    rows = pd.DataFrame(
        {
            "sequence_id": ["=1+1"],
            "description": ["\t@SUM(A1:A2)"],
            "negative_number": [-1.5],
        }
    )

    save_dataframe_csv(rows, output)
    written = pd.read_csv(output)

    assert rows.loc[0, "sequence_id"] == "=1+1"
    assert rows.loc[0, "description"] == "\t@SUM(A1:A2)"
    assert written.loc[0, "sequence_id"] == "'=1+1"
    assert written.loc[0, "description"] == "'\t@SUM(A1:A2)"
    assert written.loc[0, "negative_number"] == -1.5


def test_save_dataframe_csv_escapes_formula_column_names(tmp_path):
    save_dataframe_csv = require_io("save_dataframe_csv")
    output = tmp_path / "formula-header.csv"
    rows = pd.DataFrame({"=1+1": ["value"], "safe": ["ok"]})

    save_dataframe_csv(rows, output)

    header = output.read_text(encoding="utf-8").splitlines()[0]
    assert header.startswith("'=1+1,")
    assert list(rows.columns) == ["=1+1", "safe"]


def test_save_csv_rows_escapes_user_metadata(tmp_path):
    save_csv_rows = require_io("save_csv_rows")
    output = tmp_path / "stats.csv"

    save_csv_rows(
        [{"sequence_id": "=1+1", "note": "+SUM(1,1)", "gc": 50.0}],
        ["sequence_id", "note", "gc"],
        output,
    )

    with output.open(newline="", encoding="utf-8") as handle:
        row = next(csv.DictReader(handle))
    assert row == {"sequence_id": "'=1+1", "note": "'+SUM(1,1)", "gc": "50.0"}


def test_save_csv_rows_escapes_formula_fieldnames(tmp_path):
    save_csv_rows = require_io("save_csv_rows")
    output = tmp_path / "formula-header.csv"

    save_csv_rows([{"=1+1": "value"}], ["=1+1"], output)

    header = output.read_text(encoding="utf-8").splitlines()[0]
    assert header == "'=1+1"


def test_batch_output_symlink_is_rejected_without_target_overwrite(
    monkeypatch,
    tmp_path,
):
    module, config = configure_batch_stub(monkeypatch)
    input_file = tmp_path / "input.csv"
    target = tmp_path / "target.txt"
    output = tmp_path / "result.csv"
    write_batch_input(input_file)
    target.write_text("SENTINEL\n", encoding="utf-8")
    output.symlink_to(target)

    with pytest.raises(ValueError, match="symlink"):
        module.run_batch_optimization(
            input_file=input_file,
            output_file=output,
            config=config,
        )

    assert target.read_text(encoding="utf-8") == "SENTINEL\n"
    assert output.is_symlink()


def test_batch_summary_symlink_is_rejected_before_main_output(
    monkeypatch,
    tmp_path,
):
    module, config = configure_batch_stub(monkeypatch)
    input_file = tmp_path / "input.csv"
    output = tmp_path / "result.csv"
    summary_target = tmp_path / "summary-target.txt"
    summary = tmp_path / "result_summary.txt"
    write_batch_input(input_file)
    summary_target.write_text("SENTINEL\n", encoding="utf-8")
    summary.symlink_to(summary_target)

    with pytest.raises(ValueError, match="symlink"):
        module.run_batch_optimization(
            input_file=input_file,
            output_file=output,
            summary_output_file=summary,
            config=config,
        )

    assert summary_target.read_text(encoding="utf-8") == "SENTINEL\n"
    assert not output.exists()


def test_batch_csv_escapes_formula_metadata(monkeypatch, tmp_path):
    module, config = configure_batch_stub(monkeypatch)
    input_file = tmp_path / "input.csv"
    output = tmp_path / "result.csv"
    write_batch_input(
        input_file,
        {
            "description": "=cmd|' /C calc'!A0",
            "plus_note": "+SUM(1,1)",
        },
    )

    result = module.run_batch_optimization(
        input_file=input_file,
        output_file=output,
        config=config,
    )
    written = pd.read_csv(output)

    assert result["result"]["results_df"].loc[0, "description"] == (
        "=cmd|' /C calc'!A0"
    )
    assert written.loc[0, "description"] == "'=cmd|' /C calc'!A0"
    assert written.loc[0, "plus_note"] == "'+SUM(1,1)"


def test_submit_batch_optimization_rejects_existing_symlink(
    server_module,
    tmp_path,
):
    server, calls = server_module
    input_file = tmp_path / "input.csv"
    output_dir = tmp_path / "output"
    target = tmp_path / "target.txt"
    output_dir.mkdir()
    write_batch_input(input_file)
    target.write_text("SENTINEL\n", encoding="utf-8")
    (output_dir / "batch_results.csv").symlink_to(target)

    payload = server.submit_batch_optimization.fn(
        input_file=str(input_file),
        output_dir=str(output_dir),
    )

    assert payload["status"] == "error"
    assert "symlink" in payload["error"].lower()
    assert calls == []
    assert target.read_text(encoding="utf-8") == "SENTINEL\n"


def test_submit_batch_optimization_rejects_symlink_output_directory(
    server_module,
    tmp_path,
):
    server, calls = server_module
    input_file = tmp_path / "input.csv"
    real_output = tmp_path / "real-output"
    linked_output = tmp_path / "linked-output"
    real_output.mkdir()
    linked_output.symlink_to(real_output, target_is_directory=True)
    write_batch_input(input_file)

    payload = server.submit_batch_optimization.fn(
        input_file=str(input_file),
        output_dir=str(linked_output),
    )

    assert payload["status"] == "error"
    assert "symlink" in payload["error"].lower()
    assert calls == []
    assert not (real_output / "batch_results.csv").exists()


def test_submit_batch_optimization_rejects_parent_traversal(
    server_module,
    tmp_path,
):
    server, calls = server_module
    input_file = tmp_path / "input.csv"
    real_output = tmp_path / "real-output"
    base = tmp_path / "base"
    real_output.mkdir()
    base.mkdir()
    (base / "link").symlink_to(real_output, target_is_directory=True)
    ambiguous_output = base / "link" / ".." / "real-output"
    write_batch_input(input_file)

    payload = server.submit_batch_optimization.fn(
        input_file=str(input_file),
        output_dir=str(ambiguous_output),
    )

    assert payload["status"] == "error"
    assert "parent traversal" in payload["error"].lower()
    assert calls == []
    assert not (real_output / "batch_results.csv").exists()


def test_organism_plot_symlink_is_not_silently_accepted(tmp_path):
    module = importlib.import_module("organism_comparison")
    target = tmp_path / "plot-target.txt"
    plot = tmp_path / "organism_comparison.png"
    target.write_text("SENTINEL\n", encoding="utf-8")
    plot.symlink_to(target)
    rows = pd.DataFrame(
        [
            {
                "organism": "Escherichia coli general",
                "gc_content": 50.0,
                "dna_length": 18,
            }
        ]
    )

    with pytest.raises(ValueError, match="symlink"):
        module.plot_comparison_results(rows, tmp_path)

    assert target.read_text(encoding="utf-8") == "SENTINEL\n"


def test_runtime_outputs_do_not_use_direct_write_primitives():
    unsafe_write = re.compile(
        r"\.to_csv\(|\.write_text\(|\.write_bytes\(|open\([^\n]*['\"]w"
    )
    paths = [
        *sorted((ROOT / "scripts").glob("*.py")),
        *sorted((ROOT / "scripts" / "lib").glob("*.py")),
        *sorted((ROOT / "examples").glob("use_case_*.py")),
    ]
    offenders = [
        str(path.relative_to(ROOT))
        for path in paths
        if path.name != "io.py"
        and unsafe_write.search(path.read_text(encoding="utf-8"))
    ]

    assert offenders == []
