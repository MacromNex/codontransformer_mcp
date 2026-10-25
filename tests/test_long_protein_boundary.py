"""Regression coverage for the CodonTransformer protein-length boundary."""

from __future__ import annotations

import copy
import importlib
import json
import sys
import time
import types
from pathlib import Path

import pandas as pd
import pytest

from lib import codon_prediction
from jobs.manager import JobManager


MAX_PROTEIN_LENGTH = 2045
OVER_LIMIT = "M" * (MAX_PROTEIN_LENGTH + 1)


class FakePrediction:
    def __init__(self, predicted_dna: str = "ATGTGGTGGATGTGGTGA"):
        self.predicted_dna = predicted_dna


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


def fail_if_model_loads(*args, **kwargs):
    raise AssertionError("model must not load for an over-limit protein")


def test_shared_boundary_accepts_2045_and_rejects_2046():
    assert codon_prediction.MAX_PROTEIN_LENGTH == MAX_PROTEIN_LENGTH
    validate = codon_prediction.validate_protein_input

    assert validate("M" * 2044) == "M" * 2044
    assert validate("M" * 2045) == "M" * 2045
    with pytest.raises(ValueError, match=r"2045"):
        validate("M" * 2046)
    with pytest.raises(ValueError, match=r"2045"):
        validate("M" * 2047)


def test_shared_boundary_normalizes_whitespace_before_counting():
    validate = codon_prediction.validate_protein_input
    wrapped = "M" * 1000 + "\n" + "M" * 1045

    assert validate(wrapped) == "M" * 2045
    assert validate(" M\t" + "M" * 2044 + "\n") == "M" * 2045
    with pytest.raises(ValueError, match=r"2045"):
        validate(wrapped + "M")


def test_shared_boundary_does_not_count_one_terminal_stop_as_residue():
    validate = codon_prediction.validate_protein_input
    residues = "M" * 2045

    assert validate(residues + "*") == residues + "*"
    assert validate(residues + "_") == residues + "_"
    with pytest.raises(ValueError, match=r"2045"):
        validate(residues + "**")


def test_wrapper_rejects_over_limit_before_repo_or_model_access(monkeypatch):
    repo_calls = []

    def fail_if_repo_access_runs():
        repo_calls.append(True)
        raise AssertionError("repo access must not run")

    monkeypatch.setattr(
        codon_prediction,
        "_ensure_repo_access",
        fail_if_repo_access_runs,
    )
    monkeypatch.setattr(
        codon_prediction,
        "load_model_and_tokenizer",
        fail_if_model_loads,
    )

    with pytest.raises(ValueError, match=r"2045"):
        codon_prediction.predict_dna_sequence_wrapper(
            protein=OVER_LIMIT,
            organism="Escherichia coli general",
        )

    assert repo_calls == []


def test_rejected_over_limit_clears_previous_provenance():
    token = codon_prediction._MODEL_PROVENANCE.set(
        {"verified": True, "model_id": "stale"}
    )
    try:
        with pytest.raises(ValueError, match=r"2045"):
            codon_prediction.predict_dna_sequence_wrapper(
                protein=OVER_LIMIT,
                organism="Escherichia coli general",
            )

        assert codon_prediction.get_model_provenance()["verified"] is False
    finally:
        codon_prediction._MODEL_PROVENANCE.reset(token)


@pytest.mark.parametrize(
    ("module_name", "function_name", "kwargs"),
    [
        (
            "single_sequence_optimization",
            "run_single_sequence_optimization",
            {"input_protein": OVER_LIMIT},
        ),
        (
            "multi_sequence_generation",
            "run_multi_sequence_generation",
            {"input_protein": OVER_LIMIT, "num_sequences": 1},
        ),
        (
            "organism_comparison",
            "run_organism_comparison",
            {"input_protein": OVER_LIMIT},
        ),
    ],
)
def test_single_protein_producers_reject_before_model_load(
    monkeypatch, module_name, function_name, kwargs
):
    module = importlib.import_module(module_name)
    monkeypatch.setattr(module, "load_model_and_tokenizer", fail_if_model_loads)

    with pytest.raises(ValueError, match=r"2045"):
        getattr(module, function_name)(**kwargs)


def test_batch_optimization_rejects_all_invalid_rows_before_model_load(
    monkeypatch, tmp_path
):
    module = importlib.import_module("batch_optimization")
    input_file = tmp_path / "all-over-limit.csv"
    pd.DataFrame(
        {
            "sequence_id": ["too_long"],
            "protein_sequence": [OVER_LIMIT],
            "organism": ["Escherichia coli general"],
        }
    ).to_csv(input_file, index=False)
    monkeypatch.setattr(module, "load_model_and_tokenizer", fail_if_model_loads)

    with pytest.raises(ValueError, match=r"2045"):
        module.run_batch_optimization(
            input_file=input_file,
            output_file=tmp_path / "results.csv",
            config=copy.deepcopy(module.DEFAULT_CONFIG),
        )


def test_batch_optimization_excludes_over_limit_row_and_reports_failure(
    monkeypatch, tmp_path
):
    module = importlib.import_module("batch_optimization")
    input_file = tmp_path / "mixed.csv"
    pd.DataFrame(
        {
            "sequence_id": ["valid", "too_long"],
            "protein_sequence": ["MWWMW", OVER_LIMIT],
            "organism": ["Escherichia coli general", "Escherichia coli general"],
        }
    ).to_csv(input_file, index=False)
    loaded = []

    def fake_loader(device, model_config=None):
        loaded.append((str(device), model_config))
        return object(), object()

    config = copy.deepcopy(module.DEFAULT_CONFIG)
    config["model"]["device"] = "cpu"
    monkeypatch.setattr(module, "load_model_and_tokenizer", fake_loader)
    monkeypatch.setattr(
        module,
        "predict_dna_sequence_wrapper",
        lambda **kwargs: FakePrediction(),
    )
    monkeypatch.setattr(module, "get_model_provenance", lambda: {})

    result = module.run_batch_optimization(
        input_file=input_file,
        output_file=tmp_path / "mixed-results.csv",
        config=config,
    )

    assert len(loaded) == 1
    assert result["result"]["processed_count"] == 1
    assert result["result"]["failed_count"] == 1
    assert result["result"]["statistics"]["successfully_processed"] == 1
    assert result["result"]["statistics"]["total_input"] == 2
    assert result["result"]["results_df"]["sequence_id"].tolist() == ["valid"]


@pytest.mark.parametrize(
    ("tool_name", "arguments", "producer_module", "producer_name"),
    [
        (
            "optimize_single_sequence",
            {"protein": OVER_LIMIT},
            "single_sequence_optimization",
            "run_single_sequence_optimization",
        ),
        (
            "generate_sequence_variants",
            {"protein": OVER_LIMIT, "num_sequences": 1},
            "multi_sequence_generation",
            "run_multi_sequence_generation",
        ),
        (
            "compare_organisms",
            {"protein": OVER_LIMIT},
            "organism_comparison",
            "run_organism_comparison",
        ),
    ],
)
def test_mcp_sync_tools_reject_over_limit_before_producer(
    server_module,
    monkeypatch,
    tool_name,
    arguments,
    producer_module,
    producer_name,
):
    server, _ = server_module
    producer_calls = []

    def should_not_run(**kwargs):
        producer_calls.append(kwargs)
        raise AssertionError("producer must not run")

    fake_module = types.ModuleType(producer_module)
    setattr(fake_module, producer_name, should_not_run)
    monkeypatch.setitem(
        sys.modules,
        producer_module,
        fake_module,
    )

    payload = getattr(server, tool_name).fn(**arguments)

    assert payload["status"] == "error"
    assert "2045" in payload["error"]
    assert producer_calls == []


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("submit_sequence_variants", {"protein": OVER_LIMIT}),
        ("submit_organism_comparison", {"protein": OVER_LIMIT}),
        ("submit_batch_variants", {"proteins": ["MWWMW", OVER_LIMIT]}),
    ],
)
def test_mcp_submit_tools_reject_over_limit_without_job(
    server_module, tool_name, arguments
):
    server, calls = server_module

    payload = getattr(server, tool_name).fn(**arguments)

    assert payload["status"] == "error"
    assert "2045" in payload["error"]
    assert calls == []


def test_mcp_validation_tool_reports_over_limit_as_issue(server_module):
    server, _ = server_module

    payload = server.validate_protein_sequence.fn(sequence=OVER_LIMIT)

    assert payload["status"] == "invalid"
    assert payload["length"] == 2046
    assert any("2045" in issue for issue in payload["issues"])


def test_mcp_validation_tool_accepts_exactly_2045(server_module):
    server, _ = server_module

    payload = server.validate_protein_sequence.fn(sequence="M" * 2045)

    assert payload["status"] == "valid"
    assert payload["issues"] == []


def test_mcp_validation_tool_normalizes_wrapped_2045(server_module):
    server, _ = server_module
    wrapped = "M" * 1000 + "\n" + "M" * 1045

    payload = server.validate_protein_sequence.fn(sequence=wrapped)

    assert payload["status"] == "valid"
    assert payload["sequence"] == "M" * 2045
    assert payload["length"] == 2045
    assert payload["issues"] == []


@pytest.mark.parametrize("stop", ["*", "_"])
def test_mcp_validation_tool_accepts_one_terminal_stop_at_limit(
    server_module,
    stop,
):
    server, _ = server_module

    payload = server.validate_protein_sequence.fn(sequence="M" * 2045 + stop)

    assert payload["status"] == "valid"
    assert payload["length"] == 2045
    assert payload["issues"] == []


def test_mcp_validation_tool_rejects_internal_stop(server_module):
    server, _ = server_module

    payload = server.validate_protein_sequence.fn(sequence="M" * 2044 + "*M")

    assert payload["status"] == "invalid"
    assert any("Invalid amino acid" in issue for issue in payload["issues"])


@pytest.mark.parametrize(
    ("module_name", "function_name", "arguments"),
    [
        (
            "single_sequence_optimization",
            "main",
            ["--input", OVER_LIMIT, "--deterministic"],
        ),
        (
            "multi_sequence_generation",
            "main",
            ["--input", OVER_LIMIT, "--num-sequences", "1"],
        ),
        (
            "organism_comparison",
            "main",
            [
                "--input",
                OVER_LIMIT,
                "--organisms",
                "Escherichia coli general",
            ],
        ),
    ],
)
def test_single_protein_clis_reject_over_limit_without_success(
    monkeypatch, capsys, module_name, function_name, arguments
):
    module = importlib.import_module(module_name)
    loaded = []

    def fake_loader(*args, **kwargs):
        loaded.append(True)
        return object(), object()

    monotonic_path = [
        module.__file__,
        *arguments,
    ]
    monkeypatch.setattr(module, "load_model_and_tokenizer", fake_loader)
    monkeypatch.setattr(sys, "argv", monotonic_path)

    return_code = getattr(module, function_name)()
    captured = capsys.readouterr()

    assert return_code == 1
    assert loaded == []
    assert "2045" in captured.out
    assert "Success" not in captured.out


def test_batch_optimization_cli_rejects_all_invalid_rows_without_success(
    monkeypatch, capsys, tmp_path
):
    module = importlib.import_module("batch_optimization")
    input_file = tmp_path / "all-over-limit.csv"
    output_file = tmp_path / "results.csv"
    pd.DataFrame(
        {
            "sequence_id": ["too_long"],
            "protein_sequence": [OVER_LIMIT],
            "organism": ["Escherichia coli general"],
        }
    ).to_csv(input_file, index=False)
    loaded = []

    def fake_loader(*args, **kwargs):
        loaded.append(True)
        return object(), object()

    monkeypatch.setattr(module, "load_model_and_tokenizer", fake_loader)
    monkeypatch.setattr(
        sys,
        "argv",
        [module.__file__, "--input", str(input_file), "--output", str(output_file)],
    )

    return_code = module.main()
    captured = capsys.readouterr()

    assert return_code == 1
    assert loaded == []
    assert "2045" in captured.out
    assert "Success" not in captured.out
    assert not output_file.exists()


def test_batch_variants_cli_rejects_over_limit_before_model_load(
    monkeypatch, capsys, tmp_path
):
    module = importlib.import_module("batch_variants")
    loaded = []
    output_path = tmp_path / "batch.fasta"
    stats_path = tmp_path / "batch.csv"

    def fake_loader(*args, **kwargs):
        loaded.append(True)
        return object(), object()

    monkeypatch.setattr(module, "load_model_and_tokenizer", fake_loader)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            module.__file__,
            "--proteins-json",
            json.dumps(["MWWMW", OVER_LIMIT]),
            "--organism",
            "Escherichia coli general",
            "--num-sequences",
            "1",
            "--output",
            str(output_path),
            "--stats-output",
            str(stats_path),
        ],
    )

    with pytest.raises(SystemExit) as exc_info:
        module.main()
    captured = capsys.readouterr()

    assert exc_info.value.code == 2
    assert loaded == []
    assert "2045" in captured.err
    assert not output_path.exists()
    assert not stats_path.exists()


def test_async_batch_optimization_job_fails_for_all_over_limit(
    tmp_path,
    monkeypatch,
):
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    input_file = tmp_path / "all-over-limit.csv"
    output_file = tmp_path / "results.csv"
    pd.DataFrame(
        {
            "sequence_id": ["too_long"],
            "protein_sequence": [OVER_LIMIT],
            "organism": ["Escherichia coli general"],
        }
    ).to_csv(input_file, index=False)
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    submitted = manager.submit_job(
        script_path=str(
            Path(__file__).resolve().parents[1]
            / "scripts"
            / "batch_optimization.py"
        ),
        args={
            "input": str(input_file),
            "output": str(output_file),
        },
        job_name="all-over-limit",
    )

    status = {}
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            status = manager.get_job_status(submitted["job_id"])
            if status.get("status") in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.05)
    finally:
        if status.get("status") not in {"completed", "failed", "cancelled"}:
            manager.cancel_job(submitted["job_id"])

    assert status["status"] == "failed"
    assert "code 1" in status["error"]
    log_payload = manager.get_job_log(submitted["job_id"], tail=200)
    log_text = json.dumps(log_payload)
    assert "2045" in log_text
    assert "Loading CodonTransformer model and tokenizer" not in log_text
    assert manager.get_job_result(submitted["job_id"])["status"] == "error"
    assert not output_file.exists()
    assert not (tmp_path / "model-provenance.json").exists()
