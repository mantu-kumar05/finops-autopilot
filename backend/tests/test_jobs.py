import time
from app.services.jobs import JobManager


def wait(m, jid, secs=3):
    end = time.time() + secs
    while time.time() < end:
        job = m.get(jid)
        if job["status"] in ("done", "failed"):
            return job
        time.sleep(0.01)
    raise AssertionError("job did not finish")


def test_job_success():
    m = JobManager()
    job = wait(m, m.submit("t", lambda: {"x": 1}))
    assert job["status"] == "done" and job["result"] == {"x": 1}


def test_job_failure_is_captured():
    m = JobManager()
    def boom():
        raise RuntimeError("bad")
    job = wait(m, m.submit("t", boom))
    assert job["status"] == "failed" and "bad" in job["error"]


def test_unknown_job_and_history_limit():
    m = JobManager(keep=3)
    assert m.get("nope") is None
    for _ in range(6):
        wait(m, m.submit("t", lambda: 1))
    assert len(m.list()) <= 4
