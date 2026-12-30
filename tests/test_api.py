from fastapi.testclient import TestClient

from modules import notifications, repository
from modules.api import app

HEADERS = {"X-API-Key": "test-key"}


def make_client() -> TestClient:
    return TestClient(app)


def sample_task(**overrides):
    data = {
        "title": "DBMS Assignment",
        "subject": "DBMS",
        "task_type": "Assignment",
        "deadline": "2027-01-02T09:00:00",
        "estimated_hours": 4,
        "difficulty": "High",
        "importance": "High",
    }
    data.update(overrides)
    return data


def test_health_and_auth(student):
    client = make_client()
    assert client.get("/health").status_code == 200
    assert client.get("/students/S001").status_code == 401
    bad = client.get("/students/S001", headers={"X-API-Key": "wrong"})
    assert bad.status_code == 401
    assert bad.json()["detail"]["error_code"] == "unauthorized"
    ok = client.get("/students/S001", headers=HEADERS)
    assert ok.status_code == 200
    assert ok.json()["student_id"] == "S001"


def test_get_unknown_student_404(student):
    client = make_client()
    resp = client.get("/students/NOPE", headers=HEADERS)
    assert resp.status_code == 404
    assert resp.json()["error_code"] == "not_found"


def test_student_patch(student):
    client = make_client()
    resp = client.patch("/students/S001", json={"study_hours_per_day": 5.0}, headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json()["study_hours_per_day"] == 5.0
    bad = client.patch("/students/S001", json={"study_hours_per_day": 99}, headers=HEADERS)
    assert bad.status_code == 422


def test_task_crud_and_validation(student):
    client = make_client()
    created = client.post("/tasks", json=sample_task(), headers=HEADERS)
    assert created.status_code == 201
    task = created.json()
    assert task["status"] == "Pending"
    tid = task["task_id"]

    listed = client.get("/students/S001/tasks", headers=HEADERS)
    assert len(listed.json()) == 1

    patched = client.patch(f"/tasks/{tid}", json={"progress_percent": 100}, headers=HEADERS)
    assert patched.status_code == 200
    assert patched.json()["status"] == "Completed"

    bad_hours = client.post("/tasks", json=sample_task(estimated_hours=0), headers=HEADERS)
    assert bad_hours.status_code == 422
    bad_date = client.post("/tasks", json=sample_task(deadline="not-a-date"), headers=HEADERS)
    assert bad_date.status_code == 422
    bad_type = client.post("/tasks", json=sample_task(task_type="Homework"), headers=HEADERS)
    assert bad_type.status_code == 422

    deleted = client.delete(f"/tasks/{tid}", headers=HEADERS)
    assert deleted.status_code == 204
    assert client.patch(f"/tasks/{tid}", json={"title": "X"}, headers=HEADERS).status_code == 404


def test_analyse_and_workload(student):
    client = make_client()
    client.post("/tasks", json=sample_task(deadline="2026-12-31T09:00:00", estimated_hours=4), headers=HEADERS)
    client.post("/tasks", json=sample_task(title="CN Lab", subject="CN", deadline="2026-12-31T17:00:00"), headers=HEADERS)

    resp = client.post("/students/S001/analyse", json={"horizon_days": 14}, headers=HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["totals"]["pending_hours"] == 8.0
    assert body["totals"]["load_level"] in ("Heavy", "Overloaded")
    assert body["priorities"][0]["rank"] == 1
    assert "analysis_id" in body
    assert "days" in body and "conflicts" in body

    latest = client.get("/students/S001/workload", headers=HEADERS)
    assert latest.status_code == 200
    assert latest.json()["payload"]["totals"]["pending_hours"] == 8.0


def test_plan_versioning_and_sessions(student):
    client = make_client()
    client.post("/tasks", json=sample_task(deadline="2026-12-31T09:00:00", estimated_hours=5), headers=HEADERS)

    first = client.post("/students/S001/study-plan", json={"use_ai": False, "rebuild": True}, headers=HEADERS)
    assert first.status_code == 200
    plan1 = first.json()
    assert plan1["version"] == 1
    assert plan1["sessions"]
    assert plan1["unscheduled"]  # 5 h needed, capacity before deadline is below or near that

    sess = plan1["sessions"][0]
    done = client.patch(f"/sessions/{sess['session_id']}", json={"session_status": "Done"}, headers=HEADERS)
    assert done.status_code == 200
    assert done.json()["session_status"] == "Done"

    second = client.post("/students/S001/study-plan", json={"use_ai": False, "rebuild": True}, headers=HEADERS)
    plan2 = second.json()
    assert plan2["version"] == 2
    old = repository.get_plan(plan1["plan_id"])
    assert old["status"] == "Revised"


def test_plan_get_without_plan_is_404(student):
    client = make_client()
    resp = client.get("/students/S001/study-plan", headers=HEADERS)
    assert resp.status_code == 404


def test_notify_dry_run_sent_and_dedupe(student, monkeypatch):
    client = make_client()
    client.post("/tasks", json=sample_task(deadline="2026-12-31T09:00:00", estimated_hours=2), headers=HEADERS)

    dry = client.post("/students/S001/notify", json={"kind": "Digest", "dry_run": True}, headers=HEADERS)
    assert dry.status_code == 200
    assert dry.json()["status"] == "dry_run"
    assert "daily digest" in dry.json()["text"]
    assert repository.list_notifications("S001") == []

    sent_texts = []
    monkeypatch.setattr(notifications, "send_text", lambda text, chan=None: sent_texts.append(text) or "telegram")
    first = client.post("/students/S001/notify", json={"kind": "Digest"}, headers=HEADERS)
    assert first.json()["status"] == "sent"
    assert len(sent_texts) == 1

    second = client.post("/students/S001/notify", json={"kind": "Digest"}, headers=HEADERS)
    assert second.json()["status"] == "already_sent"
    assert len(sent_texts) == 1


def test_notify_failed_send_can_retry(student, monkeypatch):
    client = make_client()
    client.post("/tasks", json=sample_task(deadline="2026-12-31T09:00:00", estimated_hours=2), headers=HEADERS)

    def boom(text, chan=None):
        raise notifications.NotificationError("no token")

    monkeypatch.setattr(notifications, "send_text", boom)
    first = client.post("/students/S001/notify", json={"kind": "Digest"}, headers=HEADERS)
    assert first.json()["status"] == "failed"

    monkeypatch.setattr(notifications, "send_text", lambda text, chan=None: "telegram")
    retry = client.post("/students/S001/notify", json={"kind": "Digest"}, headers=HEADERS)
    assert retry.json()["status"] == "sent"


def test_notify_skips_when_no_event(student):
    client = make_client()
    resp = client.post("/students/S001/notify", json={"kind": "Conflict"}, headers=HEADERS)
    assert resp.status_code == 200
    assert resp.json()["status"] == "skipped"


def test_error_report_and_list(student):
    client = make_client()
    assert client.post("/errors", json={"workflow": "WF1", "message": "boom"}).status_code == 401
    created = client.post("/errors", json={"workflow": "WF1", "message": "boom"}, headers=HEADERS)
    assert created.status_code == 201
    assert created.json()["status"] == "logged"
    listed = client.get("/errors", headers=HEADERS)
    assert listed.status_code == 200
    assert listed.json()[0]["workflow"] == "WF1"
    assert listed.json()[0]["message"] == "boom"
    bad = client.post("/errors", json={"workflow": "", "message": "x"}, headers=HEADERS)
    assert bad.status_code == 422
