"""Application service that joins repository, rules, scheduler, AI, and notifications."""
from __future__ import annotations

from typing import Any

from . import ai, notifications, repository, rules, scheduler
from .timeutil import now_local


def _prepare(student_id: str, tasks: list[dict[str, Any]] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]], Any]:
    student = repository.get_student(student_id)
    if tasks is None:
        tasks = repository.list_tasks(student_id)
    now = now_local(student.get("timezone", "Asia/Kolkata"))
    return student, tasks, now


def run_analysis(student_id: str, horizon_days: int = 14, save: bool = True) -> dict[str, Any]:
    student, tasks, now = _prepare(student_id)
    result = rules.build_analysis(student, tasks, now, horizon_days=horizon_days)
    if save:
        analysis_id = repository.save_analysis(student_id, result)
        result["analysis_id"] = analysis_id
    return result


def generate_plan(
    student_id: str,
    use_ai: bool = False,
    rebuild: bool = True,
    ai_text: str | None = None,
) -> dict[str, Any]:
    """Run analysis, build the schedule, optionally add AI text, and save the plan."""
    student, tasks, now = _prepare(student_id)
    analysis = rules.build_analysis(student, tasks, now)

    done_sessions = repository.get_previous_done_sessions(student_id) if rebuild else []
    plan = scheduler.build_study_plan(student, tasks, now, done_sessions=done_sessions)
    explanation = ai_text
    if explanation is None and use_ai:
        explanation = ai.generate_explanation(analysis, plan)["text"]
    if explanation is not None:
        explanation = explanation[:600]
    # Analysis row, plan row, and sessions are saved together or not at all.
    saved = repository.save_analysis_and_plan(student_id, analysis, plan, explanation)
    analysis["analysis_id"] = saved["analysis_id"]
    saved["analysis"] = analysis
    return saved


def notify(student_id: str, kind: str, dry_run: bool = False) -> dict[str, Any]:
    analysis = run_analysis(student_id, save=False)
    return notifications.notify_student(student_id, kind, analysis, dry_run=dry_run)
