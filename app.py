"""SmartLoad AI - Streamlit dashboard (PRD Section 9)."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import streamlit as st

from modules import repository, rules, service
from modules.database import init_db
from modules.seed_sample import seed as seed_sample
from modules.timeutil import parse_dt

st.set_page_config(page_title="SmartLoad AI", page_icon="📚", layout="wide")

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TASK_TYPES = repository.TASK_TYPES
LEVELS = repository.LEVELS


def ensure_db() -> None:
    init_db()


def student_selector() -> dict | None:
    students = repository.list_students()
    if not students:
        st.info("No student data yet. Load the sample dataset to start.")
        if st.button("Load sample data"):
            seed_sample()
            st.rerun()
        return None
    ids = [s["student_id"] for s in students]
    chosen = st.sidebar.selectbox("Student", ids, format_func=lambda i: f"{i} - {next(s['name'] for s in students if s['student_id'] == i)}")
    if st.sidebar.button("Load sample data again"):
        seed_sample()
        st.rerun()
    return repository.get_student(chosen)


def fresh_analysis(student: dict) -> dict:
    tasks = repository.list_tasks(student["student_id"])
    from modules.timeutil import now_local

    return rules.build_analysis(student, tasks, now_local(student.get("timezone", "Asia/Kolkata")))


def task_form(student_id: str, existing: dict | None = None) -> None:
    key = f"task_form_{existing['task_id'] if existing else 'new'}"
    with st.form(key):
        c1, c2, c3 = st.columns(3)
        title = c1.text_input("Title", value=existing["title"] if existing else "", max_chars=120)
        subject = c2.text_input("Subject", value=existing["subject"] if existing else "")
        ttype = c3.selectbox(
            "Type", TASK_TYPES,
            index=TASK_TYPES.index(existing["task_type"]) if existing else 0,
        )
        c4, c5, c6 = st.columns(3)
        default_dt = parse_dt(existing["deadline"]) if existing else datetime.now().replace(hour=23, minute=0, second=0, microsecond=0)
        d = c4.date_input("Deadline date", value=default_dt.date())
        t = c5.time_input("Deadline time", value=default_dt.time())
        est = c6.number_input("Estimated hours", min_value=0.5, max_value=100.0, step=0.5,
                              value=float(existing["estimated_hours"]) if existing else 2.0)
        c7, c8, c9 = st.columns(3)
        diff = c7.selectbox("Difficulty", LEVELS, index=LEVELS.index(existing["difficulty"]) if existing else 1)
        imp = c8.selectbox("Importance", LEVELS, index=LEVELS.index(existing["importance"]) if existing else 1)
        prog = c9.slider("Progress %", 0, 100, int(existing["progress_percent"]) if existing else 0, step=5)
        submitted = st.form_submit_button("Save task" if existing else "Add task")
    if submitted:
        payload = {
            "title": title.strip(),
            "subject": subject.strip(),
            "task_type": ttype,
            "deadline": datetime.combine(d, t).strftime("%Y-%m-%dT%H:%M:%S"),
            "estimated_hours": est,
            "difficulty": diff,
            "importance": imp,
            "progress_percent": prog,
        }
        try:
            if existing:
                repository.update_task(existing["task_id"], payload)
                st.success("Task updated.")
            else:
                repository.create_task(student_id, payload)
                st.success("Task added.")
            st.rerun()
        except (repository.ValidationError, ValueError, Exception) as exc:
            st.error(str(exc))


# ---------------------------------------------------------------- views
def view_overview(student: dict) -> None:
    st.header("Dashboard Overview")
    analysis = fresh_analysis(student)
    tasks = repository.list_tasks(student["student_id"])
    today = date.today()
    overdue = [t for t in tasks if t["status"] != "Completed" and parse_dt(t["deadline"]).date() < today]
    totals = analysis["totals"]
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total tasks", len(tasks))
    c2.metric("Pending", totals["pending_tasks"])
    c3.metric("Completed", sum(1 for t in tasks if t["status"] == "Completed"))
    c4.metric("Overdue", len(overdue))
    c5.metric("Pending hours", totals["pending_hours"])
    st.metric("This period's load", totals["load_level"],
              help=f"Capacity {totals['capacity_hours']} h, utilisation {totals['utilisation']:.0%}")
    if totals["load_level"] == "Overloaded":
        st.error(f"Overloaded: you need {totals['pending_hours']} h but have {totals['capacity_hours']} h.")
    elif totals["load_level"] == "Heavy":
        st.warning("Heavy load: the work nearly fills your free time.")
    else:
        st.success("Normal load: your work fits your free time.")
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Next 5 deadlines")
        upcoming = sorted(
            [t for t in tasks if t["status"] != "Completed"], key=lambda t: t["deadline"]
        )[:5]
        if upcoming:
            st.dataframe(pd.DataFrame(upcoming)[["title", "subject", "deadline", "estimated_hours", "status"]],
                         hide_index=True, use_container_width=True)
        else:
            st.write("No pending deadlines.")
    with col2:
        st.subheader("Top 3 priority tasks")
        for p in analysis["priorities"][:3]:
            st.markdown(f"**{p['title']}** — {p['band']} ({p['score']})  \n{p['reason']}")


def view_profile(student: dict) -> None:
    st.header("Student Profile")
    with st.form("profile_form"):
        c1, c2 = st.columns(2)
        name = c1.text_input("Name", value=student["name"])
        branch = c2.text_input("Branch", value=student["branch"])
        c3, c4 = st.columns(2)
        year = c3.number_input("Year", 1, 5, int(student["year"]))
        email = c4.text_input("Email", value=student.get("email") or "")
        hours = st.number_input("Study hours per day", min_value=0.5, max_value=16.0, step=0.5,
                                value=float(student["study_hours_per_day"]))
        days = st.multiselect("Study days", list(range(7)), default=student.get("study_days", list(range(7))),
                              format_func=lambda i: WEEKDAYS[i])
        submitted = st.form_submit_button("Save profile")
    if submitted:
        try:
            repository.update_student(
                student["student_id"],
                {"name": name, "branch": branch, "year": int(year), "email": email,
                 "study_hours_per_day": hours, "study_days": days},
            )
            st.success("Profile updated.")
            st.rerun()
        except (repository.ValidationError, ValueError) as exc:
            st.error(str(exc))
    st.caption(f"Student ID: {student['student_id']} · Time zone: {student['timezone']}")


def view_tasks(student: dict) -> None:
    st.header("My Academic Tasks")
    sid = student["student_id"]
    tasks = repository.list_tasks(sid)
    c1, c2 = st.columns(2)
    status_filter = c1.selectbox("Filter by status", ["All"] + repository.STATUSES)
    subject_filter = c2.selectbox("Filter by subject", ["All"] + sorted({t["subject"] for t in tasks}))
    shown = [
        t for t in tasks
        if (status_filter == "All" or t["status"] == status_filter)
        and (subject_filter == "All" or t["subject"] == subject_filter)
    ]
    if shown:
        df = pd.DataFrame(shown)[
            ["task_id", "title", "subject", "task_type", "deadline", "estimated_hours",
             "progress_percent", "difficulty", "importance", "status"]
        ]
        st.dataframe(df, hide_index=True, use_container_width=True)
    else:
        st.write("No tasks match the filter.")

    st.subheader("Add a task")
    task_form(sid)

    if tasks:
        st.subheader("Edit or update a task")
        options = {f"{t['task_id']} - {t['title']}": t for t in tasks}
        choice = st.selectbox("Select task", list(options))
        task = options[choice]
        with st.form("progress_form"):
            prog = st.slider("Progress %", 0, 100, int(task["progress_percent"]), step=5, key="prog_edit")
            st.caption("At 100% the task becomes Completed and leaves pending workload.")
            saved = st.form_submit_button("Update progress")
        if saved:
            try:
                repository.update_task(task["task_id"], {"progress_percent": prog})
                st.success("Progress updated.")
                st.rerun()
            except (repository.ValidationError, ValueError) as exc:
                st.error(str(exc))
        with st.expander("Edit all fields"):
            task_form(sid, existing=task)
        with st.expander("Delete task"):
            st.warning("This removes the task and its sessions.")
            if st.button("Delete task", key="delete_task"):
                repository.delete_task(task["task_id"])
                st.success("Task deleted.")
                st.rerun()


def view_workload(student: dict) -> None:
    st.header("Workload Analysis")
    analysis = fresh_analysis(student)
    totals = analysis["totals"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Pending hours", totals["pending_hours"])
    c2.metric("Capacity hours", totals["capacity_hours"])
    c3.metric("Utilisation", f"{totals['utilisation']:.0%}")
    c4.metric("Load level", totals["load_level"])
    df = pd.DataFrame(analysis["days"])
    if not df.empty:
        chart = df.set_index("date")[["capacity", "demand"]].rename(
            columns={"capacity": "Capacity (h)", "demand": "Demand (h)"}
        )
        st.bar_chart(chart)
        overloaded = df[df["overloaded"]]
        if not overloaded.empty:
            st.error("Overloaded days: " + ", ".join(
                f"{r['date']} (needs {r['demand']} h, excess {r['excess']} h)" for _, r in overloaded.iterrows()
            ))
        else:
            st.success("No overloaded day in the horizon.")
        st.subheader("Daily detail")
        st.dataframe(df, hide_index=True, use_container_width=True)
    st.subheader("Weekly summary")
    weeks = pd.DataFrame(analysis["weeks"])
    if not weeks.empty:
        st.dataframe(weeks, hide_index=True, use_container_width=True)


def view_priorities(student: dict) -> None:
    st.header("Priority Tasks")
    analysis = fresh_analysis(student)
    if not analysis["priorities"]:
        st.write("No pending tasks.")
        return
    df = pd.DataFrame([
        {
            "Rank": p["rank"],
            "Task": p["title"],
            "Subject": p["subject"],
            "Deadline": p["deadline"],
            "Remaining h": p["remaining_hours"],
            "Score": p["score"],
            "Band": p["band"],
            "Reason": p["reason"],
        }
        for p in analysis["priorities"]
    ])
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.caption("Score = 45% urgency + 25% importance + 15% difficulty + 15% remaining effort.")


def view_conflicts(student: dict) -> None:
    st.header("Deadline Conflicts")
    analysis = fresh_analysis(student)
    if not analysis["conflicts"]:
        st.success("No deadline conflicts found in the next 14 days.")
        return
    for g in analysis["conflicts"]:
        label = "Tight window (48 h)" if g["type"] == "tight_window" else "Cluster (7 days)"
        st.warning(
            f"**Group {g['group_id']} — {label}**  \n"
            f"Tasks: {', '.join(g.get('titles', map(str, g['task_ids'])))}  \n"
            f"Window ends: {g['window_end']} · Required: {g['required']} h · "
            f"Capacity: {g['capacity']} h · Shortfall: {g['shortfall']} h"
        )


def view_study_plan(student: dict) -> None:
    st.header("AI Study Planner")
    sid = student["student_id"]
    c1, c2 = st.columns([1, 1])
    use_ai = c1.checkbox("Use AI explanation (optional)", value=False)
    rebuild = c2.checkbox("Rebuild from previous plan (keep Done sessions)", value=True)
    if st.button("Generate / rebuild study plan", type="primary"):
        try:
            service.generate_plan(sid, use_ai=use_ai, rebuild=rebuild)
            st.success("Study plan created.")
            st.rerun()
        except Exception as exc:
            st.error(f"Could not create the plan: {exc}")

    plan = repository.get_latest_plan(sid)
    if not plan:
        st.info("No study plan yet. Click the button above to create one.")
        return
    st.caption(f"Plan v{plan['version']} · status {plan['status']} · created {plan['created_at']}")
    if plan.get("ai_explanation"):
        st.info(plan["ai_explanation"])
    if plan.get("unscheduled"):
        st.error("Work that does not fit before the deadline: " + ", ".join(
            f"{u['title']} ({u['remaining_hours']} h)" for u in plan["unscheduled"]
        ))
    if plan["sessions"]:
        df = pd.DataFrame(plan["sessions"])[
            ["session_id", "session_date", "start_time", "end_time", "title", "subject",
             "planned_hours", "session_status"]
        ]
        st.dataframe(df, hide_index=True, use_container_width=True)
        opts = {
            f"#{s['session_id']} {s['session_date']} {s['start_time']} - {s['title']} [{s['session_status']}]": s
            for s in plan["sessions"]
        }
        pick = st.selectbox("Select a session", list(opts))
        s = opts[pick]
        c3, c4 = st.columns(2)
        new_status = c3.selectbox("Session status", ["Planned", "Done", "Skipped"],
                                  index=["Planned", "Done", "Skipped"].index(s["session_status"]))
        new_start = c4.text_input("Start time (HH:MM)", value=s["start_time"])
        if st.button("Update session"):
            try:
                repository.update_session(s["session_id"], {"session_status": new_status, "start_time": new_start})
                st.success("Session updated.")
                st.rerun()
            except (repository.ValidationError, ValueError) as exc:
                st.error(str(exc))
    else:
        st.write("No sessions in this plan.")


def view_progress(student: dict) -> None:
    st.header("Progress Tracking")
    tasks = repository.list_tasks(student["student_id"])
    if not tasks:
        st.write("No tasks yet.")
        return
    today = date.today()
    counts = {
        "Completed": sum(1 for t in tasks if t["status"] == "Completed"),
        "In Progress": sum(1 for t in tasks if t["status"] == "In Progress"),
        "Pending": sum(1 for t in tasks if t["status"] == "Pending"),
        "Overdue": sum(1 for t in tasks if t["status"] != "Completed" and parse_dt(t["deadline"]).date() < today),
    }
    cols = st.columns(4)
    for col, (name, value) in zip(cols, counts.items()):
        col.metric(name, value)
    done_hours = sum(t["estimated_hours"] * t["progress_percent"] / 100 for t in tasks)
    total_hours = sum(t["estimated_hours"] for t in tasks) or 1
    st.progress(min(1.0, done_hours / total_hours))
    st.caption(f"Work done: {done_hours:.1f} of {total_hours:.1f} estimated hours ({done_hours / total_hours:.0%}).")
    rows = []
    for subject in sorted({t["subject"] for t in tasks}):
        sub = [t for t in tasks if t["subject"] == subject]
        rows.append({
            "Subject": subject,
            "Tasks": len(sub),
            "Completed": sum(1 for t in sub if t["status"] == "Completed"),
            "Pending hours": round(sum(rules.remaining_hours(t) for t in sub), 2),
        })
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)


VIEWS = {
    "Overview": view_overview,
    "Profile": view_profile,
    "My Academic Tasks": view_tasks,
    "Workload Analysis": view_workload,
    "Priority Tasks": view_priorities,
    "Deadline Conflicts": view_conflicts,
    "AI Study Planner": view_study_plan,
    "Progress Tracking": view_progress,
}


def main() -> None:
    ensure_db()
    st.sidebar.title("📚 SmartLoad AI")
    st.sidebar.caption("Intelligent student workload management")
    student = student_selector()
    if student is None:
        return
    view_name = st.sidebar.radio("View", list(VIEWS))
    VIEWS[view_name](student)


if __name__ == "__main__":
    main()
