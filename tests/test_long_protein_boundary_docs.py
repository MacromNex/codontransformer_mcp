"""Documentation coverage for the protein-length boundary."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.mark.parametrize("relative_path", ["README.md", "scripts/README.md"])
def test_docs_describe_the_2045_amino_acid_limit(relative_path):
    text = (Path(__file__).resolve().parents[1] / relative_path).read_text(
        encoding="utf-8"
    )
    normalized = " ".join(text.split())

    assert "2045 amino acids" in normalized
    assert "rejected before model loading" in normalized
