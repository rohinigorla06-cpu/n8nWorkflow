# SmartLoad AI – Demo Script

**Length:** about 10 minutes
**Data:** sample student `S001` (Aarav Sharma)

## Setup (before the demo)

```bash
cp .env.example .env        # set API_KEY; set Gemini/Telegram values only if you want live sends
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m modules.seed_sample
.venv/bin/streamlit run app.py                    # http://localhost:8501
.venv/bin/uvicorn modules.api:app --port 8000     # http://localhost:8000/docs
```

## Part 1 – Dashboard (5 min)

1. **Overview:** show pending/completed/overdue counts, 33 h pending, Heavy load, top 3 tasks.
2. **My Academic Tasks:** add one task (e.g. "OS Quiz", due tomorrow, 2 h). Filter by subject.
3. **Workload Analysis:** show demand vs capacity bars. Point to the 3 overloaded days in the first week.
4. **Priority Tasks:** point to "AI Internal Exam" as Critical and read its reason line. Explain the formula: 45% urgency, 25% importance, 15% difficulty, 15% remaining effort.
5. **Deadline Conflicts:** show group 1 (tight window, 48 h) and group 2 (cluster, 7 days).
6. **AI Study Planner:** click "Generate / rebuild study plan". Show sessions by day, the Unscheduled list, and the template explanation. Mark one session Done.
7. Click rebuild again. Point out plan v2 and that the Done session hours were removed.
8. **Progress Tracking:** show counts and per-subject table.

## Part 2 – API (2 min)

Open `http://localhost:8000/docs`.

1. Call `GET /health` without a key. Show it works.
2. Call `GET /students/S001` without the header. Show 401.
3. Add the `X-API-Key` header. Call `POST /students/S001/analyse` with `{"horizon_days": 14}`. Show load level, conflicts, and days.
4. Call `POST /students/S001/notify` with `{"kind": "Digest", "dry_run": true}`. Show the message text.
5. Call `POST /errors` with a test workflow and message. Call `GET /errors` to show the log.

## Part 3 – n8n (3 min)

1. Import `workflows/daily-analysis.json`, `notifications.json`, `ai-study-planner.json`, `task-sync.json`, and `error-handler.json`.
2. Set n8n env vars: `API_BASE_URL`, `API_KEY`, `DEFAULT_STUDENT_ID`.
3. In n8n Settings, set "SmartLoad - Error Handler" as the error workflow.
4. Run `daily-analysis` manually. Show the five green nodes.
5. Run `ai-study-planner` manually (with `GEMINI_API_KEY` set) or show the fallback text when no key is set.
6. Run `notifications`. Show the alert items sent.
7. Send a test POST to `/webhook/smartload-task` with one task JSON. Show that a task is added and the plan rebuilds.

## Talking points

- All scores, capacity, conflicts, and plans come from fixed Python rules. AI only writes the explanation text.
- A failed workflow writes to the error log and does not change task data.
- One message per alert type per student per day.
- Next steps: live send test, Docker API service, multi-student login.
