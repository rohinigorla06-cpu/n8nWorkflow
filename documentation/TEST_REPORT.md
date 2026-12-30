# SmartLoad AI – Test Report

**Date:** 2026-12-30
**Version:** MVP 1.1
**Environment:** macOS, Python 3.12.16 in `.venv`
**Command:** `.venv/bin/python -m pytest -q --cov=modules.rules --cov=modules.scheduler --cov=modules.notifications --cov=modules.repository --cov-report=term-missing`

## 1. Automated test result

**54 passed, 0 failed.** The run took 0.67 s.

| Test file | What it covers |
|---|---|
| `tests/test_rules.py` | Remaining hours, urgency thresholds, priority score/band/reason, load-level thresholds, study-day capacity, demand spreading, tight-window and cluster conflicts, no false conflicts, completed tasks excluded |
| `tests/test_scheduler.py` | Capacity and deadline limits, priority order, Done-session subtraction, leftover/unscheduled hours, completed tasks ignored, 50 random task sets for invariants |
| `tests/test_api.py` | Health, 401 without/with wrong API key, student GET/PATCH, task CRUD, 422 validation, analyse + workload, plan versioning, session update, plan 404, notify dry run/sent/dedupe/failure retry, error report/list |
| `tests/test_repository.py` | Error log round trip, atomic plan save rollback on failure, analysis link between plan and analysis |
| `tests/test_notifications.py` | Retry twice then succeed; stop after two retries |

## 2. Line coverage

| Module | Statements | Missed | Coverage | TRD target |
|---|---|---|---|---|
| `modules/rules.py` | 231 | 16 | 93% | ≥ 90% (met) |
| `modules/scheduler.py` | 69 | 5 | 93% | ≥ 90% (met) |
| `modules/repository.py` | 385 | 79 | 79% | — |
| `modules/notifications.py` | 130 | 53 | 59% | — |

Uncovered notification lines are the real Telegram HTTP call and Gmail SMTP call. They need live credentials, so they are checked manually.

## 3. Performance check

The PRD target is: analysis for 100 tasks and a 14-day horizon in under 2 s.

I ran `rules.build_analysis` plus `scheduler.build_study_plan` on 100 random pending tasks, horizon 14 days, on this machine. Result: **about 0.10 s**, with 48 sessions and 173.75 h unscheduled. This is one local measurement, not a guaranteed limit for other machines.

## 4. Smoke checks run earlier

| Check | Result |
|---|---|
| `python -m modules.seed_sample` | Seeded student `S001` with 11 tasks |
| Analysis on seed data | Heavy, 33.0 h pending, 2 conflict groups, 3 overloaded days |
| Plan on seed data | Plan v1, 20 sessions, unscheduled list present |
| Telegram/Gmail digests (dry run) | Text built, status `dry_run`, nothing sent |
| FastAPI started locally | `/health` ok, no key 401, student/analyse returned data |
| Streamlit started locally | `/_stcore/health` returned ok |
| Workflow JSON files | Valid JSON, all node names and connections resolve |

## 5. Not tested yet

| Item | Why |
|---|---|
| Import and run workflows in live n8n | n8n not reachable in this session |
| Live Telegram or Gmail send | No credentials set |
| Live Gemini call | No `GEMINI_API_KEY` set; template fallback is tested |
| Docker build of `Dockerfile.api` / `docker-compose.api.yml` | Docker not checked in this session |
| Dashboard look and clicks in a browser | No browser session; only server health was checked |

## 6. Gap closure from the earlier status review

| Gap | Status |
|---|---|
| n8n error handling | Done: `workflows/error-handler.json`, `POST /errors`, `GET /errors`, `error_logs` table, tests |
| Notification retries | Done: 2 retries with backoff, tests |
| Single transaction for analysis + plan | Done: `repository.save_analysis_and_plan`, rollback test |
| Test report and demo script | Done: this file and `documentation/DEMO_SCRIPT.md` |

## 7. Acceptance criteria status (PRD Section 13)

| # | Criterion | Status |
|---|---|---|
| 1 | Task add/edit/delete + invalid input error | Met (API tests, dashboard code) |
| 2 | Pending hours = sum of remaining hours | Met (unit test) |
| 3 | Load level thresholds | Met (unit test) |
| 4 | Priority order, bands, reason | Met (unit test) |
| 5 | Seeded conflict groups flagged, no others | Met on seed data (2 groups) |
| 6 | Overloaded week flagged with excess | Met on seed data (3 days) |
| 7 | Plan respects deadline and capacity; leftovers listed | Met (unit + random tests) |
| 8 | Marking task 100% removes it from pending | Met (unit test) |
| 9 | Digest/alert arrives once, no duplicate | Dedupe met with mocked send; live send not tested |
| 10 | AI off still gives full plan | Met (template fallback test) |
| 11 | n8n daily workflow runs end to end | Not checked in live n8n |
