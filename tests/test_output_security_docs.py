"""Documentation coverage for file output security."""

from __future__ import annotations

from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "relative_path",
    ["README.md", "scripts/README.md", "examples/README.md"],
)
def test_docs_describe_output_security_contract(relative_path):
    text = (ROOT / relative_path).read_text(encoding="utf-8").lower()

    assert "symlink" in text
    assert "formula" in text
    assert "atomic" in text
