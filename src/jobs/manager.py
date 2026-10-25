#!/usr/bin/env python3
"""Job management for long-running tasks."""

import uuid
import hashlib
import json
import os
import re
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any
from enum import Enum
import sys

# Add script paths for imports
SCRIPT_DIR = Path(__file__).parent.parent.resolve()
MCP_ROOT = SCRIPT_DIR.parent
SCRIPTS_DIR = MCP_ROOT / "scripts"

try:
    from loguru import logger
except ImportError:
    # Fallback logger if loguru not available
    import logging
    logger = logging.getLogger(__name__)
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
    logger.addHandler(handler)


class JobStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_STATUSES = {
    JobStatus.COMPLETED.value,
    JobStatus.FAILED.value,
    JobStatus.CANCELLED.value,
}


def _pid_alive(pid: int) -> bool:
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
        state = raw.rsplit(")", 1)[1].split()[0]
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


def _process_start_ticks(pid: int) -> int | None:
    """Read Linux process start time used to guard against PID reuse."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
        fields = raw.rsplit(")", 1)[1].split()
        return int(fields[19])
    except (FileNotFoundError, IndexError, OSError, ValueError):
        return None


def _process_group_alive(process_group: int) -> bool:
    """Return whether a process group has any non-zombie member."""
    proc_root = Path("/proc")
    if proc_root.is_dir():
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                raw = (entry / "stat").read_text()
                fields = raw.rsplit(")", 1)[1].split()
                if (
                    len(fields) > 2
                    and fields[0] != "Z"
                    and int(fields[2]) == process_group
                ):
                    return True
            except (FileNotFoundError, IndexError, OSError, ValueError):
                continue
        return False
    try:
        os.killpg(process_group, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class RecoveredProcess:
    """Handle for a job process that outlived its originating manager."""

    def __init__(
        self,
        pid: int,
        process_group: int,
        pid_start_ticks: int | None = None,
        identity_verified: bool = False,
    ):
        self.pid = pid
        self.process_group = process_group
        self.pid_start_ticks = pid_start_ticks
        self.identity_verified = identity_verified

    def poll(self):
        return (
            None
            if _pid_alive(self.pid) or _process_group_alive(self.process_group)
            else 0
        )

    def terminate(self):
        try:
            os.killpg(self.process_group, signal.SIGTERM)
        except ProcessLookupError:
            pass

    def kill(self):
        try:
            os.killpg(self.process_group, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def wait(self, timeout: float):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.poll() is not None:
                return 0
            time.sleep(0.05)
        raise subprocess.TimeoutExpired(f"pid {self.pid}", timeout)


class JobManager:
    """Manages asynchronous job execution."""

    def __init__(self, jobs_dir: Path = None):
        configured_dir = jobs_dir or os.environ.get("CODONTRANSFORMER_JOBS_DIR")
        self.jobs_dir = (
            Path(configured_dir)
            if configured_dir
            else Path(__file__).parent.parent.parent / "jobs"
        ).resolve()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._running_jobs: Dict[str, subprocess.Popen | RecoveredProcess] = {}
        self._job_locks: Dict[str, threading.RLock] = {}
        self._job_locks_guard = threading.Lock()
        self._reconcile_jobs()

    def _job_lock(self, job_id: str) -> threading.RLock:
        with self._job_locks_guard:
            lock = self._job_locks.get(job_id)
            if lock is None:
                lock = threading.RLock()
                self._job_locks[job_id] = lock
            return lock

    def _job_dir(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{8}", job_id):
            raise ValueError("Invalid job ID")
        job_dir = (self.jobs_dir / job_id).resolve()
        if job_dir.parent != self.jobs_dir:
            raise ValueError("Invalid job ID")
        return job_dir

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        return _pid_alive(pid)

    def _reconcile_jobs(self):
        for job_dir in self.jobs_dir.iterdir():
            if not job_dir.is_dir():
                continue
            job_id = job_dir.name
            try:
                self._job_dir(job_id)
            except ValueError:
                continue
            metadata = self._load_metadata(job_id)
            if not metadata or metadata.get("status") not in {
                JobStatus.PENDING.value,
                JobStatus.RUNNING.value,
            }:
                continue
            with self._job_lock(job_id):
                metadata = self._load_metadata(job_id)
                if not metadata or metadata.get("status") in TERMINAL_STATUSES:
                    continue
                pid = metadata.get("pid")
                process_group = metadata.get("process_group", pid)
                pid_start_ticks = metadata.get("pid_start_ticks")
                leader_alive = isinstance(pid, int) and self._pid_alive(pid)
                group_alive = (
                    isinstance(process_group, int)
                    and process_group > 0
                    and _process_group_alive(process_group)
                )

                if pid_start_ticks is None:
                    if metadata.get("cancel_requested") and (
                        leader_alive or group_alive
                    ):
                        metadata["status"] = JobStatus.FAILED.value
                        metadata["error"] = (
                            "Cancellation requested for a legacy job without "
                            "verified process identity"
                        )
                        self._publish_terminal_locked(job_id, metadata, [])
                    elif leader_alive:
                        recovered = RecoveredProcess(
                            pid,
                            process_group,
                            identity_verified=False,
                        )
                        self._running_jobs[job_id] = recovered
                    elif group_alive:
                        metadata["status"] = JobStatus.FAILED.value
                        metadata["error"] = (
                            "Recovered legacy job leader exited while its "
                            "process group remains; refusing to signal "
                            "unverified descendants"
                        )
                        self._publish_terminal_locked(job_id, metadata, [])
                    elif metadata.get("cancel_requested"):
                        metadata["status"] = JobStatus.CANCELLED.value
                        self._publish_terminal_locked(job_id, metadata, [])
                    else:
                        metadata["status"] = JobStatus.FAILED.value
                        metadata["error"] = (
                            "Process interrupted before manager restart"
                        )
                        self._publish_terminal_locked(job_id, metadata, [])
                    continue

                actual_start = (
                    _process_start_ticks(pid)
                    if isinstance(pid, int) and leader_alive
                    else None
                )
                actual_group = None
                if isinstance(pid, int) and leader_alive:
                    try:
                        actual_group = os.getpgid(pid)
                    except ProcessLookupError:
                        actual_group = None
                if leader_alive and (
                    actual_start != pid_start_ticks
                    or actual_group != process_group
                ):
                    metadata["status"] = JobStatus.FAILED.value
                    metadata["error"] = (
                        "Process identity mismatch during job recovery"
                    )
                    self._publish_terminal_locked(job_id, metadata, [])
                    continue

                if leader_alive:
                    recovered = RecoveredProcess(
                        pid,
                        process_group,
                        pid_start_ticks=pid_start_ticks,
                        identity_verified=True,
                    )
                    if metadata.get("cancel_requested"):
                        terminated = self._terminate_process_group(
                            recovered,
                            process_group,
                        )
                        if terminated:
                            metadata["status"] = JobStatus.CANCELLED.value
                            metadata["error"] = None
                        else:
                            metadata["status"] = JobStatus.FAILED.value
                            metadata["error"] = (
                                "Recovery could not terminate the "
                                "cancel-requested process group"
                            )
                        self._publish_terminal_locked(job_id, metadata, [])
                    else:
                        self._running_jobs[job_id] = recovered
                    continue

                if group_alive:
                    metadata["status"] = JobStatus.FAILED.value
                    metadata["error"] = (
                        "Recovered job leader exited while its process group "
                        "remains; refusing to signal unverified descendants"
                    )
                    self._publish_terminal_locked(job_id, metadata, [])
                    continue

                if metadata.get("cancel_requested"):
                    metadata["status"] = JobStatus.CANCELLED.value
                    self._publish_terminal_locked(job_id, metadata, [])
                else:
                    metadata["status"] = JobStatus.FAILED.value
                    metadata["error"] = (
                        "Process interrupted before manager restart"
                    )
                    self._publish_terminal_locked(job_id, metadata, [])

    def _refresh_recovered(self, job_id: str):
        process = self._running_jobs.get(job_id)
        if not isinstance(process, RecoveredProcess) or process.poll() is None:
            return
        with self._job_lock(job_id):
            metadata = self._load_metadata(job_id)
            if metadata and metadata.get("status") not in TERMINAL_STATUSES:
                artifacts = self._collect_artifacts(
                    job_id,
                    metadata.get("args", {}),
                )
                if metadata.get("cancel_requested"):
                    metadata["status"] = JobStatus.CANCELLED.value
                    artifacts = []
                else:
                    metadata["status"] = (
                        JobStatus.COMPLETED.value
                        if artifacts
                        else JobStatus.FAILED.value
                    )
                    if not artifacts:
                        metadata["error"] = (
                            "Process exited after manager restart without "
                            "output artifacts"
                        )
                self._publish_terminal_locked(job_id, metadata, artifacts)
            self._running_jobs.pop(job_id, None)

    @staticmethod
    def _resolve_job_args(job_dir: Path, args: Dict[str, Any]) -> Dict[str, Any]:
        resolved = {}
        for key, value in args.items():
            if value is None:
                continue
            if isinstance(value, str):
                value = value.replace("@JOB_DIR@", str(job_dir))
            resolved[key] = value
        return resolved

    def _collect_artifacts(
        self, job_id: str, args: Dict[str, Any]
    ) -> list[Dict[str, Any]]:
        artifact_args = {
            "output",
            "output_file",
            "stats-output",
            "stats_output_file",
            "summary-output",
            "plot-dir",
            "provenance-output",
        }
        job_dir = self._job_dir(job_id)
        ignored = {
            (job_dir / "metadata.json").resolve(),
            (job_dir / "job.log").resolve(),
            (job_dir / "artifact-manifest.json").resolve(),
        }
        seen: set[Path] = set()
        artifacts = []
        for key, value in args.items():
            if key not in artifact_args or not isinstance(value, str) or not value:
                continue
            path = Path(value)
            candidates = []
            if path.is_file():
                candidates = [path]
            elif path.is_dir():
                candidates = [item for item in path.rglob("*") if item.is_file()]
            for candidate in candidates:
                resolved = candidate.resolve()
                if resolved in seen or resolved in ignored:
                    continue
                seen.add(resolved)
                artifacts.append(
                    {
                        "arg": key,
                        "path": str(resolved),
                        "size": resolved.stat().st_size,
                        "sha256": self._sha256(resolved),
                    }
                )
        return sorted(artifacts, key=lambda item: item["path"])

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _validate_model_provenance(provenance: Any) -> Optional[str]:
        if not isinstance(provenance, dict):
            return "Model provenance must be a JSON object"
        required = {
            "model_id",
            "revision",
            "sha256",
            "size_bytes",
            "snapshot_path",
            "cache_dir",
            "code_source",
            "verified",
            "device",
        }
        missing = sorted(required - set(provenance))
        if missing:
            return f"Model provenance missing fields: {missing}"
        errors = []
        if not re.fullmatch(r"[0-9a-f]{40}", str(provenance["revision"])):
            errors.append("revision")
        if not re.fullmatch(
            r"[0-9a-f]{64}", str(provenance["sha256"]).lower()
        ):
            errors.append("sha256")
        size_bytes = provenance["size_bytes"]
        if (
            isinstance(size_bytes, bool)
            or not isinstance(size_bytes, int)
            or size_bytes <= 0
        ):
            errors.append("size_bytes")
        for field in ("model_id", "snapshot_path", "cache_dir", "device"):
            if not isinstance(provenance[field], str) or not provenance[field]:
                errors.append(field)
        code_source = provenance["code_source"]
        if not isinstance(code_source, dict):
            errors.append("code_source")
        elif code_source.get("mode") == "installed_package":
            if (
                not isinstance(code_source.get("version"), str)
                or not code_source["version"]
            ):
                errors.append("code_source.version")
            if (
                not isinstance(code_source.get("path"), str)
                or not code_source["path"]
            ):
                errors.append("code_source.path")
            if not isinstance(
                code_source.get("local_override_requested"), bool
            ):
                errors.append("code_source.local_override_requested")
            ignored = code_source.get("ignored_local_path")
            if ignored is not None and not isinstance(ignored, str):
                errors.append("code_source.ignored_local_path")
        elif code_source.get("mode") == "local_override":
            if (
                not isinstance(code_source.get("path"), str)
                or not code_source["path"]
            ):
                errors.append("code_source.path")
            if not re.fullmatch(
                r"[0-9a-f]{40}", str(code_source.get("commit") or "")
            ):
                errors.append("code_source.commit")
            if not isinstance(code_source.get("dirty"), bool):
                errors.append("code_source.dirty")
        else:
            errors.append("code_source.mode")
        if provenance["verified"] is not True:
            errors.append("verified")
        if errors:
            return "Model provenance has invalid fields: " + ", ".join(
                sorted(set(errors))
            )
        return None

    def _write_artifact_manifest(
        self,
        job_id: str,
        metadata: Dict[str, Any],
        artifacts: Optional[list[Dict[str, Any]]] = None,
    ):
        with self._job_lock(job_id):
            return self._write_artifact_manifest_locked(
                job_id,
                metadata,
                artifacts,
            )

    def _write_artifact_manifest_locked(
        self,
        job_id: str,
        metadata: Dict[str, Any],
        artifacts: Optional[list[Dict[str, Any]]] = None,
    ):
        job_dir = self._job_dir(job_id)
        configured_provenance = metadata.get("args", {}).get(
            "provenance-output"
        )
        provenance_path = (
            Path(configured_provenance)
            if configured_provenance
            else job_dir / "model-provenance.json"
        )
        model_provenance = None
        model_provenance_error = None
        if configured_provenance and not provenance_path.is_file():
            model_provenance_error = (
                f"Requested model provenance file is missing: {provenance_path}"
            )
        elif provenance_path.exists():
            try:
                model_provenance = json.loads(
                    provenance_path.read_text(encoding="utf-8")
                )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                model_provenance_error = (
                    f"Invalid model provenance JSON: {exc}"
                )
            else:
                model_provenance_error = self._validate_model_provenance(
                    model_provenance
                )
        manifest = {
            "job_id": job_id,
            "job_name": metadata.get("job_name"),
            "status": metadata.get("status"),
            "script": metadata.get("script"),
            "submitted_at": metadata.get("submitted_at"),
            "started_at": metadata.get("started_at"),
            "completed_at": metadata.get("completed_at"),
            "returncode": metadata.get("returncode"),
            "error": metadata.get("error"),
            "model_provenance": model_provenance,
            "model_provenance_error": model_provenance_error,
            "artifacts": (
                artifacts
                if artifacts is not None
                else self._collect_artifacts(job_id, metadata.get("args", {}))
            ),
        }
        manifest_path = job_dir / "artifact-manifest.json"
        self._atomic_write_json(manifest_path, manifest)
        return manifest

    @staticmethod
    def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
        """Atomically replace a JSON file using a unique same-directory temp."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_name, path)
            dir_fd = os.open(
                path.parent,
                os.O_RDONLY | getattr(os, "O_DIRECTORY", 0),
            )
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        except Exception:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            raise

    def _publish_terminal_locked(
        self,
        job_id: str,
        metadata: Dict[str, Any],
        artifacts: Optional[list[Dict[str, Any]]] = None,
    ) -> None:
        """Publish manifest before making terminal metadata visible."""
        metadata["completed_at"] = (
            metadata.get("completed_at") or datetime.now().isoformat()
        )
        self._write_artifact_manifest_locked(job_id, metadata, artifacts)
        self._save_metadata(job_id, metadata)

    @staticmethod
    def _terminate_process_group(
        process: subprocess.Popen | RecoveredProcess,
        process_group: int,
        timeout: float = 5.0,
    ) -> bool:
        """Terminate every non-zombie member of a job process group."""
        if not _process_group_alive(process_group):
            try:
                process.wait(timeout=0.5)
            except (subprocess.TimeoutExpired, AttributeError):
                pass
            return True
        try:
            os.killpg(process_group, signal.SIGTERM)
        except ProcessLookupError:
            return True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                process.wait(timeout=0.05)
            except (subprocess.TimeoutExpired, AttributeError):
                pass
            if not _process_group_alive(process_group):
                return True
        try:
            os.killpg(process_group, signal.SIGKILL)
        except ProcessLookupError:
            return True
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if not _process_group_alive(process_group):
                return True
            time.sleep(0.02)
        return not _process_group_alive(process_group)

    def submit_job(
        self,
        script_path: str,
        args: Dict[str, Any],
        job_name: str = None
    ) -> Dict[str, Any]:
        """Submit a new job for background execution.

        Args:
            script_path: Path to the script to run
            args: Arguments to pass to the script
            job_name: Optional name for the job

        Returns:
            Dict with job_id and status
        """
        job_id = str(uuid.uuid4())[:8]
        job_dir = self._job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        args = self._resolve_job_args(job_dir, args)

        # Save job metadata
        metadata = {
            "job_id": job_id,
            "job_name": job_name or f"job_{job_id}",
            "script": script_path,
            "args": args,
            "status": JobStatus.PENDING.value,
            "cancel_requested": False,
            "pid_start_ticks": None,
            "submitted_at": datetime.now().isoformat(),
            "started_at": None,
            "completed_at": None,
            "error": None
        }

        self._save_metadata(job_id, metadata)

        # Start job in background
        self._start_job(job_id, script_path, args, job_dir)

        return {
            "status": "submitted",
            "job_id": job_id,
            "message": f"Job submitted. Use get_job_status('{job_id}') to check progress."
        }

    def _start_job(self, job_id: str, script_path: str, args: Dict, job_dir: Path):
        """Start job execution in background thread."""
        def run_job():
            process = None
            metadata = {}
            try:
                with self._job_lock(job_id):
                    metadata = self._load_metadata(job_id)
                    if not metadata or metadata.get("status") in TERMINAL_STATUSES:
                        return
                    if metadata.get("cancel_requested"):
                        metadata["status"] = JobStatus.CANCELLED.value
                        self._publish_terminal_locked(job_id, metadata, [])
                        return

                # Determine Python executable - prefer environment python
                env_python = MCP_ROOT / "env" / "bin" / "python"
                if env_python.exists():
                    python_cmd = str(env_python)
                else:
                    python_cmd = sys.executable

                # Build command
                cmd = [python_cmd, script_path]
                for key, value in args.items():
                    if value is not None:
                        if key == "input" and isinstance(value, list):
                            # Handle list inputs (for batch processing)
                            cmd.extend([f"--{key}"] + value)
                        elif isinstance(value, bool):
                            if value:
                                cmd.append(f"--{key}")
                        else:
                            cmd.extend([f"--{key}", str(value)])

                # Set output paths
                output_file = job_dir / "output.json"
                if "output" not in args and "output_file" not in args:
                    cmd.extend(["--output", str(output_file)])

                logger.info(f"Starting job {job_id}: {' '.join(cmd)}")

                log_file = job_dir / "job.log"
                with self._job_lock(job_id):
                    metadata = self._load_metadata(job_id)
                    if not metadata or metadata.get("status") in TERMINAL_STATUSES:
                        return
                    if metadata.get("cancel_requested"):
                        metadata["status"] = JobStatus.CANCELLED.value
                        self._publish_terminal_locked(job_id, metadata, [])
                        return
                    log_handle = open(log_file, 'w')
                    try:
                        process = subprocess.Popen(
                            cmd,
                            stdout=log_handle,
                            stderr=subprocess.STDOUT,
                            cwd=str(MCP_ROOT),
                            env=dict(os.environ, PYTHONPATH=str(SCRIPTS_DIR)),
                            start_new_session=True,
                        )
                    finally:
                        log_handle.close()
                    self._running_jobs[job_id] = process
                    metadata["status"] = JobStatus.RUNNING.value
                    metadata["started_at"] = datetime.now().isoformat()
                    metadata["pid"] = process.pid
                    metadata["process_group"] = os.getpgid(process.pid)
                    metadata["pid_start_ticks"] = _process_start_ticks(
                        process.pid
                    )
                    self._save_metadata(job_id, metadata)

                process.wait()

                process_group = metadata.get("process_group")
                group_cleaned = True
                if (
                    isinstance(process_group, int)
                    and _process_group_alive(process_group)
                ):
                    group_cleaned = self._terminate_process_group(
                        process,
                        process_group,
                    )

                with self._job_lock(job_id):
                    latest = self._load_metadata(job_id) or metadata
                    if latest.get("status") in TERMINAL_STATUSES:
                        return
                    latest["returncode"] = process.returncode
                    if not group_cleaned:
                        latest["status"] = JobStatus.FAILED.value
                        latest["error"] = (
                            "Process group remained alive after job exit"
                        )
                        self._publish_terminal_locked(job_id, latest, [])
                    elif latest.get("cancel_requested"):
                        latest["status"] = JobStatus.CANCELLED.value
                        latest["error"] = None
                        self._publish_terminal_locked(job_id, latest, [])
                    elif process.returncode == 0:
                        latest["status"] = JobStatus.COMPLETED.value
                        logger.info(f"Job {job_id} completed successfully")
                        self._publish_terminal_locked(job_id, latest)
                    else:
                        latest["status"] = JobStatus.FAILED.value
                        latest["error"] = (
                            f"Process exited with code {process.returncode}"
                        )
                        logger.error(
                            f"Job {job_id} failed with exit code "
                            f"{process.returncode}"
                        )
                        self._publish_terminal_locked(job_id, latest)

            except Exception as exc:
                logger.error(f"Job {job_id} failed: {exc}")
                with self._job_lock(job_id):
                    latest = self._load_metadata(job_id) or metadata
                    if latest.get("status") not in TERMINAL_STATUSES:
                        latest["status"] = JobStatus.FAILED.value
                        latest["error"] = str(exc)
                        try:
                            self._publish_terminal_locked(job_id, latest)
                        except Exception as publish_exc:
                            latest["error"] = (
                                f"{exc}; artifact publication failed: "
                                f"{publish_exc}"
                            )
                            self._save_metadata(job_id, latest)

            finally:
                with self._job_lock(job_id):
                    self._running_jobs.pop(job_id, None)

        thread = threading.Thread(target=run_job, daemon=True)
        thread.start()

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        """Get status of a submitted job."""
        try:
            self._job_dir(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        self._refresh_recovered(job_id)
        metadata = self._load_metadata(job_id)
        if not metadata:
            return {"status": "error", "error": f"Job {job_id} not found"}

        result = {
            "job_id": job_id,
            "job_name": metadata.get("job_name"),
            "status": metadata["status"],
            "submitted_at": metadata.get("submitted_at"),
            "started_at": metadata.get("started_at"),
            "completed_at": metadata.get("completed_at")
        }

        if metadata["status"] == JobStatus.FAILED.value:
            result["error"] = metadata.get("error")

        return result

    def get_job_result(self, job_id: str) -> Dict[str, Any]:
        """Get results of a completed job."""
        try:
            self._job_dir(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        self._refresh_recovered(job_id)
        metadata = self._load_metadata(job_id)
        if not metadata:
            return {"status": "error", "error": f"Job {job_id} not found"}

        if metadata["status"] != JobStatus.COMPLETED.value:
            return {
                "status": "error",
                "error": f"Job not completed. Current status: {metadata['status']}"
            }

        job_dir = self._job_dir(job_id)
        manifest_path = job_dir / "artifact-manifest.json"
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                manifest = None
            if manifest and manifest.get("artifacts"):
                if manifest.get("model_provenance_error"):
                    return {
                        "status": "error",
                        "error": manifest["model_provenance_error"],
                        "job_id": job_id,
                    }
                return {
                    "status": "success",
                    "result": manifest,
                    "job_id": job_id,
                }
            return {
                "status": "error",
                "error": "No artifacts produced",
                "job_id": job_id,
            }

        # Backward-compatible fallback for jobs created before manifests.
        result_data = {}

        # Check for JSON output
        for potential_file in ["output.json", "result.json", "results.json"]:
            output_file = job_dir / potential_file
            if output_file.exists():
                try:
                    with open(output_file) as f:
                        result_data = json.load(f)
                    break
                except json.JSONDecodeError:
                    continue

        # Check for other output files mentioned in args
        args = metadata.get("args", {})
        provenance_arg = args.get("provenance-output")
        if provenance_arg:
            provenance_path = Path(provenance_arg)
            if not provenance_path.is_file():
                return {
                    "status": "error",
                    "error": (
                        "Requested model provenance file is missing: "
                        f"{provenance_path}"
                    ),
                    "job_id": job_id,
                }
            try:
                provenance = json.loads(
                    provenance_path.read_text(encoding="utf-8")
                )
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                return {
                    "status": "error",
                    "error": f"Invalid model provenance JSON: {exc}",
                    "job_id": job_id,
                }
            provenance_error = self._validate_model_provenance(provenance)
            if provenance_error:
                return {
                    "status": "error",
                    "error": provenance_error,
                    "job_id": job_id,
                }
            result_data["model_provenance"] = provenance

        for arg_name in ["output", "output_file", "stats_output_file"]:
            if arg_name in args and args[arg_name]:
                output_path = Path(args[arg_name])
                if output_path.exists():
                    result_data[f"{arg_name}_path"] = str(output_path)

        if result_data:
            return {"status": "success", "result": result_data, "job_id": job_id}
        else:
            return {"status": "success", "result": {"message": "Job completed successfully"}, "job_id": job_id}

    def get_job_log(self, job_id: str, tail: int = 50) -> Dict[str, Any]:
        """Get log output from a job."""
        try:
            job_dir = self._job_dir(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        log_file = job_dir / "job.log"

        if not log_file.exists():
            return {"status": "error", "error": f"Log not found for job {job_id}"}

        try:
            with open(log_file, 'r') as f:
                lines = f.readlines()

            if tail == 0:
                returned_lines = lines
            else:
                returned_lines = lines[-tail:]

            return {
                "status": "success",
                "job_id": job_id,
                "log_lines": returned_lines,
                "total_lines": len(lines)
            }
        except Exception as e:
            return {"status": "error", "error": f"Error reading log: {e}"}

    def cancel_job(self, job_id: str) -> Dict[str, Any]:
        """Cancel a running job."""
        try:
            self._job_dir(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        lock = self._job_lock(job_id)
        with lock:
            metadata = self._load_metadata(job_id)
            if not metadata:
                return {"status": "error", "error": f"Job {job_id} not found"}
            current_status = metadata.get("status")
            if current_status == JobStatus.CANCELLED.value:
                return {
                    "status": "success",
                    "message": f"Job {job_id} cancelled",
                }
            if current_status in TERMINAL_STATUSES:
                return {
                    "status": "error",
                    "error": (
                        f"Job {job_id} cannot be cancelled "
                        f"(status: {current_status})"
                    ),
                }
            metadata["cancel_requested"] = True
            self._save_metadata(job_id, metadata)
            process = self._running_jobs.get(job_id)
            process_group = metadata.get("process_group") or metadata.get("pid")
            if current_status == JobStatus.PENDING.value and process is None:
                metadata["status"] = JobStatus.CANCELLED.value
                metadata["error"] = None
                self._publish_terminal_locked(job_id, metadata, [])
                self._running_jobs.pop(job_id, None)
                return {
                    "status": "success",
                    "message": f"Job {job_id} cancelled",
                }
            if process is None or not isinstance(process_group, int):
                return {
                    "status": "error",
                    "error": (
                        f"Error cancelling job: no registered process group "
                        f"for {job_id}"
                    ),
                }
            expected_start = metadata.get("pid_start_ticks")
            if isinstance(process, RecoveredProcess):
                if not process.identity_verified:
                    return {
                        "status": "error",
                        "error": (
                            "Refusing to signal a legacy recovered job "
                            "without verified process identity"
                        ),
                    }
                if not _pid_alive(process.pid):
                    return {
                        "status": "error",
                        "error": (
                            "Refusing to signal a recovered process group "
                            "after its verified leader exited"
                        ),
                    }
            leader_alive = _pid_alive(process.pid)
            actual_group = None
            if leader_alive:
                try:
                    actual_group = os.getpgid(process.pid)
                except ProcessLookupError:
                    leader_alive = False
            if leader_alive and (
                (
                    isinstance(expected_start, int)
                    and _process_start_ticks(process.pid) != expected_start
                )
                or actual_group != process_group
            ):
                return {
                    "status": "error",
                    "error": (
                        "Refusing to signal a process with mismatched identity"
                    ),
                }

        terminated = self._terminate_process_group(process, process_group)
        with lock:
            metadata = self._load_metadata(job_id) or metadata
            if metadata.get("status") == JobStatus.CANCELLED.value:
                self._running_jobs.pop(job_id, None)
                return {
                    "status": "success",
                    "message": f"Job {job_id} cancelled",
                }
            if metadata.get("status") in TERMINAL_STATUSES:
                return {
                    "status": "error",
                    "error": (
                        f"Job {job_id} cannot be cancelled "
                        f"(status: {metadata['status']})"
                    ),
                }
            if not terminated:
                metadata["status"] = JobStatus.FAILED.value
                metadata["error"] = (
                    "Cancellation failed to terminate the entire process group"
                )
                self._publish_terminal_locked(job_id, metadata, [])
                self._running_jobs.pop(job_id, None)
                return {
                    "status": "error",
                    "error": metadata["error"],
                }
            metadata["status"] = JobStatus.CANCELLED.value
            metadata["error"] = None
            self._publish_terminal_locked(job_id, metadata, [])
            self._running_jobs.pop(job_id, None)
            return {
                "status": "success",
                "message": f"Job {job_id} cancelled",
            }

    def list_jobs(self, status: Optional[str] = None) -> Dict[str, Any]:
        """List all jobs, optionally filtered by status."""
        jobs = []
        try:
            for job_dir in self.jobs_dir.iterdir():
                if job_dir.is_dir():
                    metadata = self._load_metadata(job_dir.name)
                    if metadata:
                        if status is None or metadata["status"] == status:
                            jobs.append({
                                "job_id": metadata["job_id"],
                                "job_name": metadata.get("job_name"),
                                "status": metadata["status"],
                                "submitted_at": metadata.get("submitted_at"),
                                "completed_at": metadata.get("completed_at")
                            })

            # Sort by submission time (most recent first)
            jobs.sort(key=lambda x: x.get("submitted_at", ""), reverse=True)

            return {"status": "success", "jobs": jobs, "total": len(jobs)}
        except Exception as e:
            return {"status": "error", "error": f"Error listing jobs: {e}"}

    def _save_metadata(self, job_id: str, metadata: Dict):
        """Save job metadata to disk."""
        meta_file = self._job_dir(job_id) / "metadata.json"
        with self._job_lock(job_id):
            self._atomic_write_json(meta_file, metadata)

    def _load_metadata(self, job_id: str) -> Optional[Dict]:
        """Load job metadata from disk."""
        try:
            meta_file = self._job_dir(job_id) / "metadata.json"
        except ValueError:
            return None
        if meta_file.exists():
            try:
                with open(meta_file) as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"Error loading metadata for job {job_id}: {e}")
        return None


# Global job manager instance
job_manager = JobManager()
