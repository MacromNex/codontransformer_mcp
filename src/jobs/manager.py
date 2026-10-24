#!/usr/bin/env python3
"""Job management for long-running tasks."""

import uuid
import json
import subprocess
import threading
import re
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any
from enum import Enum
import os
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


class JobManager:
    """Manages asynchronous job execution."""

    def __init__(self, jobs_dir: Path = None):
        self.jobs_dir = (jobs_dir or Path(__file__).parent.parent.parent / "jobs").resolve()
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._running_jobs: Dict[str, subprocess.Popen] = {}

    def _job_dir(self, job_id: str) -> Path:
        if not isinstance(job_id, str) or not re.fullmatch(r"[0-9a-f]{8}", job_id):
            raise ValueError("Invalid job ID")
        job_dir = (self.jobs_dir / job_id).resolve()
        if job_dir.parent != self.jobs_dir:
            raise ValueError("Invalid job ID")
        return job_dir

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

        # Save job metadata
        metadata = {
            "job_id": job_id,
            "job_name": job_name or f"job_{job_id}",
            "script": script_path,
            "args": args,
            "status": JobStatus.PENDING.value,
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
            metadata = self._load_metadata(job_id)
            metadata["status"] = JobStatus.RUNNING.value
            metadata["started_at"] = datetime.now().isoformat()
            self._save_metadata(job_id, metadata)

            try:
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

                # Run script
                log_file = job_dir / "job.log"
                with open(log_file, 'w') as log:
                    process = subprocess.Popen(
                        cmd,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        cwd=str(MCP_ROOT),
                        env=dict(os.environ, PYTHONPATH=str(SCRIPTS_DIR))
                    )
                    self._running_jobs[job_id] = process
                    process.wait()

                # Update status
                if process.returncode == 0:
                    metadata["status"] = JobStatus.COMPLETED.value
                    logger.info(f"Job {job_id} completed successfully")
                else:
                    metadata["status"] = JobStatus.FAILED.value
                    metadata["error"] = f"Process exited with code {process.returncode}"
                    logger.error(f"Job {job_id} failed with exit code {process.returncode}")

            except Exception as e:
                metadata["status"] = JobStatus.FAILED.value
                metadata["error"] = str(e)
                logger.error(f"Job {job_id} failed: {e}")

            finally:
                metadata["completed_at"] = datetime.now().isoformat()
                self._save_metadata(job_id, metadata)
                self._running_jobs.pop(job_id, None)

        thread = threading.Thread(target=run_job, daemon=True)
        thread.start()

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        """Get status of a submitted job."""
        try:
            self._job_dir(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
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
        metadata = self._load_metadata(job_id)
        if not metadata:
            return {"status": "error", "error": f"Job {job_id} not found"}

        if metadata["status"] != JobStatus.COMPLETED.value:
            return {
                "status": "error",
                "error": f"Job not completed. Current status: {metadata['status']}"
            }

        # Load output - check for various output files
        job_dir = self._job_dir(job_id)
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
        if job_id in self._running_jobs:
            try:
                process = self._running_jobs[job_id]
                process.terminate()
                # Wait a bit for graceful termination
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()

                metadata = self._load_metadata(job_id)
                if metadata:
                    metadata["status"] = JobStatus.CANCELLED.value
                    metadata["completed_at"] = datetime.now().isoformat()
                    self._save_metadata(job_id, metadata)

                return {"status": "success", "message": f"Job {job_id} cancelled"}
            except Exception as e:
                return {"status": "error", "error": f"Error cancelling job: {e}"}

        # Check if job exists but isn't running
        metadata = self._load_metadata(job_id)
        if metadata:
            current_status = metadata.get("status")
            if current_status in [JobStatus.PENDING.value]:
                metadata["status"] = JobStatus.CANCELLED.value
                metadata["completed_at"] = datetime.now().isoformat()
                self._save_metadata(job_id, metadata)
                return {"status": "success", "message": f"Job {job_id} cancelled"}
            else:
                return {"status": "error", "error": f"Job {job_id} cannot be cancelled (status: {current_status})"}

        return {"status": "error", "error": f"Job {job_id} not found"}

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
        meta_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(meta_file, 'w') as f:
                json.dump(metadata, f, indent=2)
        except Exception as e:
            logger.error(f"Error saving metadata for job {job_id}: {e}")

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
