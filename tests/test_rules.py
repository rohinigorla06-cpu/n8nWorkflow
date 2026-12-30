from datetime import datetime, timedelta

import pytest

from modules import rules
from modules.timeutil import fmt_dt

NOW = datetime(2026, 12, 30, 9, 0, 0)  # Wednesday


def task(tid=1, days=1, hours=4, progress=0, status="Pending", imp="High", diff="High", hour=9):
    deadline = (NOW + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return {
        "task_id": tid,
        "title": f"Task {tid}",
        "subject": "DBMS",
        "task_type": "Assignment",
        "deadline": fmt_dt(deadline),
        "estimated_hours": hours,
        "progress_percent": progress,
        "difficulty": diff,
        "importance": imp,
        "status": status,
    }


def student(days=None, hours=3.0):
    return {"student_id": "S001", "study_hours_per_day": hours, "study_days": days or [0, 1, 2, 3, 4, 5, 6]}


# ------------------------------------------------------------ remaining hours
def test_remaining_hours_partial_and_completed():
    assert rules.remaining_hours(task(hours=4, progress=25)) == 3.0
    assert rules.remaining_hours(task(hours=4, progress=100, status="Completed")) == 0.0
    assert rules.remaining_hours(task(hours=4, progress=0, status="Completed")) == 0.0


# ------------------------------------------------------------ urgency
@pytest.mark.parametrize(
    "days,expected",
    [
        (-0.5, 100), (0.0, 100), (0.9, 100), (1.0, 100), (1.5, 100),
        (2.0, 90), (3.0, 80), (4.0, 65), (5.0, 65), (6.0, 50),
        (7.0, 50), (8.0, 30), (14.0, 30), (15.0, 10),
    ],
)
def test_urgency_thresholds(days, expected):
    assert rules.urgency_score(days) == expected


# ------------------------------------------------------------ priority
def test_priority_score_and_band_critical():
    p = rules.priority(task(days=1, hours=4, imp="High", diff="High"), NOW)
    # 0.45*100 + 0.25*100 + 0.15*100 + 0.15*40 = 91
    assert p["score"] == 91.0
    assert p["band"] == "Critical"
    assert "due in 1 day" in p["reason"]
    assert p["reason"].startswith("Critical:")


def test_priority_low_band_and_overdue_reason():
    p = rules.priority(task(days=30, hours=1, imp="Low", diff="Low"), NOW)
    assert p["score"] == pytest.approx(0.45 * 10 + 0.25 * 30 + 0.15 * 30 + 0.15 * 10)
    assert p["band"] == "Low"
    overdue = rules.priority(task(days=-2, hours=2, imp="Medium", diff="Low"), NOW)
    assert overdue["factors"]["urgency"] == 100
    assert "overdue" in overdue["reason"]


# ------------------------------------------------------------ load levels
@pytest.mark.parametrize(
    "util,expected",
    [(0.0, "Normal"), (0.69, "Normal"), (0.70, "Heavy"), (1.00, "Heavy"), (1.01, "Overloaded")],
)
def test_load_level_thresholds(util, expected):
    assert rules.load_level(util, capacity=10, pending=util * 10) == expected


def test_load_level_zero_capacity():
    assert rules.load_level(0.0, capacity=0, pending=2) == "Overloaded"
    assert rules.load_level(0.0, capacity=0, pending=0) == "Normal"


# ------------------------------------------------------------ capacity
def test_capacity_respects_study_days():
    s = student(days=[0, 2, 4], hours=2.0)  # Mon, Wed, Fri
    start = datetime(2026, 12, 28).date()    # Monday
    end = datetime(2027, 1, 3).date()        # Sunday
    assert rules.capacity_between(start, end, s) == 6.0


# ------------------------------------------------------------ demand spreading
def test_spread_demand_evenly_and_overdue_on_today():
    s = student(hours=3.0)
    tasks = [task(tid=1, days=2, hours=4), task(tid=2, days=-1, hours=2)]
    demand = rules.spread_demand(tasks, NOW, s, NOW.date() + timedelta(days=3))
    today = NOW.date()
    # 4 h over 3 usable days (today through the deadline date) -> 1.333 h each,
    # plus 2 h overdue on today.
    assert demand[today] == pytest.approx(2 + 4 / 3, abs=1e-3)
    assert demand[today + timedelta(days=1)] == pytest.approx(4 / 3, abs=1e-3)
    assert demand[today + timedelta(days=2)] == pytest.approx(4 / 3, abs=1e-3)


# ------------------------------------------------------------ conflicts
def test_tight_window_conflict_detected():
    s = student(hours=2.0)
    tasks = [task(tid=1, days=0, hours=3, hour=23), task(tid=2, days=1, hours=3, hour=9)]
    groups = rules.detect_conflicts(tasks, NOW, s)
    types = {g["type"] for g in groups}
    assert "tight_window" in types
    tight = next(g for g in groups if g["type"] == "tight_window")
    assert set(tight["task_ids"]) == {1, 2}
    assert tight["shortfall"] > 0


def test_no_conflict_when_work_fits():
    s = student(hours=10.0)
    tasks = [task(tid=1, days=0, hours=2, hour=23), task(tid=2, days=1, hours=2, hour=9)]
    assert rules.detect_conflicts(tasks, NOW, s) == []


def test_cluster_of_three_within_seven_days():
    s = student(hours=20.0)
    tasks = [task(tid=1, days=1, hours=1), task(tid=2, days=3, hours=1), task(tid=3, days=6, hours=1)]
    groups = rules.detect_conflicts(tasks, NOW, s)
    clusters = [g for g in groups if g["type"] == "cluster"]
    assert len(clusters) == 1
    assert set(clusters[0]["task_ids"]) == {1, 2, 3}


def test_two_tasks_do_not_make_cluster():
    s = student(hours=20.0)
    tasks = [task(tid=1, days=1, hours=1), task(tid=2, days=2, hours=1)]
    assert rules.detect_conflicts(tasks, NOW, s) == []


def test_completed_task_ignored_in_conflicts():
    s = student(hours=2.0)
    tasks = [
        task(tid=1, days=0, hours=3, hour=23),
        task(tid=2, days=1, hours=3, hour=9, progress=100, status="Completed"),
    ]
    assert rules.detect_conflicts(tasks, NOW, s) == []


# ------------------------------------------------------------ full analysis
def test_analysis_excludes_completed_and_ranks():
    s = student(hours=3.0)
    tasks = [
        task(tid=1, days=1, hours=8, imp="High", diff="High"),
        task(tid=2, days=3, hours=6, imp="Low", diff="Low"),
        task(tid=3, days=1, hours=1, progress=100, status="Completed"),
    ]
    result = rules.build_analysis(s, tasks, NOW)
    assert result["totals"]["pending_tasks"] == 2
    assert result["totals"]["pending_hours"] == 14.0
    assert result["priorities"][0]["task_id"] == 1
    assert result["priorities"][0]["rank"] == 1
    assert result["days"][0]["date"] == "2026-12-30"
    assert [d["date"] for d in result["days"]][-1] == "2027-01-02"
    assert any(d["overloaded"] for d in result["days"])
    assert result["totals"]["load_level"] == "Overloaded"
