# Technical Requirements Document (TRD)

**Product:** SmartLoad AI – Intelligent Student Workload Management System
**Version:** 1.1 (refined) · **Date:** 2026-12-30 · **Status:** Draft for build
**Related document:** `SmartLoad_AI_PRD.md`

## 1. Purpose

This document defines how to build the SmartLoad AI MVP: components, data model, rules, API, n8n workflows, dashboard, security, and tests. Requirement IDs match the PRD.

## 2. Architecture

```text
+---------------------------+        +---------------------------+
|  Streamlit Dashboard      |        |  n8n workflows (Docker)   |
|  app.py + modules/*       |        |  schedule, AI, notify     |
+------------+--------------+        +------------+--------------+
             | imports                            | HTTP (X-API-Key)
             v                                    v
+-------------------------------------------------------------+
|        Python application layer                             |
|  FastAPI (modules/api.py)  +  rules/planner/scheduler       |
+----------------------------+--------------------------------+
                             | SQLAlchemy / sqlite3
                             v
+-------------------------------------------------------------+
|  SQLite: database/smartload.db (WAL mode)                   |
|  students, tasks, workload_analyses, study_plans,           |
|  plan_sessions, notifications, settings                     |
+-------------------------------------------------------------+
                             |
                             v (optional, server side)
                    +------------------+
                    | Gemini API / LLM |  explanation text only
                    +------------------+
                    |
                    v
             Telegram Bot API / Gmail SMTP
```

**Key rule:** The Streamlit app and the n8n workflows use the same backend code. Streamlit imports the rules and repository modules directly. n8n calls the FastAPI endpoints. **n8n must never open the SQLite file directly**, because n8n runs in a separate container.

**Why FastAPI:** It is small, gives automatic docs at `/docs`, and lets the same logic serve the dashboard and n8n. If the team prefers one process, run the API at `http://127.0.0.1:8000` and set n8n's URL to `http://host.docker.internal:8000` (Docker Desktop) or the compose service name `api:8000` (same Docker network).

## 3. Technology Stack

| Component | Choice | Notes |
|---|---|---|
| Language | Python 3.11+ | Type hints, dataclasses |
| Dashboard | Streamlit | 8 views (PRD Section 9) |
| API | FastAPI + Uvicorn | `X-API-Key` header for n8n |
| Database | SQLite (WAL) | File in a mounted volume |
| Data handling | Pandas | Tables and summaries |
| Rules | Pure Python functions | Deterministic, unit-tested |
| Automation | n8n (Docker, existing compose) | 4 workflows |
| AI | Gemini (optional) | Explanation only, 10 s timeout |
| Notifications | Telegram bot (default) or Gmail SMTP | Logged, de-duplicated |

## 4. Data Model

Database file: `database/smartload.db`. Timestamps are ISO 8601 in local time zone (`Asia/Kolkata` default). Enable `PRAGMA foreign_keys = ON`.

### 4.1 students
| Column | Type | Rules |
|---|---|---|
| student_id | TEXT PK | Unique, e.g. `S001` |
| name | TEXT NOT NULL | |
| branch | TEXT NOT NULL | |
| year | INTEGER NOT NULL | 1–5 |
| email | TEXT | Optional, unique if set |
| study_hours_per_day | REAL NOT NULL | 0.5–16, default 3.0 |
| study_days | TEXT NOT NULL | JSON list, default all 7 days |
| timezone | TEXT NOT NULL | Default `Asia/Kolkata` |
| created_at, updated_at | TEXT NOT NULL | |

### 4.2 tasks
| Column | Type | Rules |
|---|---|---|
| task_id | INTEGER PK AUTOINCREMENT | |
| student_id | TEXT NOT NULL FK → students | ON DELETE CASCADE |
| title | TEXT NOT NULL | 1–120 chars |
| subject | TEXT NOT NULL | |
| task_type | TEXT NOT NULL | Assignment, Lab Record, Exam, Presentation, Project, Seminar, Other |
| deadline | TEXT NOT NULL | ISO datetime |
| estimated_hours | REAL NOT NULL | > 0, ≤ 100 |
| progress_percent | INTEGER NOT NULL | 0–100, default 0 |
| difficulty | TEXT NOT NULL | Low, Medium, High |
| importance | TEXT NOT NULL | Low, Medium, High |
| status | TEXT NOT NULL | Pending, In Progress, Completed (default Pending) |
| created_at, updated_at | TEXT NOT NULL | |

`Overdue` is derived, never stored. Status and progress stay consistent: progress = 100 → Completed; Completed → progress = 100.

### 4.3 workload_analyses
| Column | Type | Description |
|---|---|---|
| analysis_id | INTEGER PK | |
| student_id | TEXT FK | |
| run_at | TEXT | Timestamp |
| horizon_end | TEXT | Last deadline in the run |
| total_pending_hours | REAL | |
| total_capacity_hours | REAL | |
| utilisation | REAL | |
| load_level | TEXT | Normal, Heavy, Overloaded |
| payload_json | TEXT | Full result: priorities, conflicts, days (for the UI and AI) |

### 4.4 study_plans
| Column | Type | Description |
|---|---|---|
| plan_id | INTEGER PK | |
| student_id | TEXT FK | |
| analysis_id | INTEGER FK | Source analysis |
| version | INTEGER | 1, 2, 3… |
| status | TEXT | Proposed, Accepted, Revised |
| ai_explanation | TEXT | Optional, null-safe |
| created_at | TEXT | |

### 4.5 plan_sessions
| Column | Type | Description |
|---|---|---|
| session_id | INTEGER PK | |
| plan_id | INTEGER FK | ON DELETE CASCADE |
| task_id | INTEGER FK | |
| session_date | TEXT | `YYYY-MM-DD` |
| start_time, end_time | TEXT | `HH:MM` |
| planned_hours | REAL | |
| session_status | TEXT | Planned, Done, Skipped |

### 4.6 notifications
| Column | Type | Description |
|---|---|---|
| notification_id | INTEGER PK | |
| student_id | TEXT FK | |
| kind | TEXT | Digest, Conflict, Overload, Deadline24h |
| dedupe_key | TEXT UNIQUE | e.g. `digest:S001:2026-12-30` |
| sent_at | TEXT | |
| channel | TEXT | telegram / gmail |
| status | TEXT | Sent, Failed |
| error | TEXT | Nullable |

The `UNIQUE` constraint on `dedupe_key` is the duplicate guard.

### 4.7 settings
Key/value table for feature toggles: `ai_enabled`, `notify_channel`, `digest_time`, `notify_types` (JSON).

## 5. Rules Specification (deterministic, `modules/rules.py`)

All inputs are dates in the student's timezone. A "usable day" is today or later, a study day, and has remaining capacity after previously scheduled work.

### 5.1 Remaining hours
```
remaining_hours(task) = 0 if task.status == "Completed"
                     else task.estimated_hours * (1 - task.progress_percent / 100)
```

### 5.2 Priority score (0–100)
```
urgency     = 100 if deadline < now
            = 100 if days_left <= 1
            =  90 if days_left <= 2
            =  80 if days_left <= 3
            =  65 if days_left <= 5
            =  50 if days_left <= 7
            =  30 if days_left <= 14
            =  10 otherwise

importance  = {Low: 30, Medium: 60, High: 100}
difficulty  = {Low: 30, Medium: 60, High: 100}
effort      = min(100, remaining_hours / 10 * 100)

score = 0.45*urgency + 0.25*importance + 0.15*difficulty + 0.15*effort
```
`days_left = deadline - now`, in days (fractional), rounded down to whole days for the bands.
Bands: Critical ≥ 75, High 55–74, Medium 35–54, Low < 35.
Reason = band + the two factors with the largest weighted contribution, as words with numbers:
"Critical: due in 1 day (urgency 100); high importance (100)."

### 5.3 Capacity and load level
```
capacity(day)   = study_hours_per_day if day is a study day else 0
capacity(period)= sum of capacity(day) for days in period from today
pending(period) = sum of remaining_hours for tasks whose deadline <= period_end
utilisation     = pending / capacity        (capacity = 0 -> Overloaded if pending > 0)
load_level      = Normal if u < 0.70, Heavy if 0.70 <= u <= 1.00, Overloaded if u > 1.00
```
Periods: today, each day, current week (Mon–Sun), next 7 days.

### 5.4 Daily demand (for overload and planner)
For each pending task, spread `remaining_hours` evenly over the usable days from today through the deadline date (inclusive). `demand(day)` = sum of shares on that day. A day is overloaded when `demand(day) > capacity(day)`; excess = `demand - capacity`. Overloaded days are grouped by week for the summary.

### 5.5 Deadline conflicts
Run on pending tasks due in the next 14 days.
- **Tight window:** for each pair with `deadline_b - deadline_a <= 48h`, window = `[now, max deadline]`. Flag if `sum(remaining of tasks due in window) > capacity(window)`.
- **Cluster:** any set of ≥ 3 tasks whose deadlines all fall in a 7-day span. Flag once per span.
- Merge overlapping flags into one group. Output: group ID, task IDs, window, required hours, capacity, shortfall. No shortfall for clusters; show task count and hours.

### 5.6 Scheduler (`modules/scheduler.py`)
```
tasks  = pending tasks sorted by score desc, then deadline asc
days   = study days from today to max deadline
leftover = []

for each day D in days:
    free = capacity(D)
    for each task T in tasks (still with remaining > 0, T.deadline_date >= D):
        if free <= 0: break
        take = min(free, T.remaining, 1.5)        # max 90-minute block
        add session(T, D, start=next free slot, hours=take)
        T.remaining -= take; free -= take
        if block >= 1.5h: insert 10-minute break after it

for each task with remaining > 0:
    leftover.append(task_id, remaining)
```
Sessions are placed between 08:00 and 22:00; if a day's capacity exceeds that span, place from 08:00 and cap at 14 h. Never place a session after the task deadline date. Record `total_required`, `total_scheduled`, `total_unscheduled`.

On rebuild: keep sessions with `session_status = Done`, subtract their hours from task remaining, then schedule again. Skipped sessions return their hours. Old plan → `Revised`; new plan → `Proposed`.

### 5.7 AI layer (optional)
Input (compact JSON, no name or email): load level, totals, top 5 tasks (subject, type, days left, band, reason), overloaded days, conflicts, unscheduled hours. Ask for: a 3-sentence summary and 3–5 concrete study tips. Limit output to 600 characters. Timeout 10 s, 1 retry, then fall back to a template text built from the numbers. AI never edits scores, hours, or the plan.

## 6. API (`modules/api.py`, FastAPI)

Base URL `http://api:8000`. Every route except `/health` requires `X-API-Key: <API_KEY>`. Missing or wrong key → 401. Validation error → 422 with field messages. Unknown ID → 404.

| Method | Path | Body / Query | Returns |
|---|---|---|---|
| GET | `/health` | — | `{status:"ok"}` |
| GET | `/students/{id}` | — | Student |
| PATCH | `/students/{id}` | hours, study_days, email | Student |
| GET | `/students/{id}/tasks` | `status?`, `from?`, `to?` | Task list |
| POST | `/tasks` | Task fields (no IDs) | Created task |
| PATCH | `/tasks/{task_id}` | Any editable fields | Task |
| DELETE | `/tasks/{task_id}` | — | 204 |
| POST | `/students/{id}/analyse` | `horizon_days?` (default 14) | Analysis result (JSON per 4.3 payload) |
| GET | `/students/{id}/workload` | — | Latest analysis |
| POST | `/students/{id}/study-plan` | `{use_ai: bool, rebuild: bool}` | Plan with sessions + unscheduled |
| GET | `/students/{id}/study-plan` | — | Latest plan |
| PATCH | `/sessions/{session_id}` | `session_status`, `start_time` | Session |
| POST | `/students/{id}/notify` | `{kind, dry_run?}` | Send result |

Response shape for analysis:
```json
{
  "student_id": "S001",
  "run_at": "2026-12-30T09:00:00+05:30",
  "totals": {"pending_hours": 21.5, "capacity_hours": 15.0, "utilisation": 1.43, "load_level": "Overloaded"},
  "priorities": [{"task_id": 4, "title": "DBMS Assignment", "score": 91.0, "band": "Critical", "reason": "...", "remaining_hours": 4.0}],
  "days": [{"date": "2026-12-31", "capacity": 3.0, "demand": 5.0, "overloaded": true, "excess": 2.0}],
  "conflicts": [{"group_id": 1, "type": "tight_window", "task_ids": [4, 5], "window_end": "...", "required": 8.0, "capacity": 6.0, "shortfall": 2.0}]
}
```

## 7. n8n Workflows

n8n runs from the existing Docker setup (`docker-compose.yml`, port 5678). Add `host.docker.internal` mapping where needed, or run the API as a compose service on the same network. Store the API URL, API key, bot token, and chat ID in n8n credentials or env vars, never in node code.

### WF1 — `daily-analysis.json`
Schedule Trigger (daily 07:00, timezone `Asia/Kolkata`) → HTTP GET `/students/S001` → HTTP POST `/students/S001/analyse` → HTTP POST `/students/S001/study-plan` `{use_ai:true, rebuild:false}` → IF no error → POST `/students/S001/notify` `{kind:"digest"}`. On HTTP error → Error Trigger workflow or Set node writing a failure log entry. Exports analysis ID and plan ID in the run output.

### WF2 — `notifications.json`
Schedule Trigger (every hour) → HTTP GET `/students/S001/workload` → Code: build alert list if (a) conflict exists today, (b) an overloaded day is in the next 3 days, (c) a task is due in ≤ 24 h. → IF list not empty → POST `/students/S001/notify` per alert. The API applies `dedupe_key`, so repeated runs send nothing new. Failed sends set `status = Failed` and retry on the next run.

### WF3 — `ai-study-planner.json` (used when AI runs inside n8n)
Manual/Execute Workflow Trigger → HTTP GET `/students/S001/workload` → AI Agent node with Chat Model (Gemini) → Structured Output Parser (summary: string, tips: string[3–5]) → Code: trim to 600 chars, reject if empty → HTTP POST `/students/S001/study-plan` with `{use_ai:true, note}` or PATCH to save `ai_explanation`. On model error → continue with `{use_ai:false}`.

### WF4 — `task-sync.json` (optional)
Webhook → HTTP PATCH task → HTTP POST `/students/S001/analyse` → rebuild plan. Useful for external triggers such as a form or calendar event later.

## 8. Streamlit Application

- `app.py` (entry, navigation) + `modules/` (`database.py`, `repository.py`, `rules.py`, `scheduler.py`, `ai.py`, `notifications.py`, `api.py`).
- Streamlit calls the Python modules directly (no HTTP to itself). The API is the same functions under FastAPI routes.
- `st.session_state` holds the selected student and the latest analysis; use `st.cache_data(ttl=60)` for queries and clear it after writes.
- All forms validate before write and show inline errors. Tables use `st.dataframe` with column config; task edit uses a form with the same validation as the API.
- Charts: per-day demand vs capacity bar chart with an overload colour; priority list with band badges; plan grouped by date.
- The planner has an "AI explanation" toggle. If AI is off or fails, show the template text.

## 9. Validation and Business Rules

| Rule | Where enforced |
|---|---|
| Required fields present; title 1–120 chars | Pydantic model + Streamlit form |
| `estimated_hours` 0 < x ≤ 100; progress 0–100 | Pydantic + DB CHECK |
| deadline is a valid future or past ISO datetime | Pydantic |
| enum values only (type, difficulty, importance, status) | Pydantic + DB CHECK |
| progress 100 ⇔ Completed | Service layer |
| Completed tasks excluded from pending hours | Rules |
| Plan never exceeds daily capacity or task deadline | Scheduler invariant, tested |
| One notification per kind per student per day | DB unique `dedupe_key` |
| Analysis saved only if the whole run succeeds | Transaction |

## 10. Security and Privacy

- Secrets in `.env` (gitignored): `API_KEY`, `GEMINI_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `SMTP_*`, `N8N_*`. Never commit `.env`. `.env.example` lists names only.
- API key compared with `hmac.compare_digest`; rotate per deployment; n8n stores it as an HTTP Header credential.
- Bind API to localhost or the internal Docker network; do not publish it to the internet without TLS and key.
- Demo data is synthetic. Do not send student name or email to the AI provider.
- Logs: IDs, counts, error codes. No tokens, no message bodies with personal data.

## 11. Error Handling and Observability

- API returns structured errors `{error_code, message, field?}`. n8n Error Trigger workflow writes `{workflow, at, error}` to a log file or table.
- Database writes use transactions; rollback on failure so tasks are never half-updated.
- AI and notification calls: timeout 10 s, max 2 retries on 5xx/timeout, then record and continue.
- Dashboard shows `st.error` with a plain-language cause and a retry hint.
- Optional `/health` check at the start of each workflow; fail fast if the DB or API is unreachable.

## 12. Testing

| Level | Tests |
|---|---|
| Unit | Remaining hours; priority score and band at each urgency threshold; load level at 0.69/0.70/1.00/1.01; daily spreading; tight-window conflict; cluster conflict; no false conflict; scheduler capacity and deadline invariants; leftover calculation; rebuild keeps Done sessions; progress↔status rule |
| API | Auth 401 without key; CRUD happy path and 422 cases; analyse saves a row and returns the schema; notify de-duplicates on second call |
| Integration | n8n WF1 runs end to end against local API and writes one analysis + one plan; Telegram sandbox message arrives; second digest run sends nothing |
| Acceptance | Run PRD Section 13 cases 1–11 on the seeded dataset |
| Properties | Random 200 task sets: no day over capacity; no session after deadline; every pending hour is scheduled or leftover |

Target: ≥ 90% line coverage on `rules.py` and `scheduler.py`.

## 13. Deployment and Configuration

Local:
```bash
cp .env.example .env            # set API_KEY, GEMINI_API_KEY (optional), TELEGRAM_*
pip install -r requirements.txt
python -m modules.init_db && python -m modules.seed_sample
uvicorn modules.api:app --host 0.0.0.0 --port 8000 &
streamlit run app.py
docker compose up -d            # n8n on :5678, import workflows from workflows/
```
Docker (if API is added to compose): add an `api` service built from the repo `Dockerfile` that mounts `./database` at `/data`; set `DATABASE_PATH=/data/smartload.db`. n8n calls `http://api:8000`. SQLite WAL mode allows concurrent readers; writes are short and rare at this scale. Move to PostgreSQL if the app becomes multi-user (v2).

## 14. Folder Structure

```text
SmartLoad_AI/
|-- app.py
|-- requirements.txt
|-- .env.example
|-- docker-compose.yml
|-- Dockerfile
|-- database/            # smartload.db (gitignored), schema.sql, sample_data.csv
|-- modules/
|   |-- database.py      # connection, WAL, foreign keys
|   |-- repository.py    # queries per table
|   |-- rules.py         # priority, workload, conflicts
|   |-- scheduler.py     # planner + rebuild
|   |-- ai.py            # Gemini call + template fallback
|   |-- notifications.py # Telegram / Gmail + dedupe
|   |-- api.py           # FastAPI routes
|   |-- init_db.py
|   `-- seed_sample.py
|-- tests/
|-- workflows/           # daily-analysis.json, notifications.json, ai-study-planner.json, task-sync.json
|-- documentation/
|   |-- PRD.md
|   `-- TRD.md
`-- PRD.md, TRD.md (project root copies)
```

## 15. Deliverables

1. Schema + seed script with the scenario from PRD Section 10.
2. Rules, scheduler, AI, notification modules with unit tests.
3. FastAPI service with API-key auth.
4. Streamlit dashboard with 8 views.
5. Four n8n workflow exports, importable into the running n8n.
6. Test report (unit, API, integration, acceptance) and short demo script.
7. Refined PRD and TRD.

## 16. Open Decisions (confirm before M2)

1. Run the API as a compose service (`api:8000`) or on the host (`host.docker.internal:8000`)?
2. Notification channel for the demo: Telegram or Gmail?
3. Is the AI explanation required for the demo, or a nice-to-have?
4. Confirm the default timezone and digest time (`Asia/Kolkata`, 07:00 or 08:00).
