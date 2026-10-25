"""Documentation coverage for standalone example protein boundaries."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_examples_readme_documents_wrapper_and_limit():
    text = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    normalized = " ".join(text.split())

    assert "2045 amino acids" in normalized
    assert "predict_dna_sequence_wrapper" in text
    assert "from CodonTransformer.CodonPrediction import predict_dna_sequence" not in text
