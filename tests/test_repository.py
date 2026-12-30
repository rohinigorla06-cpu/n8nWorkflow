import pytest

from modules import repository, rules, scheduler
from modules.timeutil import fmt_dt, now_local


def test_error_log_roundtrip():
    error_id = repository.save_error("SmartLoad - Daily Analysis", "HTTP 500 on Run Analysis")
    assert error_id > 0
    logs = repository.list_errors()
    assert logs[0]["workflow"] == "SmartLoad - Daily Analysis"
    assert "HTTP 500" in logs[0]["message"]


def test_plan_save_is_atomic_on_session_failure(student, monkeypatch):
    now = now_local("Asia/Kolkata")
    analysis = rules.build_analysis(student, [], now)
    bad_plan = {
        "sessions": [
            {
                "task_id": 999999,  # does not exist -> foreign key error
                "session_date": now.date().isoformat(),
                "start_time": "08:00",
                "end_time": "09:00",
                "planned_hours": 1.0,
            }
        ]
    }
    with pytest.raises(Exception):
        repository.save_analysis_and_plan("S001", analysis, bad_plan)
    assert repository.get_latest_analysis("S001") is None
    assert repository.get_latest_plan("S001") is None


def test_plan_save_keeps_analysis_link(student):
    task = repository.create_task(
        "S001",
        {
            "title": "DBMS Assignment",
            "subject": "DBMS",
            "task_type": "Assignment",
            "deadline": fmt_dt(now_local("Asia/Kolkata")),
            "estimated_hours": 2,
            "difficulty": "Medium",
            "importance": "Medium",
        },
    )
    now = now_local("Asia/Kolkata")
    analysis = rules.build_analysis(student, [task], now)
    plan = scheduler.build_study_plan(student, [task], now)
    saved = repository.save_analysis_and_plan("S001", analysis, plan)
    assert saved["analysis_id"] is not None
    latest = repository.get_latest_analysis("S001")
    assert latest["analysis_id"] == saved["analysis_id"]
    assert latest["payload"]["totals"]["pending_hours"] == 2.0
