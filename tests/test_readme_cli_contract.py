"""Regression coverage for documented local CLI commands."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
SCRIPT_NAMES = (
    "single_sequence_optimization.py",
    "multi_sequence_generation.py",
    "batch_optimization.py",
    "organism_comparison.py",
)


def documented_commands(script_name: str) -> list[str]:
    lines = README.read_text(encoding="utf-8").splitlines()
    commands = []
    for index, line in enumerate(lines):
        if line.strip() != f"python scripts/{script_name} \\":
            continue
        command = [line]
        cursor = index + 1
        while cursor < len(lines):
            option = lines[cursor]
            if not option.lstrip().startswith("--"):
                break
            command.append(option)
            cursor += 1
        commands.append("\n".join(command))
    return commands


@pytest.mark.parametrize("script_name", SCRIPT_NAMES)
def test_readme_local_commands_use_supported_input_option(script_name):
    commands = documented_commands(script_name)

    assert len(commands) == 2
    for command in commands:
        assert "--input" in command
        assert "--protein" not in command


@pytest.mark.parametrize("script_name", SCRIPT_NAMES)
def test_script_help_matches_documented_input_option(script_name):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script_name), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        env={"PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert result.returncode == 0, result.stderr
    assert "--input" in result.stdout
    assert "--protein" not in result.stdout


def test_single_sequence_readme_uses_a_file_output_path():
    text = README.read_text(encoding="utf-8")

    assert "results/single_example/" not in text
    assert "results/single_example.txt" in text


def test_readme_manual_install_uses_the_dependency_lock():
    text = README.read_text(encoding="utf-8")

    assert "requirements-lock.txt" in text
    assert "pip install fastmcp loguru --ignore-installed" not in text


def test_batch_readme_matches_required_input_and_default_output():
    text = README.read_text(encoding="utf-8")

    assert (
        "python scripts/batch_optimization.py --max-sequences 10"
        not in text
    )
    assert (
        "python scripts/batch_optimization.py "
        "--input examples/data/sample_dataset.csv --max-sequences 10"
    ) in text
    assert (
        "Results CSV file (default: `<input>_optimized.csv`)"
        in text
    )
