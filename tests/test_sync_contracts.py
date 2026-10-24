"""Regression coverage for the synchronous MCP contract family."""

from __future__ import annotations

import json
import sys
import types

import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def server_module(monkeypatch):
    fake_manager = types.SimpleNamespace()
    manager_module = types.ModuleType("jobs.manager")
    manager_module.job_manager = fake_manager
    jobs_package = types.ModuleType("jobs")
    jobs_package.manager = manager_module
    monkeypatch.setitem(sys.modules, "jobs", jobs_package)
    monkeypatch.setitem(sys.modules, "jobs.manager", manager_module)
    sys.modules.pop("server", None)
    import server

    yield server
    sys.modules.pop("server", None)


def install_fake(monkeypatch, name: str, function, attribute: str | None = None):
    module = types.ModuleType(name)
    setattr(module, attribute or function.__name__, function)
    monkeypatch.setitem(sys.modules, name, module)
    return module


def test_generate_sequence_variants_exposes_producer_diversity(server_module, monkeypatch):
    def fake_run_multi_sequence_generation(**kwargs):
        return {
            "result": {
                "sequences": ["ATGTGGTGGATGTGGTGA"],
                "diversity": {
                    "total_sequences": 1,
                    "unique_sequences": 1,
                    "diversity_percentage": 100.0,
                },
                "statistics": {"unique_sequences": np.int64(1)},
            },
            "metadata": {"input_protein": kwargs["input_protein"]},
            "output_files": {"sequences": "/data/fake/variants.fasta"},
        }

    install_fake(
        monkeypatch,
        "multi_sequence_generation",
        fake_run_multi_sequence_generation,
        attribute="run_multi_sequence_generation",
    )
    payload = server_module.generate_sequence_variants.fn(
        protein="MWWMW",
        organism="Escherichia coli general",
        num_sequences=1,
        deterministic=False,
    )

    assert payload["status"] == "success"
    assert payload["sequences"] == ["ATGTGGTGGATGTGGTGA"]
    assert payload["diversity"]["unique_sequences"] == 1
    assert payload["statistics"]["unique_sequences"] == 1
    json.dumps(payload)


def test_optimize_batch_sequences_serializes_dataframe_records(server_module, monkeypatch):
    def fake_run_batch_optimization(**kwargs):
        return {
            "result": {
                "results_df": pd.DataFrame(
                    [
                        {
                            "sequence_id": "seq_1",
                            "gc_content": np.float64(50.0),
                            "mean_gc_content": np.float64(float("nan")),
                        }
                    ]
                ),
                "statistics": {
                    "successfully_processed": np.int64(1),
                    "mean_gc_content": np.float64(50.0),
                },
            },
            "metadata": {"input_file": kwargs["input_file"]},
            "output_files": {"results": "/data/fake/batch.csv"},
        }

    install_fake(
        monkeypatch,
        "batch_optimization",
        fake_run_batch_optimization,
        attribute="run_batch_optimization",
    )
    payload = server_module.optimize_batch_sequences.fn(input_file="/data/fake/input.csv")

    assert payload["status"] == "success"
    assert payload["results"] == [
        {"sequence_id": "seq_1", "gc_content": 50.0, "mean_gc_content": None}
    ]
    assert payload["statistics"]["successfully_processed"] == 1
    assert payload["output_files"]["results"] == "/data/fake/batch.csv"
    json.dumps(payload)


def test_compare_organisms_exposes_producer_results(server_module, monkeypatch):
    def fake_run_organism_comparison(**kwargs):
        return {
            "result": {
                "results_df": pd.DataFrame(
                    [
                        {
                            "organism": "Escherichia coli general",
                            "gc_content": np.float64(50.0),
                        }
                    ]
                ),
                "similarities": {},
                "statistics": {"successful_optimizations": np.int64(1)},
                "failed_organisms": [],
                "successful_count": 1,
            },
            "metadata": {"input_protein": kwargs["input_protein"]},
            "output_files": {"results": "/data/fake/comparison.csv"},
        }

    install_fake(
        monkeypatch,
        "organism_comparison",
        fake_run_organism_comparison,
        attribute="run_organism_comparison",
    )
    payload = server_module.compare_organisms.fn(
        protein="MWWMW", organisms=["Escherichia coli general"]
    )

    assert payload["status"] == "success"
    assert payload["results"][0]["organism"] == "Escherichia coli general"
    assert payload["successful_count"] == 1
    assert payload["output_files"]["results"] == "/data/fake/comparison.csv"
    json.dumps(payload)


def test_sync_tool_redirects_producer_stdout_to_stderr(
    server_module, monkeypatch, capsys
):
    def noisy_single_sequence(**kwargs):
        print("NOISY_SYNC_STDOUT", flush=True)
        return {
            "result": {
                "predicted_dna": "ATGTGGTGGATGTGGTGA",
                "organism": kwargs["organism"],
                "statistics": {"gc_content": 50.0},
            },
            "metadata": {"input_protein": kwargs["input_protein"]},
            "output_file": None,
        }

    install_fake(
        monkeypatch,
        "single_sequence_optimization",
        noisy_single_sequence,
        attribute="run_single_sequence_optimization",
    )
    payload = server_module.optimize_single_sequence.fn(protein="MWWMW")
    captured = capsys.readouterr()

    assert payload["status"] == "success"
    assert "NOISY_SYNC_STDOUT" not in captured.out
    assert "NOISY_SYNC_STDOUT" in captured.err


def test_empty_protein_is_rejected_before_producer_call(server_module, monkeypatch):
    calls = []

    def should_not_run(**kwargs):
        calls.append(kwargs)
        return {
            "result": {
                "predicted_dna": "ATGTGGTGGATGTGGTGA",
                "organism": "Escherichia coli general",
                "statistics": {"gc_content": 50.0},
            },
            "metadata": {},
            "output_file": None,
        }

    install_fake(
        monkeypatch,
        "single_sequence_optimization",
        should_not_run,
        attribute="run_single_sequence_optimization",
    )
    payload = server_module.optimize_single_sequence.fn(protein="   ")

    assert payload["status"] == "error"
    assert "protein" in payload["error"].lower()
    assert calls == []


@pytest.mark.parametrize(
    ("module_name", "function_name", "call"),
    [
        (
            "single_sequence_optimization",
            "run_single_sequence_optimization",
            lambda function: function(input_protein=""),
        ),
        (
            "multi_sequence_generation",
            "run_multi_sequence_generation",
            lambda function: function(input_protein=""),
        ),
        (
            "organism_comparison",
            "run_organism_comparison",
            lambda function: function(input_protein=""),
        ),
    ],
)
def test_producers_reject_empty_protein_without_loading_model(
    monkeypatch, module_name, function_name, call
):
    module = __import__(module_name)
    loaded = []

    def fail_if_called(*args, **kwargs):
        loaded.append(True)
        raise RuntimeError("model must not load for empty protein")

    monkeypatch.setattr(module, "load_model_and_tokenizer", fail_if_called)
    with pytest.raises(ValueError, match="protein sequence is required"):
        call(getattr(module, function_name))
    assert loaded == []
