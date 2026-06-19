import json
import os
import threading
from datetime import datetime, timezone
from typing import Any

from config import STORAGE_DIR


JOBS_FILE = os.path.join(STORAGE_DIR, "jobs.json")

_LOCK = threading.Lock()
_VALID_STATUSES = {"processing", "done", "error"}


def _read_jobs() -> dict[str, dict[str, Any]]:
    if not os.path.exists(JOBS_FILE):
        return {}
    with open(JOBS_FILE, encoding="utf-8") as jobs_file:
        return json.load(jobs_file)


def _write_jobs(jobs: dict[str, dict[str, Any]]) -> None:
    os.makedirs(os.path.dirname(JOBS_FILE), exist_ok=True)
    with open(JOBS_FILE, "w", encoding="utf-8") as jobs_file:
        json.dump(jobs, jobs_file, indent=2)


def create_job(job_id: str, filename: str) -> dict:
    job = {
        "job_id": job_id,
        "filename": filename,
        "status": "processing",
        "progress": 0,
        "stats": {},
        "created_at": datetime.now(timezone.utc).isoformat(),
        "clean_path": None,
        "error_path": None,
        "chunk_zip_path": None,
    }
    with _LOCK:
        jobs = _read_jobs()
        jobs[job_id] = job
        _write_jobs(jobs)
    return job


def update_job(job_id: str, **fields: Any) -> None:
    status = fields.get("status")
    if status is not None and status not in _VALID_STATUSES:
        raise ValueError(f"Invalid job status: {status}")

    with _LOCK:
        jobs = _read_jobs()
        if job_id not in jobs:
            return
        jobs[job_id].update(fields)
        jobs[job_id]["job_id"] = job_id
        _write_jobs(jobs)


def get_job(job_id: str) -> dict | None:
    with _LOCK:
        job = _read_jobs().get(job_id)
    return job


def list_jobs(limit: int = 20) -> list[dict]:
    if limit <= 0:
        return []
    with _LOCK:
        jobs = list(_read_jobs().values())
    jobs.sort(key=lambda job: job["created_at"], reverse=True)
    return jobs[:limit]
