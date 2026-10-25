"""Regression coverage for asynchronous job outputs and recovery."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import types
from pathlib import Path

import pytest

from jobs.manager import JobManager, _process_start_ticks


ROOT = Path(__file__).resolve().parents[1]


FAKE_JOB = """
import argparse
import json
import sys
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--output")
parser.add_argument("--provenance-output")
parser.add_argument(
    "--provenance-mode",
    choices=["valid", "invalid", "missing", "binary", "no-code-source"],
    default="valid",
)
parser.add_argument("--sleep", type=float, default=0)
args = parser.parse_args()
time.sleep(args.sleep)
if args.output:
    output = Path(args.output)
    if not output.is_absolute():
        print("output must be absolute", file=sys.stderr)
        raise SystemExit(5)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"status": "ok"}))
if args.provenance_output and args.provenance_mode != "missing":
    provenance = Path(args.provenance_output)
    if not provenance.is_absolute():
        print("provenance output must be absolute", file=sys.stderr)
        raise SystemExit(6)
    provenance.parent.mkdir(parents=True, exist_ok=True)
    if args.provenance_mode == "binary":
        provenance.write_bytes(bytes([255, 254, 0]))
        print("fake job complete", flush=True)
        raise SystemExit(0)
    data = {
        "model_id": "adibvafa/CodonTransformer",
        "revision": "9744dcc920d813066391fc828d7a590207f148e8",
        "sha256": "23994e1e7324e78c9d9da71040e8677c0a635287cf1c7c9ea5096b7eadc44dfd",
        "size_bytes": 358342232,
        "snapshot_path": "/data1024/model",
        "cache_dir": "/data1024/cache",
        "verified": True,
        "device": "cpu",
        "code_source": {
            "mode": "installed_package",
            "version": "1.6.7",
            "path": "/venv/site-packages/CodonTransformer/__init__.py",
            "local_override_requested": False,
            "ignored_local_path": None,
        },
    }
    if args.provenance_mode == "invalid":
        data.pop("cache_dir")
    if args.provenance_mode == "no-code-source":
        data.pop("code_source")
    provenance.write_text(json.dumps(data))
print("fake job complete", flush=True)
"""


def wait_terminal(manager: JobManager, job_id: str, timeout: float = 10.0) -> dict:
    deadline = time.monotonic() + timeout
    last = {}
    while time.monotonic() < deadline:
        last = manager.get_job_status(job_id)
        if last.get("status") in {"completed", "failed", "cancelled"}:
            return last
        time.sleep(0.05)
    return {"status": "timeout", "last": last}


@pytest.fixture
def server_module(monkeypatch):
    calls = []

    class FakeJobManager:
        def submit_job(self, script_path, args, job_name=None):
            calls.append(
                {"script_path": script_path, "args": args, "job_name": job_name}
            )
            return {"status": "submitted", "job_id": "abcdef12"}

    manager_module = types.ModuleType("jobs.manager")
    manager_module.job_manager = FakeJobManager()
    jobs_package = types.ModuleType("jobs")
    jobs_package.manager = manager_module
    monkeypatch.setitem(sys.modules, "jobs", jobs_package)
    monkeypatch.setitem(sys.modules, "jobs.manager", manager_module)
    sys.modules.pop("server", None)
    import server

    yield server, calls
    sys.modules.pop("server", None)


def test_job_default_output_and_artifact_manifest(tmp_path):
    script = tmp_path / "fake_job.py"
    script.write_text(FAKE_JOB, encoding="utf-8")
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    submitted = manager.submit_job(
        str(script),
        {"output": "@JOB_DIR@/result.json", "sleep": 0.02},
        job_name="artifact-test",
    )
    terminal = wait_terminal(manager, submitted["job_id"])
    result = manager.get_job_result(submitted["job_id"])

    assert terminal["status"] == "completed"
    assert result["status"] == "success"
    artifacts = result["result"]["artifacts"]
    assert len(artifacts) == 1
    artifact = artifacts[0]
    assert artifact["path"] == str(
        manager.jobs_dir / submitted["job_id"] / "result.json"
    )
    assert artifact["size"] > 0
    assert len(artifact["sha256"]) == 64


def test_job_manifest_includes_structured_model_provenance(tmp_path):
    script = tmp_path / "fake_job.py"
    script.write_text(FAKE_JOB, encoding="utf-8")
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    submitted = manager.submit_job(
        str(script),
        {
            "output": "@JOB_DIR@/result.json",
            "provenance-output": "@JOB_DIR@/model-provenance.json",
        },
        job_name="provenance-test",
    )
    terminal = wait_terminal(manager, submitted["job_id"])
    result = manager.get_job_result(submitted["job_id"])

    assert terminal["status"] == "completed"
    assert result["status"] == "success"
    provenance = result["result"]["model_provenance"]
    assert provenance["revision"] == "9744dcc920d813066391fc828d7a590207f148e8"
    assert provenance["verified"] is True
    assert provenance["device"] == "cpu"
    assert any(
        artifact["arg"] == "provenance-output"
        for artifact in result["result"]["artifacts"]
    )


def test_job_fails_when_requested_provenance_is_missing(tmp_path):
    script = tmp_path / "fake_job.py"
    script.write_text(FAKE_JOB, encoding="utf-8")
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    submitted = manager.submit_job(
        str(script),
        {
            "output": "@JOB_DIR@/result.json",
            "provenance-output": "@JOB_DIR@/model-provenance.json",
            "provenance-mode": "missing",
        },
        job_name="missing-provenance",
    )
    terminal = wait_terminal(manager, submitted["job_id"])
    result = manager.get_job_result(submitted["job_id"])

    assert terminal["status"] == "completed"
    assert result["status"] == "error"
    assert "provenance" in result["error"].lower()


def test_job_rejects_incomplete_provenance_schema(tmp_path):
    script = tmp_path / "fake_job.py"
    script.write_text(FAKE_JOB, encoding="utf-8")
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    submitted = manager.submit_job(
        str(script),
        {
            "output": "@JOB_DIR@/result.json",
            "provenance-output": "@JOB_DIR@/model-provenance.json",
            "provenance-mode": "invalid",
        },
        job_name="invalid-provenance",
    )
    terminal = wait_terminal(manager, submitted["job_id"])
    result = manager.get_job_result(submitted["job_id"])

    assert terminal["status"] == "completed"
    assert result["status"] == "error"
    assert "cache_dir" in result["error"]


def test_job_rejects_non_utf8_provenance(tmp_path):
    script = tmp_path / "fake_job.py"
    script.write_text(FAKE_JOB, encoding="utf-8")
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    submitted = manager.submit_job(
        str(script),
        {
            "output": "@JOB_DIR@/result.json",
            "provenance-output": "@JOB_DIR@/model-provenance.json",
            "provenance-mode": "binary",
        },
        job_name="binary-provenance",
    )
    terminal = wait_terminal(manager, submitted["job_id"])
    result = manager.get_job_result(submitted["job_id"])

    assert terminal["status"] == "completed"
    assert result["status"] == "error"
    assert "provenance" in result["error"].lower()


def test_job_rejects_provenance_without_code_source(tmp_path):
    script = tmp_path / "fake_job.py"
    script.write_text(FAKE_JOB, encoding="utf-8")
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    submitted = manager.submit_job(
        str(script),
        {
            "output": "@JOB_DIR@/result.json",
            "provenance-output": "@JOB_DIR@/model-provenance.json",
            "provenance-mode": "no-code-source",
        },
        job_name="missing-code-source",
    )
    terminal = wait_terminal(manager, submitted["job_id"])
    result = manager.get_job_result(submitted["job_id"])

    assert terminal["status"] == "completed"
    assert result["status"] == "error"
    assert "code_source" in result["error"]


def test_no_manifest_fallback_does_not_bypass_requested_provenance(tmp_path):
    jobs_dir = tmp_path / "jobs"
    job_id = "abcdef12"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True)
    result_file = job_dir / "result.json"
    result_file.write_text('{"status": "ok"}', encoding="utf-8")
    metadata = {
        "job_id": job_id,
        "job_name": "fallback",
        "status": "completed",
        "submitted_at": "2026-01-01T00:00:00",
        "started_at": "2026-01-01T00:00:01",
        "completed_at": "2026-01-01T00:00:02",
        "returncode": 0,
        "error": None,
        "args": {
            "output": str(result_file),
            "provenance-output": str(job_dir / "model-provenance.json"),
        },
    }
    (job_dir / "metadata.json").write_text(
        json.dumps(metadata), encoding="utf-8"
    )
    manager = JobManager(jobs_dir=jobs_dir)

    result = manager.get_job_result(job_id)

    assert result["status"] == "error"
    assert "provenance" in result["error"].lower()


def test_batch_submission_never_defaults_output_to_input(server_module):
    server, calls = server_module
    input_file = "/data1024/macromnex/tmp/codontransformer_mcp/input.CSV"

    payload = server.submit_batch_optimization.fn(input_file=input_file)

    assert payload["status"] == "submitted"
    assert calls[0]["args"]["output"] != input_file
    assert calls[0]["args"]["output"].startswith("@JOB_DIR@/")
    assert calls[0]["args"]["summary-output"].startswith("@JOB_DIR@/")


def test_deterministic_variants_require_single_sequence(server_module):
    server, calls = server_module

    payload = server.submit_sequence_variants.fn(
        protein="MWWMW", num_sequences=5, deterministic=True
    )

    assert payload["status"] == "error"
    assert "deterministic" in payload["error"].lower()
    assert calls == []


def test_deterministic_single_variant_is_submitted(server_module):
    server, calls = server_module

    payload = server.submit_sequence_variants.fn(
        protein="MWWMW", num_sequences=1, deterministic=True
    )

    assert payload["status"] == "submitted"
    assert calls[0]["args"]["deterministic"] is True


def test_multi_sequence_cli_rejects_deterministic_multiple_sequences():
    script = ROOT / "scripts" / "multi_sequence_generation.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--input",
            "MWWMW",
            "--num-sequences",
            "2",
            "--deterministic",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        env=os.environ.copy()
        | {"CUDA_VISIBLE_DEVICES": "", "PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert result.returncode == 2
    assert "deterministic requires num_sequences=1" in result.stderr


def test_batch_variants_submits_all_proteins(server_module):
    server, calls = server_module

    payload = server.submit_batch_variants.fn(
        proteins=["MWWMW", "MSEKYIV"], num_sequences_per_protein=1
    )

    assert payload["status"] == "submitted"
    assert calls[0]["script_path"].endswith("batch_variants.py")
    submitted = json.loads(calls[0]["args"]["proteins-json"])
    assert submitted == ["MWWMW", "MSEKYIV"]


def test_batch_variants_rejects_empty_list(server_module):
    server, calls = server_module
    try:
        payload = server.submit_batch_variants.fn(proteins=[])
    except Exception as exc:
        payload = {"status": "exception", "error": str(exc)}

    assert payload["status"] == "error"
    assert calls == []


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("submit_sequence_variants", {"protein": "MWWMW"}),
        (
            "submit_batch_optimization",
            {"input_file": "/data1024/input.csv"},
        ),
        ("submit_organism_comparison", {"protein": "MWWMW"}),
        ("submit_batch_variants", {"proteins": ["MWWMW"]}),
    ],
)
def test_async_submissions_request_job_provenance(
    server_module, tool_name, arguments
):
    server, calls = server_module

    payload = getattr(server, tool_name).fn(**arguments)

    assert payload["status"] == "submitted"
    assert (
        calls[0]["args"]["provenance-output"]
        == "@JOB_DIR@/model-provenance.json"
    )


@pytest.mark.parametrize(
    "script_name",
    [
        "multi_sequence_generation.py",
        "batch_optimization.py",
        "organism_comparison.py",
        "batch_variants.py",
    ],
)
def test_async_scripts_expose_provenance_output(script_name):
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script_name), "--help"],
        capture_output=True,
        text=True,
        timeout=30,
        env=os.environ.copy() | {"PYTHONDONTWRITEBYTECODE": "1"},
    )

    assert result.returncode == 0, result.stderr
    assert "--provenance-output" in result.stdout


def test_manager_recovers_and_cancels_running_job(tmp_path):
    jobs_dir = tmp_path / "jobs"
    job_id = "abcdef12"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True)
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        start_new_session=True,
    )
    try:
        metadata = {
            "job_id": job_id,
            "job_name": "recovered",
            "status": "running",
            "submitted_at": "2026-01-01T00:00:00",
            "started_at": "2026-01-01T00:00:01",
            "completed_at": None,
            "error": None,
            "pid": child.pid,
            "process_group": os.getpgid(child.pid),
            "pid_start_ticks": _process_start_ticks(child.pid),
        }
        (job_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
        manager = JobManager(jobs_dir=jobs_dir)

        assert manager.get_job_status(job_id)["status"] == "running"
        cancelled = manager.cancel_job(job_id)
        assert cancelled["status"] == "success"
        assert wait_terminal(manager, job_id)["status"] == "cancelled"
        child.wait(timeout=5)
    finally:
        if child.poll() is None:
            os.killpg(os.getpgid(child.pid), signal.SIGKILL)
            child.wait(timeout=5)


def test_manager_marks_dead_running_job_failed_on_init(tmp_path):
    jobs_dir = tmp_path / "jobs"
    job_id = "abcdef12"
    job_dir = jobs_dir / job_id
    job_dir.mkdir(parents=True)
    metadata = {
        "job_id": job_id,
        "job_name": "dead",
        "status": "running",
        "submitted_at": "2026-01-01T00:00:00",
        "started_at": "2026-01-01T00:00:01",
        "completed_at": None,
        "error": None,
        "pid": 99999999,
        "process_group": 99999999,
    }
    (job_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")

    manager = JobManager(jobs_dir=jobs_dir)
    status = manager.get_job_status(job_id)

    assert status["status"] == "failed"
    assert "interrupted" in status["error"].lower()
