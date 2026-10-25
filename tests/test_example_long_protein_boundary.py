"""Regression coverage for standalone example protein boundaries."""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path

import pandas as pd
import pytest


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE_DIR = ROOT / "examples"
EXAMPLE_FILES = tuple(sorted(EXAMPLE_DIR.glob("use_case_*.py")))
OVER_LIMIT = "M" * 2046


class FakePrediction:
    def __init__(self, protein: str, predicted_dna: str = "ATGTGGTGGATGTGGTGA"):
        self.organism = "Escherichia coli general"
        self.protein = protein
        self.processed_input = protein + "_"
        self.predicted_dna = predicted_dna


def load_example(module_name: str):
    if str(EXAMPLE_DIR) not in sys.path:
        sys.path.insert(0, str(EXAMPLE_DIR))
    return importlib.import_module(module_name)


def fail_if_model_loads(*args, **kwargs):
    raise AssertionError("model must not load for an over-limit protein")


def fail_if_wrapper_runs(*args, **kwargs):
    raise AssertionError("prediction wrapper must not run")


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=lambda path: path.name)
def test_example_sources_use_validated_wrapper(path):
    text = path.read_text(encoding="utf-8")

    assert "predict_dna_sequence_wrapper" in text
    assert "from CodonTransformer.CodonPrediction import predict_dna_sequence" not in text
    assert "predict_dna_sequence(" not in text


@pytest.mark.parametrize(
    ("module_name", "arguments", "artifact_attributes"),
    [
        (
            "use_case_1_single_sequence_optimization",
            lambda tmp_path: [
                "--protein",
                OVER_LIMIT,
                "--output",
                str(tmp_path / "single.txt"),
            ],
            ("single.txt",),
        ),
        (
            "use_case_2_multi_sequence_generation",
            lambda tmp_path: [
                "--protein",
                OVER_LIMIT,
                "--num-sequences",
                "1",
                "--output",
                str(tmp_path / "variants.fasta"),
                "--stats-output",
                str(tmp_path / "variants.csv"),
            ],
            ("variants.fasta", "variants.csv"),
        ),
        (
            "use_case_4_organism_comparison",
            lambda tmp_path: [
                "--protein",
                OVER_LIMIT,
                "--organisms",
                "Escherichia coli general",
                "--output",
                str(tmp_path / "comparison.csv"),
                "--plot-dir",
                str(tmp_path / "plots"),
            ],
            ("comparison.csv", "comparison_analysis.txt"),
        ),
    ],
)
def test_single_protein_examples_reject_before_model_load(
    monkeypatch,
    capsys,
    tmp_path,
    module_name,
    arguments,
    artifact_attributes,
):
    module = load_example(module_name)
    loaded = []

    def fake_loader(*args, **kwargs):
        loaded.append(True)
        return object(), object()

    monkeypatch.setattr(module, "load_model_and_tokenizer", fake_loader)
    monkeypatch.setattr(
        module,
        "predict_dna_sequence_wrapper",
        fail_if_wrapper_runs,
        raising=False,
    )
    monkeypatch.setattr(sys, "argv", [module.__file__, *arguments(tmp_path)])

    return_code = module.main()
    captured = capsys.readouterr()

    assert return_code == 1
    assert loaded == []
    assert "2045" in captured.out
    assert "Success" not in captured.out
    assert not any((tmp_path / name).exists() for name in artifact_attributes)


def test_batch_example_rejects_all_invalid_before_model_load(
    monkeypatch,
    capsys,
    tmp_path,
):
    module = load_example("use_case_3_batch_optimization")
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
        module,
        "predict_dna_sequence_wrapper",
        fail_if_wrapper_runs,
        raising=False,
    )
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
    assert not (tmp_path / "results_summary.txt").exists()


def test_batch_example_excludes_over_limit_and_reports_failure(
    monkeypatch,
    tmp_path,
):
    module = load_example("use_case_3_batch_optimization")
    input_file = tmp_path / "mixed.csv"
    output_file = tmp_path / "mixed-results.csv"
    pd.DataFrame(
        {
            "sequence_id": ["valid", "too_long"],
            "protein_sequence": ["MWWMW", OVER_LIMIT],
            "organism": ["Escherichia coli general", "Escherichia coli general"],
        }
    ).to_csv(input_file, index=False)
    wrapper_calls = []

    monkeypatch.setattr(
        module,
        "load_model_and_tokenizer",
        lambda *args, **kwargs: (object(), object()),
    )

    def fake_wrapper(**kwargs):
        wrapper_calls.append(kwargs)
        return FakePrediction(kwargs["protein"])

    monkeypatch.setattr(module, "predict_dna_sequence_wrapper", fake_wrapper)
    monkeypatch.setattr(
        sys,
        "argv",
        [module.__file__, "--input", str(input_file), "--output", str(output_file)],
    )

    assert module.main() == 0
    rows = pd.read_csv(output_file)
    summary = (tmp_path / "mixed-results_summary.txt").read_text(encoding="utf-8")

    assert len(wrapper_calls) == 1
    assert wrapper_calls[0]["protein"] == "MWWMW"
    assert rows["sequence_id"].tolist() == ["valid"]
    assert "Successfully processed: 1/2 sequences" in summary


def test_single_example_accepts_manifest_2045_through_wrapper(
    monkeypatch,
    capsys,
    tmp_path,
):
    module = load_example("use_case_1_single_sequence_optimization")
    protein = "M" * 1000 + "\n" + "M" * 1045
    output_file = tmp_path / "single-2045.txt"
    wrapper_calls = []

    monkeypatch.setattr(
        module,
        "load_model_and_tokenizer",
        lambda *args, **kwargs: (object(), object()),
    )

    def fake_wrapper(**kwargs):
        wrapper_calls.append(kwargs)
        return FakePrediction(kwargs["protein"])

    monkeypatch.setattr(module, "predict_dna_sequence_wrapper", fake_wrapper)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            module.__file__,
            "--protein",
            protein,
            "--output",
            str(output_file),
        ],
    )

    assert module.main() == 0

    assert len(wrapper_calls) == 1
    assert wrapper_calls[0]["protein"] == "M" * 2045
    assert output_file.is_file()
    assert "2045 amino acids" in capsys.readouterr().out
