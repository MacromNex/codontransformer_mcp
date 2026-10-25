"""Regression coverage for the artifact-hash dependency lock."""

from __future__ import annotations

import importlib.util
import hashlib
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts" / "generate_hash_lock.py"
VERSION_LOCK = ROOT / "requirements-lock.txt"
HASH_LOCK = ROOT / "requirements-lock-hashes.txt"
BOOTSTRAP_REQUIREMENTS = ROOT / "requirements-bootstrap.txt"
BOOTSTRAP_HASH_LOCK = ROOT / "requirements-bootstrap-hashes.txt"
RUNTIME_BOOTSTRAP_REQUIREMENTS = ROOT / "requirements-runtime-bootstrap.txt"
RUNTIME_BOOTSTRAP_HASH_LOCK = ROOT / "requirements-runtime-bootstrap-hashes.txt"
QUICK_SETUP = ROOT / "quick_setup.sh"
README = ROOT / "README.md"


def load_generator():
    if not GENERATOR.is_file():
        pytest.fail("scripts/generate_hash_lock.py is missing")
    spec = importlib.util.spec_from_file_location("generate_hash_lock", GENERATOR)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def version_pins(path: Path = VERSION_LOCK) -> dict[str, str]:
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        requirement = Requirement(line)
        assert len(requirement.specifier) == 1
        specifier = next(iter(requirement.specifier))
        assert specifier.operator == "=="
        result[canonicalize_name(requirement.name)] = specifier.version
    return result


def hash_pins(path: Path = HASH_LOCK) -> dict[str, tuple[str, set[str]]]:
    text = path.read_text(encoding="utf-8")
    blocks = re.findall(
        r"(?ms)^([A-Za-z0-9_.-]+==[^\s\\]+)\s*\\\n"
        r"((?:\s*--hash=sha256:[0-9a-f]{64}\s*\\?\n?)+)",
        text,
    )
    result = {}
    for requirement_text, hash_block in blocks:
        requirement = Requirement(requirement_text)
        specifier = next(iter(requirement.specifier))
        hashes = set(re.findall(r"--hash=sha256:([0-9a-f]{64})", hash_block))
        result[canonicalize_name(requirement.name)] = (
            specifier.version,
            hashes,
        )
    return result


def write_wheel(
    path: Path,
    name: str,
    version: str,
    metadata_name: str | None = None,
    metadata_version: str | None = None,
):
    distribution = name.replace("-", "_")
    metadata_name = metadata_name or name
    metadata_version = metadata_version or version
    metadata = (
        "Metadata-Version: 2.1\n"
        f"Name: {metadata_name}\n"
        f"Version: {metadata_version}\n\n"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"{distribution}-{version}.dist-info/METADATA",
            metadata,
        )
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_hash_lock_covers_every_version_pin():
    assert HASH_LOCK.is_file()
    expected = version_pins()
    actual = hash_pins()

    assert set(actual) == set(expected)
    for name, version in expected.items():
        assert actual[name][0] == version
        assert actual[name][1]


@pytest.mark.parametrize(
    ("requirements_path", "hash_path"),
    [
        (BOOTSTRAP_REQUIREMENTS, BOOTSTRAP_HASH_LOCK),
        (RUNTIME_BOOTSTRAP_REQUIREMENTS, RUNTIME_BOOTSTRAP_HASH_LOCK),
    ],
)
def test_bootstrap_hash_locks_cover_every_pin(requirements_path, hash_path):
    expected = version_pins(requirements_path)
    actual = hash_pins(hash_path)

    assert set(actual) == set(expected)
    for name, version in expected.items():
        assert actual[name][0] == version
        assert actual[name][1]


def test_quick_setup_requires_artifact_hashes():
    script = QUICK_SETUP.read_text(encoding="utf-8")

    assert "requirements-lock-hashes.txt" in script
    assert "requirements-bootstrap-hashes.txt" in script
    assert "requirements-runtime-bootstrap-hashes.txt" in script
    assert "--require-hashes" in script


def test_readme_uses_hash_lock_and_documents_regeneration():
    text = README.read_text(encoding="utf-8")

    assert "requirements-lock-hashes.txt" in text
    assert "--require-hashes" in text
    assert "scripts/generate_hash_lock.py" in text


def test_readme_pip_install_commands_require_hashes():
    text = README.read_text(encoding="utf-8")
    commands = []
    current = []
    for line in text.splitlines():
        stripped = line.strip()
        if "pip install" in stripped:
            current = [stripped]
            if not stripped.endswith("\\"):
                commands.append(" ".join(current))
                current = []
        elif current and stripped.endswith("\\"):
            current.append(stripped)
        elif current:
            current.append(stripped)
            commands.append(" ".join(current))
            current = []

    assert commands
    for command in commands:
        assert "--require-hashes" in command, command
        assert "--no-deps" in command, command


def test_generate_hash_lock_writes_hashes_for_downloaded_wheels(
    tmp_path, monkeypatch
):
    generator = load_generator()
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("Alpha==1.0\nBeta_Pkg==2.0\n", encoding="utf-8")
    download_dir = tmp_path / "downloads"
    download_dir.mkdir()
    output = tmp_path / "hashes.txt"
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        alpha_hash = write_wheel(
            download_dir / "alpha-1.0-py3-none-any.whl",
            "Alpha",
            "1.0",
        )
        beta_hash = write_wheel(
            download_dir / "beta_pkg-2.0-py3-none-any.whl",
            "Beta-Pkg",
            "2.0",
        )
        fake_run.hashes = (alpha_hash, beta_hash)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(generator.subprocess, "run", fake_run)

    generator.generate_hash_lock(
        requirements_path=requirements,
        output_path=output,
        download_dir=download_dir,
        python_executable=sys.executable,
    )

    assert calls
    assert "--require-hashes" not in calls[0]
    assert "--only-binary=:all:" in calls[0]
    assert "--no-deps" in calls[0]
    assert "--no-cache-dir" in calls[0]
    text = output.read_text(encoding="utf-8")
    alpha_hash, beta_hash = fake_run.hashes
    assert f"Alpha==1.0 \\\n    --hash=sha256:{alpha_hash}" in text
    assert f"Beta_Pkg==2.0 \\\n    --hash=sha256:{beta_hash}" in text


def test_generate_hash_lock_rejects_wrong_version_wheel(tmp_path, monkeypatch):
    generator = load_generator()
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("Alpha==1.0\n", encoding="utf-8")
    download_dir = tmp_path / "downloads"
    download_dir.mkdir()

    def fake_run(command, **kwargs):
        write_wheel(
            download_dir / "alpha-1.0-py3-none-any.whl", "Alpha", "1.0"
        )
        write_wheel(
            download_dir / "alpha-0.9-py3-none-any.whl", "Alpha", "0.9"
        )
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(generator.subprocess, "run", fake_run)

    with pytest.raises(ValueError, match="Unexpected downloaded wheel"):
        generator.generate_hash_lock(
            requirements_path=requirements,
            output_path=tmp_path / "hashes.txt",
            download_dir=download_dir,
            python_executable=sys.executable,
        )


def test_generate_hash_lock_rejects_invalid_wheel_archive(tmp_path, monkeypatch):
    generator = load_generator()
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("Alpha==1.0\n", encoding="utf-8")
    download_dir = tmp_path / "downloads"
    download_dir.mkdir()

    def fake_run(command, **kwargs):
        (download_dir / "alpha-1.0-py3-none-any.whl").write_bytes(b"not-a-zip")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(generator.subprocess, "run", fake_run)

    with pytest.raises(ValueError, match="valid wheel archive"):
        generator.generate_hash_lock(
            requirements_path=requirements,
            output_path=tmp_path / "hashes.txt",
            download_dir=download_dir,
            python_executable=sys.executable,
        )


def test_generate_hash_lock_contains_pip_cache_and_temp(tmp_path, monkeypatch):
    generator = load_generator()
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("Alpha==1.0\n", encoding="utf-8")
    download_dir = tmp_path / "downloads"
    download_dir.mkdir()
    observed = {}

    def fake_run(command, **kwargs):
        observed.update(kwargs["env"])
        write_wheel(
            download_dir / "alpha-1.0-py3-none-any.whl", "Alpha", "1.0"
        )
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(generator.subprocess, "run", fake_run)
    generator.generate_hash_lock(
        requirements_path=requirements,
        output_path=tmp_path / "hashes.txt",
        download_dir=download_dir,
        python_executable=sys.executable,
    )

    for variable in ("TMPDIR", "PIP_CACHE_DIR", "XDG_CACHE_HOME"):
        assert Path(observed[variable]).is_relative_to(download_dir)
        assert not Path(observed[variable]).exists()


def test_generate_hash_lock_rejects_missing_wheel(tmp_path, monkeypatch):
    generator = load_generator()
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("Missing==1.0\n", encoding="utf-8")
    download_dir = tmp_path / "downloads"
    download_dir.mkdir()

    monkeypatch.setattr(
        generator.subprocess,
        "run",
        lambda command, **kwargs: subprocess.CompletedProcess(
            command, 0, "", ""
        ),
    )

    with pytest.raises(ValueError, match="No downloaded wheel"):
        generator.generate_hash_lock(
            requirements_path=requirements,
            output_path=tmp_path / "hashes.txt",
            download_dir=download_dir,
            python_executable=sys.executable,
        )


def test_generate_hash_lock_rejects_unpinned_requirement(tmp_path):
    generator = load_generator()
    requirements = tmp_path / "requirements.txt"
    requirements.write_text("Unpinned>=1\n", encoding="utf-8")

    with pytest.raises(ValueError, match="exactly pinned"):
        generator.generate_hash_lock(
            requirements_path=requirements,
            output_path=tmp_path / "hashes.txt",
            download_dir=tmp_path / "downloads",
            python_executable=sys.executable,
        )
