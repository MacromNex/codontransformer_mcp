"""Regression coverage for job ID validation and containment."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from jobs.manager import JobManager


VALID_JOB_ID = "abcdef12"


def write_job(job_dir: Path, job_id: str = VALID_JOB_ID) -> None:
    job_dir.mkdir(parents=True)
    (job_dir / "metadata.json").write_text(
        json.dumps(
            {
                "job_id": job_id,
                "job_name": "test",
                "status": "completed",
                "submitted_at": "2026-01-01T00:00:00",
                "started_at": "2026-01-01T00:00:01",
                "completed_at": "2026-01-01T00:00:02",
                "error": None,
            }
        ),
        encoding="utf-8",
    )
    (job_dir / "job.log").write_text("expected log\n", encoding="utf-8")


@pytest.mark.parametrize(
    "job_id",
    [
        "",
        "../outside",
        "../../outside",
        "/absolute",
        "a/b",
        "..%2Foutside",
        "ABCDEF12",
        "abc",
        "abcdef123",
    ],
)
def test_invalid_job_ids_return_structured_errors(tmp_path, job_id):
    manager = JobManager(jobs_dir=tmp_path / "jobs")

    assert manager.get_job_status(job_id)["error"].lower().startswith("invalid job id")
    assert manager.get_job_result(job_id)["error"].lower().startswith("invalid job id")
    assert manager.get_job_log(job_id)["error"].lower().startswith("invalid job id")
    assert manager.cancel_job(job_id)["error"].lower().startswith("invalid job id")


def test_valid_job_id_remains_supported(tmp_path):
    jobs_dir = tmp_path / "jobs"
    write_job(jobs_dir / VALID_JOB_ID)
    manager = JobManager(jobs_dir=jobs_dir)

    assert manager.get_job_status(VALID_JOB_ID)["status"] == "completed"
    log_result = manager.get_job_log(VALID_JOB_ID, tail=0)
    assert log_result["status"] == "success"
    assert log_result["log_lines"] == ["expected log\n"]


def test_symlinked_job_directory_cannot_escape_jobs_root(tmp_path):
    jobs_dir = tmp_path / "jobs"
    jobs_dir.mkdir()
    outside = tmp_path / "outside"
    write_job(outside, job_id=VALID_JOB_ID)
    (jobs_dir / VALID_JOB_ID).symlink_to(outside, target_is_directory=True)
    manager = JobManager(jobs_dir=jobs_dir)

    result = manager.get_job_log(VALID_JOB_ID, tail=0)
    assert result["status"] == "error"
    assert result["error"].lower().startswith("invalid job id")
