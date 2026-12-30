"""Database access layer for SmartLoad AI."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from .database import get_connection
from .timeutil import fmt_dt, now_local, parse_dt

TASK_TYPES = ["Assignment", "Lab Record", "Exam", "Presentation", "Project", "Seminar", "Other"]
LEVELS = ["Low", "Medium", "High"]
STATUSES = ["Pending", "In Progress", "Completed"]


class NotFound(LookupError):
    pass


class ValidationError(ValueError):
    pass


def _now_iso() -> str:
    return fmt_dt(now_local())


def _row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _student_out(row: sqlite3.Row | None) -> dict[str, Any] | None:
    data = _row(row)
    if data is None:
        return None
    try:
        data["study_days"] = json.loads(data["study_days"])
    except Exception:
        data["study_days"] = [0, 1, 2, 3, 4, 5, 6]
    return data


def _clean_task_fields(fields: dict[str, Any], creating: bool) -> dict[str, Any]:
    out = dict(fields)
    if creating:
        for key in ("title", "subject", "task_type", "deadline", "estimated_hours", "difficulty", "importance"):
            if fields.get(key) in (None, ""):
                raise ValidationError(f"Field '{key}' is required.")
    if "title" in out and out["title"] is not None:
        out["title"] = str(out["title"]).strip()
        if not (1 <= len(out["title"]) <= 120):
            raise ValidationError("Title must be 1 to 120 characters.")
    if "task_type" in out and out["task_type"] is not None and out["task_type"] not in TASK_TYPES:
        raise ValidationError(f"Task type must be one of: {', '.join(TASK_TYPES)}.")
    if "difficulty" in out and out["difficulty"] is not None and out["difficulty"] not in LEVELS:
        raise ValidationError("Difficulty must be Low, Medium, or High.")
    if "importance" in out and out["importance"] is not None and out["importance"] not in LEVELS:
        raise ValidationError("Importance must be Low, Medium, or High.")
    if "status" in out and out["status"] is not None and out["status"] not in STATUSES:
        raise ValidationError("Status must be Pending, In Progress, or Completed.")
    if "deadline" in out and out["deadline"] is not None:
        out["deadline"] = fmt_dt(parse_dt(out["deadline"]))
    if "estimated_hours" in out and out["estimated_hours"] is not None:
        try:
            hours = float(out["estimated_hours"])
        except (TypeError, ValueError) as exc:
            raise ValidationError("Estimated hours must be a number.") from exc
        if not (0 < hours <= 100):
            raise ValidationError("Estimated hours must be greater than 0 and at most 100.")
        out["estimated_hours"] = hours
    if "progress_percent" in out and out["progress_percent"] is not None:
        prog = int(out["progress_percent"])
        if not (0 <= prog <= 100):
            raise ValidationError("Progress must be between 0 and 100.")
        out["progress_percent"] = prog
    return out


def _sync_status_progress(data: dict[str, Any], existing: dict[str, Any] | None = None) -> None:
    """Keep progress and status consistent. progress 100 <=> Completed."""
    progress = data.get("progress_percent", existing.get("progress_percent") if existing else 0)
    status = data.get("status", existing.get("status") if existing else "Pending")
    if progress == 100:
        status = "Completed"
    elif status == "Completed" and progress < 100:
        progress = 100
    if existing and status == "Pending" and progress > 0 and "status" not in data:
        status = "In Progress"
    data["progress_percent"] = progress
    data["status"] = status


# ---------------------------------------------------------------- students
def get_student(student_id: str) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    finally:
        conn.close()
    data = _student_out(row)
    if data is None:
        raise NotFound(f"Student '{student_id}' not found.")
    return data


def list_students() -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute("SELECT * FROM students ORDER BY student_id").fetchall()
    finally:
        conn.close()
    return [_student_out(r) for r in rows]  # type: ignore[misc]


def create_student(data: dict[str, Any]) -> dict[str, Any]:
    if not data.get("student_id") or not data.get("name") or not data.get("branch"):
        raise ValidationError("student_id, name, and branch are required.")
    hours = float(data.get("study_hours_per_day", 3.0))
    if not (0.5 <= hours <= 16):
        raise ValidationError("Study hours per day must be between 0.5 and 16.")
    days = data.get("study_days", [0, 1, 2, 3, 4, 5, 6])
    if not days:
        raise ValidationError("Pick at least one study day.")
    now = _now_iso()
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO students (student_id, name, branch, year, email, study_hours_per_day,
               study_days, timezone, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                data["student_id"], data["name"], data["branch"], int(data.get("year", 1)),
                data.get("email") or None, hours, json.dumps(sorted(days)),
                data.get("timezone", "Asia/Kolkata"), now, now,
            ),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValidationError("Student ID already exists or data is invalid.") from exc
    finally:
        conn.close()
    return get_student(data["student_id"])


def update_student(student_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    existing = get_student(student_id)
    allowed = {"name", "branch", "year", "email", "study_hours_per_day", "study_days", "timezone"}
    updates = {}
    for key in allowed:
        if key in fields and fields[key] is not None:
            updates[key] = fields[key]
    if "study_hours_per_day" in updates:
        hours = float(updates["study_hours_per_day"])
        if not (0.5 <= hours <= 16):
            raise ValidationError("Study hours per day must be between 0.5 and 16.")
        updates["study_hours_per_day"] = hours
    if "study_days" in updates:
        if not updates["study_days"]:
            raise ValidationError("Pick at least one study day.")
        updates["study_days"] = json.dumps(sorted(int(d) for d in updates["study_days"]))
    if "year" in updates:
        year = int(updates["year"])
        if not (1 <= year <= 5):
            raise ValidationError("Year must be between 1 and 5.")
        updates["year"] = year
    if "email" in updates and updates["email"] == "":
        updates["email"] = None
    if not updates:
        return existing
    updates["updated_at"] = _now_iso()
    cols = ", ".join(f"{k} = ?" for k in updates)
    conn = get_connection()
    try:
        conn.execute(
            f"UPDATE students SET {cols} WHERE student_id = ?",
            [*updates.values(), student_id],
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValidationError("Email is already in use.") from exc
    finally:
        conn.close()
    return get_student(student_id)


# ---------------------------------------------------------------- tasks
def list_tasks(
    student_id: str,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
) -> list[dict[str, Any]]:
    get_student(student_id)
    query = "SELECT * FROM tasks WHERE student_id = ?"
    params: list[Any] = [student_id]
    if status:
        query += " AND status = ?"
        params.append(status)
    if date_from:
        query += " AND deadline >= ?"
        params.append(fmt_dt(parse_dt(date_from)))
    if date_to:
        query += " AND deadline <= ?"
        params.append(fmt_dt(parse_dt(date_to)))
    query += " ORDER BY deadline ASC, task_id ASC"
    conn = get_connection()
    try:
        rows = conn.execute(query, params).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def get_task(task_id: int) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
    finally:
        conn.close()
    data = _row(row)
    if data is None:
        raise NotFound(f"Task {task_id} not found.")
    return data


def create_task(student_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    get_student(student_id)
    data = _clean_task_fields(fields, creating=True)
    data["student_id"] = student_id
    _sync_status_progress(data)
    now = _now_iso()
    cols = [
        "student_id", "title", "subject", "task_type", "deadline", "estimated_hours",
        "progress_percent", "difficulty", "importance", "status", "created_at", "updated_at",
    ]
    values = [
        data["student_id"], data["title"], data["subject"], data["task_type"], data["deadline"],
        data["estimated_hours"], data["progress_percent"], data["difficulty"], data["importance"],
        data["status"], now, now,
    ]
    conn = get_connection()
    try:
        cur = conn.execute(
            f"INSERT INTO tasks ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            values,
        )
        conn.commit()
        task_id = cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise ValidationError(str(exc)) from exc
    finally:
        conn.close()
    return get_task(int(task_id))


def update_task(task_id: int, fields: dict[str, Any]) -> dict[str, Any]:
    existing = get_task(task_id)
    data = _clean_task_fields({k: v for k, v in fields.items() if v is not None or k == "email"}, creating=False)
    data = {k: v for k, v in data.items() if k not in ("task_id", "student_id", "created_at", "updated_at")}
    _sync_status_progress(data, existing)
    if not data:
        return existing
    data["updated_at"] = _now_iso()
    cols = ", ".join(f"{k} = ?" for k in data)
    conn = get_connection()
    try:
        conn.execute(f"UPDATE tasks SET {cols} WHERE task_id = ?", [*data.values(), task_id])
        conn.commit()
    except sqlite3.IntegrityError as exc:
        raise ValidationError(str(exc)) from exc
    finally:
        conn.close()
    return get_task(task_id)


def delete_task(task_id: int) -> None:
    get_task(task_id)
    conn = get_connection()
    try:
        conn.execute("DELETE FROM tasks WHERE task_id = ?", (task_id,))
        conn.commit()
    finally:
        conn.close()


# ---------------------------------------------------------------- analyses
def _insert_analysis(conn: sqlite3.Connection, student_id: str, analysis: dict[str, Any]) -> int:
    totals = analysis["totals"]
    cur = conn.execute(
        """INSERT INTO workload_analyses (student_id, run_at, horizon_end, total_pending_hours,
           total_capacity_hours, utilisation, load_level, payload_json)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            student_id, analysis["run_at"], analysis["horizon_end"],
            totals["pending_hours"], totals["capacity_hours"], totals["utilisation"],
            totals["load_level"], json.dumps(analysis),
        ),
    )
    return int(cur.lastrowid)


def save_analysis(student_id: str, analysis: dict[str, Any]) -> int:
    get_student(student_id)
    conn = get_connection()
    try:
        analysis_id = _insert_analysis(conn, student_id, analysis)
        conn.commit()
        return analysis_id
    finally:
        conn.close()


def get_latest_analysis(student_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM workload_analyses WHERE student_id = ? ORDER BY analysis_id DESC LIMIT 1",
            (student_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    out = dict(row)
    out["payload"] = json.loads(out.pop("payload_json"))
    return out


# ---------------------------------------------------------------- plans
def _insert_plan(
    conn: sqlite3.Connection,
    student_id: str,
    analysis_id: int | None,
    plan: dict[str, Any],
    ai_explanation: str | None,
) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) AS v FROM study_plans WHERE student_id = ?",
        (student_id,),
    ).fetchone()
    version = int(row["v"]) + 1
    conn.execute(
        "UPDATE study_plans SET status = 'Revised' WHERE student_id = ? AND status IN ('Proposed', 'Accepted')",
        (student_id,),
    )
    cur = conn.execute(
        """INSERT INTO study_plans (student_id, analysis_id, version, status, ai_explanation, created_at)
           VALUES (?, ?, ?, 'Proposed', ?, ?)""",
        (student_id, analysis_id, version, ai_explanation, _now_iso()),
    )
    plan_id = int(cur.lastrowid)
    for s in plan.get("sessions", []):
        conn.execute(
            """INSERT INTO plan_sessions (plan_id, task_id, session_date, start_time, end_time,
               planned_hours, session_status) VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                plan_id, s["task_id"], s["session_date"], s["start_time"], s["end_time"],
                s["planned_hours"], s.get("session_status", "Planned"),
            ),
        )
    return plan_id


def create_plan(
    student_id: str,
    analysis_id: int | None,
    plan: dict[str, Any],
    ai_explanation: str | None = None,
) -> dict[str, Any]:
    conn = get_connection()
    try:
        plan_id = _insert_plan(conn, student_id, analysis_id, plan, ai_explanation)
        conn.commit()
    finally:
        conn.close()
    return get_plan(plan_id)


def save_analysis_and_plan(
    student_id: str,
    analysis: dict[str, Any],
    plan: dict[str, Any],
    ai_explanation: str | None = None,
) -> dict[str, Any]:
    """Save the analysis row, plan row, and sessions in one transaction."""
    get_student(student_id)
    conn = get_connection()
    try:
        analysis_id = _insert_analysis(conn, student_id, analysis)
        plan_id = _insert_plan(conn, student_id, analysis_id, plan, ai_explanation)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    saved = get_plan(plan_id)
    saved["analysis_id"] = analysis_id
    return saved


def get_plan(plan_id: int) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM study_plans WHERE plan_id = ?", (plan_id,)).fetchone()
        if row is None:
            raise NotFound(f"Plan {plan_id} not found.")
        plan = dict(row)
        sessions = conn.execute(
            """SELECT ps.*, t.title, t.subject, t.deadline FROM plan_sessions ps
               JOIN tasks t ON t.task_id = ps.task_id
               WHERE ps.plan_id = ? ORDER BY ps.session_date, ps.start_time""",
            (plan_id,),
        ).fetchall()
    finally:
        conn.close()
    plan["sessions"] = [dict(s) for s in sessions]
    plan["unscheduled"] = _unscheduled_for(plan["sessions"])
    return plan


def _unscheduled_for(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Tasks that still have work left after the sessions in this plan."""
    planned: dict[int, float] = {}
    info: dict[int, dict[str, Any]] = {}
    for s in sessions:
        tid = int(s["task_id"])
        planned[tid] = planned.get(tid, 0.0) + float(s["planned_hours"])
        if s.get("session_status") != "Skipped":
            info[tid] = {"task_id": tid, "title": s.get("title"), "deadline": s.get("deadline")}
    out = []
    for tid, meta in info.items():
        task = get_task(tid) if tid else None
        if task is None:
            continue
        from .rules import remaining_hours

        rem = remaining_hours(task)
        left = round(rem - planned.get(tid, 0.0), 2)
        if left > 0.005:
            out.append({"task_id": tid, "title": task["title"], "remaining_hours": left})
    return out


def get_latest_plan(student_id: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT plan_id FROM study_plans WHERE student_id = ? ORDER BY plan_id DESC LIMIT 1",
            (student_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return get_plan(int(row["plan_id"]))


def get_previous_done_sessions(student_id: str) -> list[dict[str, Any]]:
    latest = get_latest_plan(student_id)
    if not latest:
        return []
    return [s for s in latest["sessions"] if s["session_status"] == "Done"]


def update_plan_status(plan_id: int, status: str) -> dict[str, Any]:
    if status not in ("Proposed", "Accepted", "Revised"):
        raise ValidationError("Plan status must be Proposed, Accepted, or Revised.")
    get_plan(plan_id)
    conn = get_connection()
    try:
        conn.execute("UPDATE study_plans SET status = ? WHERE plan_id = ?", (status, plan_id))
        conn.commit()
    finally:
        conn.close()
    return get_plan(plan_id)


def update_session(session_id: int, fields: dict[str, Any]) -> dict[str, Any]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM plan_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            raise NotFound(f"Session {session_id} not found.")
        updates = {}
        if "session_status" in fields and fields["session_status"] is not None:
            if fields["session_status"] not in ("Planned", "Done", "Skipped"):
                raise ValidationError("Session status must be Planned, Done, or Skipped.")
            updates["session_status"] = fields["session_status"]
        if "start_time" in fields and fields["start_time"] is not None:
            try:
                h, m = [int(x) for x in fields["start_time"].split(":")[:2]]
                if not (0 <= h < 24 and 0 <= m < 60):
                    raise ValueError
            except ValueError as exc:
                raise ValidationError("start_time must use HH:MM.") from exc
            updates["start_time"] = f"{h:02d}:{m:02d}"
        if updates:
            cols = ", ".join(f"{k} = ?" for k in updates)
            conn.execute(
                f"UPDATE plan_sessions SET {cols} WHERE session_id = ?",
                [*updates.values(), session_id],
            )
            conn.commit()
        out = dict(conn.execute("SELECT * FROM plan_sessions WHERE session_id = ?", (session_id,)).fetchone())
    finally:
        conn.close()
    return out


# ---------------------------------------------------------------- notifications
def get_notification(dedupe_key: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM notifications WHERE dedupe_key = ?", (dedupe_key,)).fetchone()
    finally:
        conn.close()
    return _row(row)


def save_notification(
    student_id: str,
    kind: str,
    dedupe_key: str,
    channel: str,
    status: str,
    error: str | None,
) -> None:
    conn = get_connection()
    try:
        conn.execute(
            """INSERT INTO notifications (student_id, kind, dedupe_key, sent_at, channel, status, error)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(dedupe_key) DO UPDATE SET
                 sent_at = excluded.sent_at, channel = excluded.channel,
                 status = excluded.status, error = excluded.error""",
            (
                student_id, kind, dedupe_key,
                _now_iso() if status == "Sent" else None, channel, status, error,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_notifications(student_id: str, limit: int = 20) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM notifications WHERE student_id = ? ORDER BY notification_id DESC LIMIT ?",
            (student_id, limit),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- error logs
def save_error(workflow: str, message: str) -> int:
    if not workflow or not message:
        raise ValidationError("workflow and message are required.")
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO error_logs (workflow, at, message) VALUES (?, ?, ?)",
            (workflow[:200], _now_iso(), message[:2000]),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def list_errors(limit: int = 50) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM error_logs ORDER BY error_id DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------- settings
def get_setting(key: str, default: str = "") -> str:
    conn = get_connection()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    finally:
        conn.close()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()
    finally:
        conn.close()
