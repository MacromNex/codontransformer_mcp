"""Regression coverage for the pytest/smoke-script directory layout."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
SMOKE_SCRIPTS = (
    "basic_env_test.py",
    "direct_function_test.py",
    "integration_test.py",
    "mcp_server_test.py",
    "real_mcp_test.py",
    "simple_test.py",
    "stub_uc1_test.py",
)


def test_smoke_scripts_use_script_naming_convention():
    missing = [name for name in SMOKE_SCRIPTS if not (TESTS / name).is_file()]

    assert missing == []
    for misnamed in (
        "test_basic_env.py",
        "test_mcp_server.py",
        "test_stub_uc1.py",
    ):
        assert not (TESTS / misnamed).exists()


def test_pytest_discovery_excludes_smoke_scripts():
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "tests",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        env=env,
    )
    output = result.stdout + result.stderr

    assert result.returncode == 0, output
    for script_name in SMOKE_SCRIPTS:
        assert f"tests/{script_name}" not in output
    assert "tests/test_async_job_contract.py" in output
    assert "tests/test_pytest_layout.py" in output


def test_tests_readme_documents_the_split():
    readme = (TESTS / "README.md").read_text(encoding="utf-8")

    assert "test_*.py" in readme
    assert "*_test.py" in readme
    assert "python -m pytest -q tests" in readme
