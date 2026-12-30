"""Deterministic study planner and rebuild logic (TRD Section 5.6)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Any

from .rules import day_capacity, priority, remaining_hours
from .timeutil import parse_dt

BLOCK_HOURS = 1.5
BREAK_MINUTES = 10
DAY_START = 8
DAY_END = 22
MAX_DAY_HOURS = 14.0
EPSILON = 1e-6


def _minutes(hours: float) -> int:
    return int(round(hours * 60))


def _fmt_clock(minutes_from_midnight: int) -> str:
    return f"{minutes_from_midnight // 60:02d}:{minutes_from_midnight % 60:02d}"


def build_study_plan(
    student: dict[str, Any],
    tasks: list[dict[str, Any]],
    now: datetime,
    done_sessions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Schedule pending work by priority into daily blocks that fit capacity.

    done_sessions: sessions marked Done in the previous plan. Their hours are
    subtracted from task remaining before scheduling.
    """
    work: dict[int, dict[str, Any]] = {}
    for task in tasks:
        if task.get("status") == "Completed":
            continue
        rem = remaining_hours(task)
        tid = int(task["task_id"])
        if rem <= EPSILON:
            continue
        deadline = parse_dt(task["deadline"])
        p = priority(task, now)
        work[tid] = {
            "task": task,
            "remaining": rem,
            "deadline": deadline,
            "score": p["score"],
            "title": task["title"],
            "subject": task.get("subject", ""),
        }

    for sess in done_sessions or []:
        tid = int(sess["task_id"])
        if tid in work:
            work[tid]["remaining"] = round(
                max(0.0, work[tid]["remaining"] - float(sess["planned_hours"])), 4
            )

    ordered = sorted(
        (w for w in work.values() if w["remaining"] > EPSILON),
        key=lambda w: (-w["score"], w["deadline"]),
    )
    total_required = round(sum(w["remaining"] for w in ordered), 2)

    sessions: list[dict[str, Any]] = []
    if ordered:
        last_day = max(w["deadline"].date() for w in ordered)
        today = now.date()
        day = today
        while day <= last_day:
            free = min(day_capacity(day, student), MAX_DAY_HOURS)
            cursor = DAY_START * 60
            day_end = DAY_END * 60
            for w in ordered:
                if free <= EPSILON or cursor >= day_end:
                    break
                if w["remaining"] <= EPSILON:
                    continue
                if w["deadline"].date() < day:
                    continue
                take = min(free, w["remaining"], BLOCK_HOURS)
                take = round(take, 4)
                start_min = cursor
                end_min = cursor + _minutes(take)
                if end_min > day_end:
                    take = round((day_end - cursor) / 60.0, 4)
                    if take <= EPSILON:
                        break
                    end_min = day_end
                sessions.append(
                    {
                        "task_id": int(w["task"]["task_id"]),
                        "title": w["title"],
                        "subject": w["subject"],
                        "session_date": day.isoformat(),
                        "start_time": _fmt_clock(start_min),
                        "end_time": _fmt_clock(end_min),
                        "planned_hours": take,
                        "session_status": "Planned",
                    }
                )
                w["remaining"] = round(w["remaining"] - take, 4)
                free = round(free - take, 4)
                cursor = end_min
                if take >= BLOCK_HOURS - EPSILON and cursor < day_end:
                    cursor += BREAK_MINUTES
            day += timedelta(days=1)

    unscheduled = [
        {
            "task_id": int(w["task"]["task_id"]),
            "title": w["title"],
            "subject": w["subject"],
            "deadline": w["deadline"].strftime("%Y-%m-%dT%H:%M:%S"),
            "remaining_hours": round(w["remaining"], 2),
        }
        for w in ordered
        if w["remaining"] > 0.005
    ]
    total_scheduled = round(sum(s["planned_hours"] for s in sessions), 2)
    total_unscheduled = round(sum(u["remaining_hours"] for u in unscheduled), 2)

    return {
        "sessions": sessions,
        "unscheduled": unscheduled,
        "total_required": total_required,
        "total_scheduled": total_scheduled,
        "total_unscheduled": total_unscheduled,
    }
