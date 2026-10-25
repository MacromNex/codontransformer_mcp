"""Regression coverage for JobManager lifecycle and persistence races."""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from jobs.manager import JobManager, _process_start_ticks


WORKER = r"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--sleep", type=float, required=True)
parser.add_argument("--output", required=True)
parser.add_argument("--started-marker", required=True)
parser.add_argument("--spawn-child", action="store_true")
parser.add_argument("--child-marker")
parser.add_argument("--ignore-term-child", action="store_true")
parser.add_argument("--exit-after-spawn", action="store_true")
args = parser.parse_args()
Path(args.started_marker).write_text("started\n", encoding="utf-8")
if args.spawn_child:
    child_code = "import time; time.sleep(120)"
    if args.ignore_term_child:
        child_code = (
            "import signal, time; "
            "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
            "time.sleep(120)"
        )
    child = subprocess.Popen([sys.executable, "-c", child_code])
    Path(args.child_marker).write_text(str(child.pid), encoding="utf-8")
if not args.exit_after_spawn:
    time.sleep(args.sleep)
Path(args.output).write_text(json.dumps({"status": "ok"}), encoding="utf-8")
"""


TERMINAL = {"completed", "failed", "cancelled"}


def wait_terminal(manager: JobManager, job_id: str, timeout: float = 8.0) -> dict:
    deadline = time.monotonic() + timeout
    last = {}
    while time.monotonic() < deadline:
        last = manager.get_job_status(job_id)
        if last.get("status") in TERMINAL:
            return last
        time.sleep(0.01)
    return {"status": "timeout", "last": last}


def wait_file(path: Path, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.is_file():
            return True
        time.sleep(0.01)
    return False


def pid_alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().split()[2]
        if state == "Z":
            return False
    except (FileNotFoundError, IndexError, OSError):
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def wait_dead(pid: int, timeout: float = 3.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return True
        time.sleep(0.02)
    return not pid_alive(pid)


@pytest.fixture
def manager(tmp_path):
    script = tmp_path / "worker.py"
    script.write_text(WORKER, encoding="utf-8")
    instance = JobManager(jobs_dir=tmp_path / "jobs")
    instance._test_worker = str(script)
    return instance


def args_for(manager: JobManager, *, sleep: float = 0.5, child: bool = False) -> dict:
    values = {
        "sleep": sleep,
        "output": "@JOB_DIR@/output.json",
        "started-marker": "@JOB_DIR@/started",
    }
    if child:
        values.update(
            {
                "spawn-child": True,
                "child-marker": "@JOB_DIR@/child.pid",
            }
        )
    return values


def test_cancel_before_runner_start_remains_cancelled(manager, monkeypatch):
    captured = []
    original_start = manager._start_job

    def delayed_start(*args):
        captured.append(args)

    monkeypatch.setattr(manager, "_start_job", delayed_start)
    submitted = manager.submit_job(
        manager._test_worker,
        args_for(manager),
        job_name="pending-cancel",
    )
    cancelled = manager.cancel_job(submitted["job_id"])
    assert cancelled["status"] == "success"

    original_start(*captured[0])
    time.sleep(0.3)
    status = manager.get_job_status(submitted["job_id"])

    assert status["status"] == "cancelled"
    assert not (
        manager._job_dir(submitted["job_id"]) / "started"
    ).exists()


def test_metadata_writes_remain_parseable_under_concurrency(
    manager,
    monkeypatch,
):
    monkeypatch.setattr(manager, "_start_job", lambda *args: None)
    submitted = manager.submit_job(
        manager._test_worker,
        args_for(manager),
        job_name="metadata-race",
    )
    job_id = submitted["job_id"]
    base = manager._load_metadata(job_id)
    errors = []
    read_failures = []
    stop = False

    def writer(index: int):
        metadata = dict(base)
        metadata["writer"] = index
        metadata["payload"] = f"{index}-" + ("x" * 20_000)
        manager._save_metadata(job_id, metadata)

    def reader():
        while not stop:
            try:
                value = manager._load_metadata(job_id)
                if value is None:
                    read_failures.append("None")
            except Exception as exc:
                read_failures.append(str(exc))

    with concurrent.futures.ThreadPoolExecutor(max_workers=20) as pool:
        futures = [pool.submit(writer, index) for index in range(40)]
        reader_future = pool.submit(reader)
        for future in futures:
            try:
                future.result()
            except Exception as exc:
                errors.append(str(exc))
        stop = True
        reader_future.result()

    assert errors == []
    assert read_failures == []
    assert isinstance(manager._load_metadata(job_id), dict)


def test_manifest_writes_are_atomic_under_concurrency(manager, monkeypatch):
    monkeypatch.setattr(manager, "_start_job", lambda *args: None)
    submitted = manager.submit_job(
        manager._test_worker,
        args_for(manager),
        job_name="manifest-race",
    )
    job_id = submitted["job_id"]
    job_dir = manager._job_dir(job_id)
    (job_dir / "output.json").write_text('{"status":"ok"}', encoding="utf-8")
    metadata = manager._load_metadata(job_id)
    errors = []

    def write_manifest(index: int):
        variant = dict(metadata)
        variant["returncode"] = index
        variant["status"] = "completed"
        manager._write_artifact_manifest(job_id, variant)

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(write_manifest, index) for index in range(30)]
        for future in futures:
            try:
                future.result()
            except Exception as exc:
                errors.append(str(exc))

    assert errors == []
    manifest = json.loads(
        (job_dir / "artifact-manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["job_id"] == job_id


def test_native_cancel_terminates_descendant_process_group(manager):
    submitted = manager.submit_job(
        manager._test_worker,
        args_for(manager, sleep=10, child=True),
        job_name="child-cleanup",
    )
    job_id = submitted["job_id"]
    child_marker = manager._job_dir(job_id) / "child.pid"
    assert wait_file(child_marker)
    child_pid = int(child_marker.read_text(encoding="utf-8"))

    cancelled = manager.cancel_job(job_id)
    terminal = wait_terminal(manager, job_id)

    assert cancelled["status"] == "success"
    assert terminal["status"] == "cancelled"
    assert wait_dead(child_pid)


def test_completed_status_is_immediately_result_readable(manager):
    submitted = manager.submit_job(
        manager._test_worker,
        args_for(manager, sleep=0.01),
        job_name="result-readiness",
    )
    terminal = wait_terminal(manager, submitted["job_id"])
    result = manager.get_job_result(submitted["job_id"])

    assert terminal["status"] == "completed"
    assert result["status"] == "success"
    assert result["result"]["artifacts"]


def test_recovery_honors_cancel_request_for_dead_process(tmp_path):
    job_id = "abcdef12"
    job_dir = tmp_path / "jobs" / job_id
    job_dir.mkdir(parents=True)
    (job_dir / "metadata.json").write_text(
        json.dumps(
            {
                "job_id": job_id,
                "job_name": "recovered-cancel",
                "script": "/does/not/exist.py",
                "args": {},
                "status": "running",
                "cancel_requested": True,
                "pid": 99999999,
                "process_group": 99999999,
                "pid_start_ticks": 123,
                "submitted_at": "2026-01-01T00:00:00",
                "started_at": "2026-01-01T00:00:01",
                "completed_at": None,
                "error": None,
            }
        ),
        encoding="utf-8",
    )

    recovered = JobManager(jobs_dir=tmp_path / "jobs")

    status = recovered.get_job_status(job_id)
    assert status["status"] == "cancelled"
    assert (job_dir / "artifact-manifest.json").is_file()


def test_recovery_refuses_unverified_group_after_leader_exit(tmp_path):
    child_marker = tmp_path / "child.pid"
    leader_code = (
        "import subprocess, sys, time; "
        "from pathlib import Path; "
        "child = subprocess.Popen([sys.executable, '-c', "
        "'import time; time.sleep(120)']); "
        "Path(sys.argv[1]).write_text(str(child.pid)); "
        "time.sleep(0.05)"
    )
    leader = subprocess.Popen(
        [sys.executable, "-c", leader_code, str(child_marker)],
        start_new_session=True,
    )
    start_ticks = _process_start_ticks(leader.pid)
    process_group = os.getpgid(leader.pid)
    leader.wait(timeout=5)
    assert wait_file(child_marker)
    child_pid = int(child_marker.read_text(encoding="utf-8"))
    try:
        job_id = "abcdef12"
        job_dir = tmp_path / "jobs" / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "job_name": "recovered-group",
                    "script": "/does/not/exist.py",
                    "args": {},
                    "status": "running",
                    "cancel_requested": True,
                    "pid": leader.pid,
                    "process_group": process_group,
                    "pid_start_ticks": start_ticks,
                    "submitted_at": "2026-01-01T00:00:00",
                    "started_at": "2026-01-01T00:00:01",
                    "completed_at": None,
                    "error": None,
                }
            ),
            encoding="utf-8",
        )

        recovered = JobManager(jobs_dir=tmp_path / "jobs")

        status = recovered.get_job_status(job_id)
        assert status["status"] == "failed"
        assert "unverified descendants" in status["error"].lower()
        assert pid_alive(child_pid)
    finally:
        if pid_alive(child_pid):
            try:
                os.killpg(process_group, 9)
            except ProcessLookupError:
                pass


def test_recovery_refuses_pid_identity_mismatch(tmp_path):
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    try:
        job_id = "abcdef12"
        job_dir = tmp_path / "jobs" / job_id
        job_dir.mkdir(parents=True)
        actual_start = _process_start_ticks(process.pid)
        assert actual_start is not None
        (job_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "job_name": "pid-reuse",
                    "script": "/does/not/exist.py",
                    "args": {},
                    "status": "running",
                    "cancel_requested": False,
                    "pid": process.pid,
                    "process_group": os.getpgid(process.pid),
                    "pid_start_ticks": actual_start + 1,
                    "submitted_at": "2026-01-01T00:00:00",
                    "started_at": "2026-01-01T00:00:01",
                    "completed_at": None,
                    "error": None,
                }
            ),
            encoding="utf-8",
        )

        recovered = JobManager(jobs_dir=tmp_path / "jobs")

        status = recovered.get_job_status(job_id)
        assert status["status"] == "failed"
        assert "identity mismatch" in status["error"].lower()
        assert pid_alive(process.pid)
    finally:
        try:
            os.killpg(process.pid, 9)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)


def test_recovery_refuses_pid_group_mismatch(tmp_path):
    leader = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    other_group = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    try:
        job_id = "abcdef12"
        job_dir = tmp_path / "jobs" / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "job_name": "wrong-group",
                    "script": "/does/not/exist.py",
                    "args": {},
                    "status": "running",
                    "cancel_requested": False,
                    "pid": leader.pid,
                    "process_group": os.getpgid(other_group.pid),
                    "pid_start_ticks": _process_start_ticks(leader.pid),
                    "submitted_at": "2026-01-01T00:00:00",
                    "started_at": "2026-01-01T00:00:01",
                    "completed_at": None,
                    "error": None,
                }
            ),
            encoding="utf-8",
        )

        recovered = JobManager(jobs_dir=tmp_path / "jobs")

        status = recovered.get_job_status(job_id)
        assert status["status"] == "failed"
        assert "identity mismatch" in status["error"].lower()
        assert pid_alive(leader.pid)
        assert pid_alive(other_group.pid)
    finally:
        for process in (leader, other_group):
            try:
                os.killpg(os.getpgid(process.pid), 9)
            except ProcessLookupError:
                pass
            process.wait(timeout=5)


def test_recovery_does_not_signal_legacy_job_without_identity(tmp_path):
    process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    try:
        job_id = "abcdef12"
        job_dir = tmp_path / "jobs" / job_id
        job_dir.mkdir(parents=True)
        (job_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "job_id": job_id,
                    "job_name": "legacy-cancel",
                    "script": "/does/not/exist.py",
                    "args": {},
                    "status": "running",
                    "cancel_requested": True,
                    "pid": process.pid,
                    "process_group": os.getpgid(process.pid),
                    "submitted_at": "2026-01-01T00:00:00",
                    "started_at": "2026-01-01T00:00:01",
                    "completed_at": None,
                    "error": None,
                }
            ),
            encoding="utf-8",
        )

        recovered = JobManager(jobs_dir=tmp_path / "jobs")

        status = recovered.get_job_status(job_id)
        assert status["status"] == "failed"
        assert "legacy" in status["error"].lower()
        assert pid_alive(process.pid)
    finally:
        try:
            os.killpg(process.pid, 9)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)


def test_cancel_escalates_to_sigkill_for_ignored_sigterm(manager):
    submitted = manager.submit_job(
        manager._test_worker,
        {
            **args_for(manager, sleep=10, child=True),
            "ignore-term-child": True,
        },
        job_name="sigkill-escalation",
    )
    child_marker = manager._job_dir(submitted["job_id"]) / "child.pid"
    assert wait_file(child_marker)
    child_pid = int(child_marker.read_text(encoding="utf-8"))
    time.sleep(0.5)

    cancelled = manager.cancel_job(submitted["job_id"])

    assert cancelled["status"] == "success"
    assert wait_dead(child_pid, timeout=5)


def test_native_completion_reaps_descendants_before_publishing(manager):
    submitted = manager.submit_job(
        manager._test_worker,
        {
            **args_for(manager, sleep=10, child=True),
            "exit-after-spawn": True,
        },
        job_name="native-child-completion",
    )
    child_marker = manager._job_dir(submitted["job_id"]) / "child.pid"
    assert wait_file(child_marker)
    child_pid = int(child_marker.read_text(encoding="utf-8"))

    terminal = wait_terminal(manager, submitted["job_id"])

    assert terminal["status"] == "completed"
    assert wait_dead(child_pid)


def test_process_group_liveness_handles_spaces_in_comm(tmp_path):
    from jobs.manager import _process_group_alive

    ready = tmp_path / "ready"
    process = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                "import ctypes, time; from pathlib import Path; "
                "ctypes.CDLL(None).prctl(15, b'worker proc', 0, 0, 0); "
                f"Path({str(ready)!r}).write_text('ready'); "
                "time.sleep(30)"
            ),
        ],
        start_new_session=True,
    )
    try:
        assert wait_file(ready)
        assert _process_group_alive(os.getpgid(process.pid))
    finally:
        try:
            os.killpg(os.getpgid(process.pid), 9)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
