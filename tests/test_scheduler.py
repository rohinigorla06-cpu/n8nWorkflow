import random
from datetime import datetime, timedelta

from modules import scheduler
from modules.timeutil import fmt_dt

NOW = datetime(2026, 12, 30, 9, 0, 0)


def make_task(tid, days, hours, **kw):
    t = {
        "task_id": tid,
        "title": f"Task {tid}",
        "subject": "DBMS",
        "task_type": "Assignment",
        "deadline": fmt_dt(NOW + timedelta(days=days, hours=8)),
        "estimated_hours": hours,
        "progress_percent": 0,
        "difficulty": "Medium",
        "importance": "Medium",
        "status": "Pending",
    }
    t.update(kw)
    return t


def make_student(hours=3.0, days=(0, 1, 2, 3, 4, 5, 6)):
    return {"student_id": "S001", "study_hours_per_day": hours, "study_days": list(days)}


def test_plan_respects_capacity_and_deadlines():
    s = make_student(hours=3.0)
    tasks = [make_task(1, 1, 4), make_task(2, 2, 5), make_task(3, 4, 6)]
    plan = scheduler.build_study_plan(s, tasks, NOW)
    assert plan["sessions"]
    per_day = {}
    for sess in plan["sessions"]:
        d = sess["session_date"]
        per_day[d] = per_day.get(d, 0) + sess["planned_hours"]
        task = next(t for t in tasks if t["task_id"] == sess["task_id"])
        assert sess["session_date"] <= task["deadline"][:10]
    for d, total in per_day.items():
        assert total <= 3.0 + 1e-6


def test_no_session_after_deadline():
    s = make_student(hours=1.0)
    tasks = [make_task(1, 1, 5)]
    plan = scheduler.build_study_plan(s, tasks, NOW)
    for sess in plan["sessions"]:
        assert sess["session_date"] <= tasks[0]["deadline"][:10]
    # 5 h needed, 1 h per day over today and the deadline day -> 2 h scheduled, 3 h left.
    assert plan["total_unscheduled"] == 3.0
    assert plan["unscheduled"][0]["task_id"] == 1


def test_high_priority_scheduled_first():
    s = make_student(hours=1.5)
    low = make_task(1, 10, 2, importance="Low", difficulty="Low")
    high = make_task(2, 1, 2, importance="High", difficulty="High")
    plan = scheduler.build_study_plan(s, [low, high], NOW)
    assert plan["sessions"][0]["task_id"] == 2


def test_done_sessions_subtract_from_remaining():
    s = make_student(hours=3.0)
    tasks = [make_task(1, 2, 4)]
    first = scheduler.build_study_plan(s, tasks, NOW)
    assert first["total_required"] == 4.0
    done = [{"task_id": 1, "planned_hours": 1.5}]
    second = scheduler.build_study_plan(s, tasks, NOW, done_sessions=done)
    assert second["total_required"] == 2.5
    assert second["total_scheduled"] + second["total_unscheduled"] == 2.5


def test_all_hours_accounted():
    s = make_student(hours=3.0)
    tasks = [make_task(1, 1, 2), make_task(2, 3, 5), make_task(3, 5, 4)]
    plan = scheduler.build_study_plan(s, tasks, NOW)
    assert plan["total_scheduled"] + plan["total_unscheduled"] == plan["total_required"]


def test_completed_tasks_ignored():
    s = make_student(hours=3.0)
    tasks = [make_task(1, 1, 2), make_task(2, 1, 2, progress_percent=100, status="Completed")]
    plan = scheduler.build_study_plan(s, tasks, NOW)
    assert plan["total_required"] == 2.0
    assert all(x["task_id"] == 1 for x in plan["sessions"])


def test_random_task_sets_invariants():
    rng = random.Random(42)
    for _ in range(50):
        hours = rng.choice([1.0, 2.0, 3.5])
        s = make_student(hours=hours)
        tasks = [
            make_task(i, rng.randint(0, 8), rng.choice([1, 2, 3, 4, 6]), progress_percent=rng.choice([0, 25, 50]))
            for i in range(1, rng.randint(2, 8))
        ]
        plan = scheduler.build_study_plan(s, tasks, NOW)
        per_day = {}
        for sess in plan["sessions"]:
            per_day[sess["session_date"]] = per_day.get(sess["session_date"], 0) + sess["planned_hours"]
            task = next(t for t in tasks if t["task_id"] == sess["task_id"])
            assert sess["session_date"] <= task["deadline"][:10]
        assert all(total <= hours + 1e-6 for total in per_day.values())
        required = round(
            sum(t["estimated_hours"] * (1 - t["progress_percent"] / 100) for t in tasks), 2
        )
        assert abs(plan["total_scheduled"] + plan["total_unscheduled"] - required) < 0.05
