"""Seed one sample student with a 2-week task set that shows every feature.

Run: python -m modules.seed_sample
"""
from datetime import timedelta

from . import repository
from .database import init_db
from .timeutil import fmt_dt, now_local

STUDENT = {
    "student_id": "S001",
    "name": "Aarav Sharma",
    "branch": "Computer Science",
    "year": 3,
    "email": "aarav.sharma@example.edu",
    "study_hours_per_day": 3.0,
    "study_days": [0, 1, 2, 3, 4, 5, 6],
    "timezone": "Asia/Kolkata",
}


def seed() -> None:
    init_db()
    try:
        repository.update_student("S001", {"study_hours_per_day": 3.0})
        repository.get_student("S001")
        existing = repository.list_tasks("S001")
        for task in existing:
            repository.delete_task(task["task_id"])
    except repository.NotFound:
        repository.create_student(STUDENT)

    now = now_local(STUDENT["timezone"])

    def at(days: int, hour: int = 9, minute: int = 0) -> str:
        dt = (now + timedelta(days=days)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        return fmt_dt(dt)

    tasks = [
        # Tight cluster in the next 48 hours with more work than capacity.
        dict(title="DBMS Assignment 3", subject="DBMS", task_type="Assignment", deadline=at(1, 9),
             estimated_hours=4, progress_percent=25, difficulty="High", importance="High"),
        dict(title="Computer Networks Lab Record", subject="Computer Networks", task_type="Lab Record",
             deadline=at(1, 17), estimated_hours=3, progress_percent=0, difficulty="Medium", importance="High"),
        dict(title="AI Internal Exam", subject="AI", task_type="Exam", deadline=at(2, 10),
             estimated_hours=5, progress_percent=0, difficulty="High", importance="High"),
        # More tasks in the same week make it overloaded.
        dict(title="AI Project Review", subject="AI", task_type="Project", deadline=at(4, 11),
             estimated_hours=4, progress_percent=0, difficulty="Medium", importance="Medium"),
        dict(title="Seminar Presentation", subject="Professional Skills", task_type="Presentation",
             deadline=at(5, 14), estimated_hours=3, progress_percent=0, difficulty="Medium", importance="Medium"),
        dict(title="Operating Systems Assignment", subject="Operating Systems", task_type="Assignment",
             deadline=at(6, 9), estimated_hours=4, progress_percent=0, difficulty="High", importance="Medium"),
        # Later tasks.
        dict(title="Mini Project Report", subject="AI", task_type="Project", deadline=at(9, 23),
             estimated_hours=5, progress_percent=0, difficulty="High", importance="High"),
        dict(title="Mathematics Assignment", subject="Mathematics", task_type="Assignment",
             deadline=at(12, 9), estimated_hours=3, progress_percent=0, difficulty="Low", importance="Low"),
        dict(title="DBMS Quiz Preparation", subject="DBMS", task_type="Other", deadline=at(13, 9),
             estimated_hours=2, progress_percent=50, difficulty="Medium", importance="Medium"),
        # Completed work must not count.
        dict(title="Software Engineering Lab Record", subject="Software Engineering", task_type="Lab Record",
             deadline=at(-1, 9), estimated_hours=2, progress_percent=100, difficulty="Low", importance="Low"),
        # Overdue task.
        dict(title="English Communication Essay", subject="English", task_type="Assignment",
             deadline=at(-2, 9), estimated_hours=2, progress_percent=0, difficulty="Low", importance="Medium"),
    ]
    for task in tasks:
        repository.create_task("S001", task)
    print(f"Seeded student S001 with {len(tasks)} tasks.")


if __name__ == "__main__":
    seed()
