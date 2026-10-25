"""Documentation coverage for standalone example protein boundaries."""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_examples_readme_documents_wrapper_and_limit():
    text = (ROOT / "examples" / "README.md").read_text(encoding="utf-8")
    normalized = " ".join(text.split())
    advanced_section = text.split("## Advanced Usage", 1)[1]

    assert "2045 amino acids" in normalized
    assert "predict_dna_sequence_wrapper" in text
    assert "from CodonTransformer.CodonPrediction import predict_dna_sequence" not in text
    assert advanced_section.index("protein = validate_protein_input") < (
        advanced_section.index("tokenizer, model = load_model_and_tokenizer()")
    )
