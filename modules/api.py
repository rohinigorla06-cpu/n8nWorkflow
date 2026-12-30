"""FastAPI service for SmartLoad AI (TRD Section 6).

Run: uvicorn modules.api:app --host 0.0.0.0 --port 8000
Every route except /health needs the header X-API-Key.
"""
from __future__ import annotations

import hmac
import os
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import repository, service
from .database import init_db


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(title="SmartLoad AI API", version="1.1", lifespan=lifespan)


def require_key(x_api_key: str | None = Header(default=None, alias="X-API-Key")) -> None:
    expected = os.environ.get("API_KEY", "")
    if not expected:
        raise HTTPException(status_code=503, detail={"error_code": "api_key_not_set", "message": "API_KEY is not configured."})
    if not x_api_key or not hmac.compare_digest(x_api_key, expected):
        raise HTTPException(status_code=401, detail={"error_code": "unauthorized", "message": "Invalid or missing API key."})


@app.exception_handler(repository.NotFound)
def _not_found(_: Request, exc: repository.NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"error_code": "not_found", "message": str(exc)})


@app.exception_handler(repository.ValidationError)
def _invalid(_: Request, exc: repository.ValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"error_code": "validation_error", "message": str(exc)})


@app.exception_handler(ValueError)
def _value_error(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"error_code": "validation_error", "message": str(exc)})


# ------------------------------------------------------------------ models
class StudentUpdate(BaseModel):
    name: str | None = None
    branch: str | None = None
    year: int | None = Field(default=None, ge=1, le=5)
    email: str | None = None
    study_hours_per_day: float | None = Field(default=None, ge=0.5, le=16)
    study_days: list[int] | None = None
    timezone: str | None = None


class TaskCreate(BaseModel):
    student_id: str | None = None
    title: str = Field(min_length=1, max_length=120)
    subject: str = Field(min_length=1, max_length=80)
    task_type: Literal["Assignment", "Lab Record", "Exam", "Presentation", "Project", "Seminar", "Other"]
    deadline: str
    estimated_hours: float = Field(gt=0, le=100)
    progress_percent: int = Field(default=0, ge=0, le=100)
    difficulty: Literal["Low", "Medium", "High"]
    importance: Literal["Low", "Medium", "High"]
    status: Literal["Pending", "In Progress", "Completed"] | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    subject: str | None = Field(default=None, min_length=1, max_length=80)
    task_type: Literal["Assignment", "Lab Record", "Exam", "Presentation", "Project", "Seminar", "Other"] | None = None
    deadline: str | None = None
    estimated_hours: float | None = Field(default=None, gt=0, le=100)
    progress_percent: int | None = Field(default=None, ge=0, le=100)
    difficulty: Literal["Low", "Medium", "High"] | None = None
    importance: Literal["Low", "Medium", "High"] | None = None
    status: Literal["Pending", "In Progress", "Completed"] | None = None


class AnalyseRequest(BaseModel):
    horizon_days: int = Field(default=14, ge=1, le=60)


class StudyPlanRequest(BaseModel):
    use_ai: bool = False
    rebuild: bool = True
    ai_text: str | None = Field(default=None, max_length=600)


class SessionUpdate(BaseModel):
    session_status: Literal["Planned", "Done", "Skipped"] | None = None
    start_time: str | None = None


class NotifyRequest(BaseModel):
    kind: Literal["Digest", "Conflict", "Overload", "Deadline24h"] = "Digest"
    dry_run: bool = False


class ErrorReport(BaseModel):
    workflow: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=2000)


# ------------------------------------------------------------------ routes
@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/students/{student_id}")
def get_student(student_id: str, _: None = Depends(require_key)) -> dict[str, Any]:
    return repository.get_student(student_id)


@app.patch("/students/{student_id}")
def patch_student(student_id: str, body: StudentUpdate, _: None = Depends(require_key)) -> dict[str, Any]:
    return repository.update_student(student_id, body.model_dump(exclude_none=True))


@app.get("/students/{student_id}/tasks")
def get_tasks(
    student_id: str,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    _: None = Depends(require_key),
) -> list[dict[str, Any]]:
    return repository.list_tasks(student_id, status=status, date_from=date_from, date_to=date_to)


@app.post("/tasks", status_code=201)
def post_task(body: TaskCreate, _: None = Depends(require_key)) -> dict[str, Any]:
    data = body.model_dump(exclude_none=True)
    student_id = data.pop("student_id", None) or os.environ.get("DEFAULT_STUDENT_ID", "S001")
    return repository.create_task(student_id, data)


@app.patch("/tasks/{task_id}")
def patch_task(task_id: int, body: TaskUpdate, _: None = Depends(require_key)) -> dict[str, Any]:
    return repository.update_task(task_id, body.model_dump(exclude_none=True))


@app.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, _: None = Depends(require_key)) -> None:
    repository.delete_task(task_id)


@app.post("/students/{student_id}/analyse")
def analyse(
    student_id: str,
    body: AnalyseRequest | None = None,
    _: None = Depends(require_key),
) -> dict[str, Any]:
    horizon = body.horizon_days if body else 14
    return service.run_analysis(student_id, horizon_days=horizon)


@app.get("/students/{student_id}/workload")
def workload(student_id: str, _: None = Depends(require_key)) -> dict[str, Any]:
    latest = repository.get_latest_analysis(student_id)
    if latest is None:
        result = service.run_analysis(student_id)
        latest = repository.get_latest_analysis(student_id)
        assert latest is not None
    return latest


@app.post("/students/{student_id}/study-plan")
def create_plan(
    student_id: str,
    body: StudyPlanRequest | None = None,
    _: None = Depends(require_key),
) -> dict[str, Any]:
    body = body or StudyPlanRequest()
    return service.generate_plan(student_id, use_ai=body.use_ai, rebuild=body.rebuild, ai_text=body.ai_text)


@app.get("/students/{student_id}/study-plan")
def get_plan(student_id: str, _: None = Depends(require_key)) -> dict[str, Any]:
    plan = repository.get_latest_plan(student_id)
    if plan is None:
        raise repository.NotFound("No study plan yet. Create one first.")
    return plan


@app.patch("/sessions/{session_id}")
def patch_session(session_id: int, body: SessionUpdate, _: None = Depends(require_key)) -> dict[str, Any]:
    return repository.update_session(session_id, body.model_dump(exclude_none=True))


@app.post("/students/{student_id}/notify")
def notify(student_id: str, body: NotifyRequest | None = None, _: None = Depends(require_key)) -> dict[str, Any]:
    body = body or NotifyRequest()
    return service.notify(student_id, body.kind, dry_run=body.dry_run)


@app.post("/errors", status_code=201)
def report_error(body: ErrorReport, _: None = Depends(require_key)) -> dict[str, Any]:
    error_id = repository.save_error(body.workflow, body.message)
    return {"error_id": error_id, "status": "logged"}


@app.get("/errors")
def get_errors(limit: int = 50, _: None = Depends(require_key)) -> list[dict[str, Any]]:
    return repository.list_errors(limit=limit)
