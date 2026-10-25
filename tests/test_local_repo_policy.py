"""Regression coverage for the optional local CodonTransformer checkout."""

from __future__ import annotations

import hashlib
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

from lib import codon_prediction


ROOT = Path(__file__).resolve().parents[1]


def make_git_checkout(path: Path) -> str:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    (path / "local_marker.py").write_text("MARKER = 'local'\n", encoding="utf-8")
    package = path / "CodonTransformer"
    package.mkdir()
    (package / "__init__.py").write_text(
        "__version__ = 'local-checkout'\n", encoding="utf-8"
    )
    subprocess.run(["git", "-C", str(path), "add", "."], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=Codex Test",
            "-c",
            "user.email=codex@example.invalid",
            "commit",
            "-qm",
            "initial",
        ],
        check=True,
    )
    return subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture(autouse=True)
def isolated_import_path(monkeypatch):
    monkeypatch.setattr(sys, "path", list(sys.path))


@pytest.mark.parametrize("allow_value", [None, "0", "true"])
def test_local_checkout_is_ignored_without_exact_opt_in(
    tmp_path, monkeypatch, allow_value
):
    repo = tmp_path / "CodonTransformer"
    make_git_checkout(repo)
    monkeypatch.setattr(
        codon_prediction, "LOCAL_REPO_PATH", repo, raising=False
    )
    if allow_value is None:
        monkeypatch.delenv(
            "CODONTRANSFORMER_ALLOW_LOCAL_REPO", raising=False
        )
    else:
        monkeypatch.setenv(
            "CODONTRANSFORMER_ALLOW_LOCAL_REPO", allow_value
        )

    source = codon_prediction._ensure_repo_access()

    assert isinstance(source, dict)
    assert source["mode"] == "installed_package"
    assert source["version"] == "1.6.7"
    assert source["local_override_requested"] is True
    assert source["ignored_local_path"] == str(repo.resolve())
    assert str(repo.resolve()) not in sys.path


def test_explicit_opt_in_records_clean_checkout_commit(tmp_path, monkeypatch):
    repo = tmp_path / "CodonTransformer"
    commit = make_git_checkout(repo)
    monkeypatch.setattr(
        codon_prediction, "LOCAL_REPO_PATH", repo, raising=False
    )
    monkeypatch.setenv("CODONTRANSFORMER_ALLOW_LOCAL_REPO", "1")

    source = codon_prediction._ensure_repo_access()

    assert isinstance(source, dict)
    assert source["mode"] == "local_override"
    assert source["path"] == str(repo.resolve())
    assert source["commit"] == commit
    assert source["dirty"] is False
    assert sys.path[0] == str(repo.resolve())


def test_explicit_opt_in_records_dirty_checkout(tmp_path, monkeypatch):
    repo = tmp_path / "CodonTransformer"
    make_git_checkout(repo)
    (repo / "untracked.py").write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(
        codon_prediction, "LOCAL_REPO_PATH", repo, raising=False
    )
    monkeypatch.setenv("CODONTRANSFORMER_ALLOW_LOCAL_REPO", "1")

    source = codon_prediction._ensure_repo_access()

    assert isinstance(source, dict)
    assert source["mode"] == "local_override"
    assert source["dirty"] is True


def test_explicit_opt_in_rejects_non_git_checkout(tmp_path, monkeypatch):
    repo = tmp_path / "CodonTransformer"
    repo.mkdir()
    (repo / "not_a_repo.py").write_text("VALUE = 1\n", encoding="utf-8")
    monkeypatch.setattr(
        codon_prediction, "LOCAL_REPO_PATH", repo, raising=False
    )
    monkeypatch.setenv("CODONTRANSFORMER_ALLOW_LOCAL_REPO", "1")

    with pytest.raises(ValueError, match="valid Git checkout"):
        codon_prediction._ensure_repo_access()
    assert str(repo.resolve()) not in sys.path


def test_model_provenance_records_selected_code_source(
    tmp_path, monkeypatch
):
    repo = tmp_path / "CodonTransformer"
    commit = make_git_checkout(repo)
    monkeypatch.setattr(
        codon_prediction, "LOCAL_REPO_PATH", repo, raising=False
    )
    monkeypatch.setenv("CODONTRANSFORMER_ALLOW_LOCAL_REPO", "1")
    source = codon_prediction._ensure_repo_access()

    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    model_path = snapshot / "model.safetensors"
    model_path.write_bytes(b"verified-model")
    digest = hashlib.sha256(model_path.read_bytes()).hexdigest()
    monkeypatch.setattr(
        codon_prediction,
        "snapshot_download",
        lambda **kwargs: str(snapshot),
        raising=False,
    )
    codon_prediction.resolve_verified_model_snapshot(
        {
            "name": "example/CodonTransformer",
            "revision": "a" * 40,
            "sha256": digest,
            "size_bytes": model_path.stat().st_size,
            "cache_dir": str(snapshot),
        }
    )

    provenance = codon_prediction.get_model_provenance()
    assert provenance["code_source"] == source
    assert provenance["code_source"]["commit"] == commit


def test_readme_documents_local_checkout_opt_in_policy():
    text = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "CODONTRANSFORMER_ALLOW_LOCAL_REPO=1" in text
    assert "installed CodonTransformer package" in text
    assert "Git commit" in text
    assert "dirty" in text


def test_scripts_readme_matches_installed_package_default():
    text = (ROOT / "scripts" / "README.md").read_text(encoding="utf-8")

    assert "installed CodonTransformer package" in text
    assert "CODONTRANSFORMER_ALLOW_LOCAL_REPO=1" in text
    assert "Should exist" not in text
    assert "All scripts require access to the CodonTransformer repository" not in text


def test_source_switch_purges_previously_imported_package(
    tmp_path, monkeypatch
):
    repo = tmp_path / "CodonTransformer"
    make_git_checkout(repo)
    monkeypatch.setattr(
        codon_prediction, "LOCAL_REPO_PATH", repo, raising=False
    )
    previous = {
        name: module
        for name, module in list(sys.modules.items())
        if name == "CodonTransformer" or name.startswith("CodonTransformer.")
    }
    for name in previous:
        sys.modules.pop(name, None)
    try:
        monkeypatch.setenv("CODONTRANSFORMER_ALLOW_LOCAL_REPO", "1")
        local_source = codon_prediction._ensure_repo_access()
        local_module = importlib.import_module("CodonTransformer")
        assert local_source["mode"] == "local_override"
        assert Path(local_module.__file__).resolve().is_relative_to(
            repo.resolve()
        )

        monkeypatch.delenv("CODONTRANSFORMER_ALLOW_LOCAL_REPO")
        installed_source = codon_prediction._ensure_repo_access()
        installed_module = importlib.import_module("CodonTransformer")
        assert installed_source["mode"] == "installed_package"
        assert not Path(installed_module.__file__).resolve().is_relative_to(
            repo.resolve()
        )
    finally:
        for name in list(sys.modules):
            if name == "CodonTransformer" or name.startswith(
                "CodonTransformer."
            ):
                sys.modules.pop(name, None)
        sys.modules.update(previous)
