"""Regression coverage for the multi-protein variant worker."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "batch_variants.py"


def test_batch_variants_cli_is_available():
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
    )

    assert result.returncode == 0, result.stderr
    assert "--proteins-json" in result.stdout


def test_batch_variants_writes_every_protein(tmp_path):
    hf_home = Path(
        os.environ.get(
            "HF_HOME",
            "/data1024/macromnex/evidence/codontransformer_mcp/artifacts/hf-home",
        )
    )
    model = (
        hf_home
        / "hub"
        / "models--adibvafa--CodonTransformer"
        / "snapshots"
        / "9744dcc920d813066391fc828d7a590207f148e8"
        / "model.safetensors"
    )
    if not model.exists():
        pytest.skip("pinned model cache is unavailable")

    output = tmp_path / "variants.fasta"
    stats = tmp_path / "stats.csv"
    env = os.environ.copy()
    env.update(
        {
            "CUDA_VISIBLE_DEVICES": "",
            "HF_HOME": str(hf_home),
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "TMPDIR": os.environ.get(
                "TMPDIR", "/data1024/macromnex/tmp/codontransformer_mcp"
            ),
        }
    )
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--proteins-json",
            json.dumps(["MWWMW", "MSEKYIV"]),
            "--organism",
            "Escherichia coli general",
            "--num-sequences",
            "1",
            "--temperature",
            "0.5",
            "--output",
            str(output),
            "--stats-output",
            str(stats),
        ],
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
    )

    assert result.returncode == 0, result.stderr
    assert output.is_file()
    assert stats.is_file()
    headers = [line for line in output.read_text().splitlines() if line.startswith(">")]
    assert len(headers) == 2
    rows = stats.read_text().splitlines()
    assert len(rows) == 3
