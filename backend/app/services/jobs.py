"""Tiny in-memory background job runner with status polling.

Single-process by design (run gunicorn with -w 1). For multi-instance scale,
swap this for Celery/RQ + Redis; the API (submit / get) stays the same.
"""
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobManager:
    def __init__(self, max_workers: int = 2, keep: int = 100):
        self._pool = ThreadPoolExecutor(max_workers=max_workers)
        self._jobs: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._keep = keep

    def submit(self, name: str, fn) -> str:
        job_id = uuid.uuid4().hex[:12]
        with self._lock:
            self._jobs[job_id] = {"job_id": job_id, "name": name, "status": "queued",
                                  "created_at": _now(), "finished_at": None,
                                  "result": None, "error": None}
            if len(self._jobs) > self._keep:           # drop oldest
                self._jobs.pop(next(iter(self._jobs)))
        self._pool.submit(self._run, job_id, fn)
        return job_id

    def _run(self, job_id: str, fn) -> None:
        self._update(job_id, status="running")
        try:
            self._update(job_id, status="done", result=fn(), finished_at=_now())
        except Exception as exc:                        # noqa: BLE001
            self._update(job_id, status="failed", error=f"{exc}",
                         finished_at=_now(), trace=traceback.format_exc(limit=3))

    def _update(self, job_id: str, **fields) -> None:
        with self._lock:
            self._jobs[job_id].update(fields)

    def get(self, job_id: str) -> dict | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(j) for j in reversed(list(self._jobs.values()))]


manager = JobManager()
