"""Deterministic workload, priority, conflict, and overload rules (TRD Section 5)."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from .timeutil import fmt_dt, parse_date, parse_dt

IMPORTANCE_SCORES = {"Low": 30, "Medium": 60, "High": 100}
DIFFICULTY_SCORES = {"Low": 30, "Medium": 60, "High": 100}
LOAD_NORMAL_MAX = 0.70
LOAD_HEAVY_MAX = 1.00
EPSILON = 1e-6


def remaining_hours(task: dict[str, Any]) -> float:
    """Hours of work left. Completed tasks add zero."""
    if task.get("status") == "Completed":
        return 0.0
    est = float(task.get("estimated_hours", 0.0))
    progress = float(task.get("progress_percent", 0.0))
    return round(max(0.0, est * (1.0 - progress / 100.0)), 4)


def _days_left(deadline: datetime, now: datetime) -> float:
    return (deadline - now).total_seconds() / 86400.0


def urgency_score(days_left: float) -> float:
    if days_left < 0:
        return 100.0
    whole = math.floor(days_left)
    if whole <= 1:
        return 100.0
    if whole <= 2:
        return 90.0
    if whole <= 3:
        return 80.0
    if whole <= 5:
        return 65.0
    if whole <= 7:
        return 50.0
    if whole <= 14:
        return 30.0
    return 10.0


def priority_band(score: float) -> str:
    if score >= 75:
        return "Critical"
    if score >= 55:
        return "High"
    if score >= 35:
        return "Medium"
    return "Low"


def priority(task: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Score a task from 0 to 100 and explain the result in words."""
    deadline = parse_dt(task["deadline"])
    days_left = _days_left(deadline, now)
    urgency = urgency_score(days_left)
    importance = float(IMPORTANCE_SCORES.get(task.get("importance", "Medium"), 60))
    difficulty = float(DIFFICULTY_SCORES.get(task.get("difficulty", "Medium"), 60))
    rem = remaining_hours(task)
    effort = min(100.0, rem / 10.0 * 100.0)

    factors = [
        ("deadline urgency", urgency, 0.45 * urgency),
        ("importance", importance, 0.25 * importance),
        ("difficulty", difficulty, 0.15 * difficulty),
        ("remaining effort", effort, 0.15 * effort),
    ]
    score = round(sum(weighted for _, _, weighted in factors), 2)
    band = priority_band(score)
    top = sorted(factors, key=lambda f: f[2], reverse=True)[:2]

    if days_left < 0:
        due_text = "overdue"
    else:
        whole = math.floor(days_left)
        due_text = "due today" if whole == 0 else f"due in {whole} day{'s' if whole != 1 else ''}"
    reasons = []
    for name, raw, _ in top:
        if name == "deadline urgency":
            reasons.append(f"{due_text} (urgency {raw:.0f})")
        elif name in ("importance", "difficulty"):
            level = task.get("importance" if name == "importance" else "difficulty", "Medium").lower()
            reasons.append(f"{level} {name} ({raw:.0f})")
        else:
            reasons.append(f"{rem:g} h remaining ({raw:.0f})")
    reason = f"{band}: " + "; ".join(reasons) + "."

    return {
        "task_id": task.get("task_id"),
        "title": task.get("title"),
        "subject": task.get("subject"),
        "deadline": fmt_dt(deadline),
        "remaining_hours": round(rem, 2),
        "score": score,
        "band": band,
        "reason": reason,
        "factors": {
            "urgency": urgency,
            "importance": importance,
            "difficulty": difficulty,
            "effort": round(effort, 2),
            "days_left": round(days_left, 2),
        },
    }


def study_day_set(student: dict[str, Any]) -> set[int]:
    """Weekdays (Mon=0) used for study. Default all seven days."""
    import json

    raw = student.get("study_days", "[0,1,2,3,4,5,6]")
    if isinstance(raw, str):
        try:
            days = json.loads(raw)
        except Exception:
            days = [0, 1, 2, 3, 4, 5, 6]
    else:
        days = list(raw)
    return {int(d) for d in days}


def day_capacity(day: date, student: dict[str, Any]) -> float:
    if day.weekday() not in study_day_set(student):
        return 0.0
    return float(student.get("study_hours_per_day", 3.0))


def capacity_between(start: date, end: date, student: dict[str, Any]) -> float:
    if end < start:
        return 0.0
    total = 0.0
    cur = start
    while cur <= end:
        total += day_capacity(cur, student)
        cur += timedelta(days=1)
    return round(total, 4)


def usable_days(now: datetime, end: date, student: dict[str, Any]) -> list[date]:
    days = []
    cur = now.date()
    while cur <= end:
        if day_capacity(cur, student) > 0:
            days.append(cur)
        cur += timedelta(days=1)
    return days


def load_level(utilisation: float, capacity: float = 1.0, pending: float = 0.0) -> str:
    if capacity <= EPSILON:
        return "Overloaded" if pending > EPSILON else "Normal"
    if utilisation > LOAD_HEAVY_MAX + EPSILON:
        return "Overloaded"
    if utilisation >= LOAD_NORMAL_MAX - EPSILON:
        return "Heavy"
    return "Normal"


def spread_demand(
    pending_tasks: Iterable[dict[str, Any]],
    now: datetime,
    student: dict[str, Any],
    horizon_end: date,
) -> dict[date, float]:
    """Spread each task's remaining hours evenly over usable days until its deadline."""
    today = now.date()
    demand: dict[date, float] = {today + timedelta(days=i): 0.0 for i in range((horizon_end - today).days + 1)}
    for task in pending_tasks:
        rem = remaining_hours(task)
        if rem <= EPSILON:
            continue
        deadline_date = parse_dt(task["deadline"]).date()
        if deadline_date <= today:
            demand[today] = demand.get(today, 0.0) + rem
            continue
        target_end = min(deadline_date, horizon_end)
        days = usable_days(now, target_end, student)
        if not days:
            demand[today] = demand.get(today, 0.0) + rem
            continue
        share = rem / len(days)
        for d in days:
            demand[d] = demand.get(d, 0.0) + share
    return {d: round(v, 4) for d, v in demand.items()}


def detect_conflicts(
    pending_tasks: list[dict[str, Any]],
    now: datetime,
    student: dict[str, Any],
    horizon_days: int = 14,
) -> list[dict[str, Any]]:
    """Find tight 48-hour windows and 3-task 7-day clusters. Merge overlaps."""
    cutoff = now + timedelta(days=horizon_days)
    candidates = [
        t
        for t in pending_tasks
        if remaining_hours(t) > EPSILON and now <= parse_dt(t["deadline"]) <= cutoff
    ]
    candidates.sort(key=lambda t: parse_dt(t["deadline"]))

    def by_id(task_ids: Iterable[int]) -> list[dict[str, Any]]:
        wanted = set(task_ids)
        return [t for t in candidates if int(t["task_id"]) in wanted]

    def make_group(kind: str, task_ids: Iterable[int], window_end: date) -> dict[str, Any]:
        ids = sorted(set(task_ids))
        tasks = by_id(ids)
        start = now.date() if kind == "tight_window" else min(
            parse_dt(t["deadline"]).date() for t in tasks
        )
        required = round(sum(remaining_hours(t) for t in tasks), 2)
        cap = capacity_between(start, window_end, student)
        return {
            "type": kind,
            "task_ids": ids,
            "titles": [t["title"] for t in tasks],
            "window_end": window_end.isoformat(),
            "required": required,
            "capacity": round(cap, 2),
            "shortfall": round(max(0.0, required - cap), 2),
        }

    raw: list[dict[str, Any]] = []

    # Tight window: two deadlines at most 48 h apart where work exceeds capacity.
    for i, first in enumerate(candidates):
        for second in candidates[i + 1 :]:
            d1, d2 = parse_dt(first["deadline"]), parse_dt(second["deadline"])
            if d2 - d1 > timedelta(hours=48):
                break
            window_end = d2.date()
            in_window = [
                t for t in candidates if now.date() <= parse_dt(t["deadline"]).date() <= window_end
            ]
            required = sum(remaining_hours(t) for t in in_window)
            cap = capacity_between(now.date(), window_end, student)
            if required > cap + EPSILON:
                raw.append(make_group("tight_window", [int(t["task_id"]) for t in in_window], window_end))

    # Cluster: maximal spans of 3 or more tasks with deadlines within 7 days.
    i = 0
    while i < len(candidates):
        start_dt = parse_dt(candidates[i]["deadline"])
        j = i
        while j + 1 < len(candidates) and parse_dt(candidates[j + 1]["deadline"]) - start_dt <= timedelta(days=7):
            j += 1
        if j - i + 1 >= 3:
            span = candidates[i : j + 1]
            raw.append(
                make_group(
                    "cluster",
                    [int(t["task_id"]) for t in span],
                    parse_dt(span[-1]["deadline"]).date(),
                )
            )
            i = j + 1
        else:
            i += 1

    # Merge groups that share tasks (overlapping flags become one group).
    merged: list[dict[str, Any]] = []
    for item in sorted(raw, key=lambda g: (g["type"] != "tight_window", g["task_ids"])):
        ids = set(item["task_ids"])
        end = parse_dt(item["window_end"]).date()
        kind = item["type"]
        target = None
        for g in merged:
            if ids & g["ids"]:
                target = g
                break
        if target is None:
            merged.append({"type": kind, "ids": set(ids), "end": end})
        else:
            target["ids"] |= ids
            target["end"] = max(target["end"], end)
            if kind == "tight_window":
                target["type"] = "tight_window"

    # Drop clusters already wholly covered by a tight window.
    tight_sets = [g["ids"] for g in merged if g["type"] == "tight_window"]
    kept = []
    for g in merged:
        if g["type"] == "cluster" and any(g["ids"] <= t for t in tight_sets):
            continue
        kept.append(make_group(g["type"], g["ids"], g["end"]))
    kept.sort(key=lambda g: (g["window_end"], g["task_ids"]))
    for idx, group in enumerate(kept, start=1):
        group["group_id"] = idx
    return kept


def build_analysis(
    student: dict[str, Any],
    tasks: list[dict[str, Any]],
    now: datetime,
    horizon_days: int = 14,
) -> dict[str, Any]:
    """Full deterministic analysis (TRD Section 6 response shape)."""
    pending = [
        t for t in tasks if t.get("status") != "Completed" and remaining_hours(t) > EPSILON
    ]
    today = now.date()
    if pending:
        horizon_end = max(parse_dt(t["deadline"]).date() for t in pending)
    else:
        horizon_end = today + timedelta(days=horizon_days - 1)
    # Do not look further than the horizon for the capacity total.
    cap_end = min(horizon_end, today + timedelta(days=horizon_days - 1))

    total_pending = round(sum(remaining_hours(t) for t in pending), 2)
    total_capacity = round(capacity_between(today, cap_end, student), 2)
    utilisation = round(total_pending / total_capacity, 4) if total_capacity > EPSILON else 0.0
    level = load_level(utilisation, total_capacity, total_pending)

    priorities = sorted(
        (priority(t, now) for t in pending),
        key=lambda p: (-p["score"], p["deadline"]),
    )
    for rank, item in enumerate(priorities, start=1):
        item["rank"] = rank

    demand = spread_demand(pending, now, student, cap_end)
    days = []
    cur = today
    while cur <= horizon_end:
        cap = round(day_capacity(cur, student), 2)
        dem = round(demand.get(cur, 0.0), 2)
        overloaded = dem > cap + EPSILON
        days.append(
            {
                "date": cur.isoformat(),
                "capacity": cap,
                "demand": dem,
                "overloaded": overloaded,
                "excess": round(max(0.0, dem - cap), 2) if overloaded else 0.0,
            }
        )
        cur += timedelta(days=1)

    weeks: dict[str, dict[str, float]] = {}
    for d in days:
        day_obj = parse_date(d["date"])
        iso = day_obj.isocalendar()
        key = f"{iso.year}-W{iso.week:02d}"
        weeks.setdefault(key, {"capacity": 0.0, "demand": 0.0})
        weeks[key]["capacity"] += d["capacity"]
        weeks[key]["demand"] += d["demand"]
    week_list = []
    for key in sorted(weeks):
        cap_w = round(weeks[key]["capacity"], 2)
        dem_w = round(weeks[key]["demand"], 2)
        week_list.append(
            {
                "week": key,
                "capacity": cap_w,
                "demand": dem_w,
                "excess": round(max(0.0, dem_w - cap_w), 2),
                "overloaded": dem_w > cap_w + EPSILON,
            }
        )

    conflicts = detect_conflicts(pending, now, student, horizon_days=horizon_days)
    for idx, group in enumerate(conflicts, start=1):
        group["group_id"] = idx

    return {
        "student_id": student["student_id"],
        "run_at": fmt_dt(now),
        "horizon_end": horizon_end.isoformat(),
        "totals": {
            "pending_hours": total_pending,
            "capacity_hours": total_capacity,
            "utilisation": utilisation,
            "load_level": level,
            "pending_tasks": len(pending),
        },
        "priorities": priorities,
        "days": days,
        "weeks": week_list,
        "conflicts": conflicts,
    }
