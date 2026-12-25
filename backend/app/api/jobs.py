"""Background jobs: long operations return a job_id immediately; poll GET /jobs/{id}."""
import time
from collections import Counter

from fastapi import APIRouter, HTTPException
from fastapi.encoders import jsonable_encoder

from app.agents.llm_client import pace
from app.core.config import settings
from app.db.database import SessionLocal
from app.models.exception import ExceptionRecord
from app.services.bulk_reconciliation import reconcile_all_payments
from app.services.jobs import manager

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _reconcile_all():
    db = SessionLocal()
    try:
        return jsonable_encoder(reconcile_all_payments(db))
    finally:
        db.close()


def _agent_open():
    from app.api.agent import run_agent          # local import avoids cycles
    db = SessionLocal()
    try:
        ids = [i for (i,) in db.query(ExceptionRecord.exception_id)
               .filter(ExceptionRecord.status == "OPEN").all()]
        actions, failed = Counter(), 0
        interval = settings.min_interval()
        for exception_id in ids:
            started = time.monotonic()
            try:
                result = run_agent(db, exception_id)
                if result:
                    actions[result["action"]] += 1
                    if result["recommendation"]["source"] == "llm":    # only real API calls need spacing
                        time.sleep(pace(started, interval))
            except Exception:                      # noqa: BLE001  keep going on single failures
                db.rollback()
                failed += 1
        return {"processed": sum(actions.values()), "failed": failed, "by_action": dict(actions)}
    finally:
        db.close()


@router.post("/reconcile-all", status_code=202)
def start_reconcile_all():
    return {"job_id": manager.submit("reconcile-all", _reconcile_all)}


@router.post("/agent-analyze-open", status_code=202)
def start_agent_open():
    return {"job_id": manager.submit("agent-analyze-open", _agent_open)}


@router.get("")
def list_jobs():
    return manager.list()


@router.get("/{job_id}")
def get_job(job_id: str):
    job = manager.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job
