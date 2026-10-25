"""Documentation coverage for asynchronous job lifecycle guarantees."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_readme_documents_job_lifecycle_guarantees():
    text = (ROOT / "README.md").read_text(encoding="utf-8").lower()

    assert "cancel_requested" in text
    assert "process group" in text
    assert "atomically" in text
