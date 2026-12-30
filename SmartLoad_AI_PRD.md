# Product Requirements Document (PRD)

**Product:** SmartLoad AI – Intelligent Student Workload Management System
**Version:** 1.1 (refined) · **Date:** 2026-12-30 · **Status:** Draft for build
**Related document:** `SmartLoad_AI_TRD.md`

## 1. Product Summary

SmartLoad AI helps college students see their full academic workload and plan how to finish it.

A student enters tasks (assignments, lab records, exams, presentations, projects) with a deadline and an effort estimate. The system then:
1. Ranks tasks by priority and shows why.
2. Finds deadlines that clash.
3. Flags days and weeks where the work does not fit the available study time.
4. Builds a day-by-day study plan that fits the student's time.
5. Sends reminders and updates the plan when something changes.

**One-line value:** "Know what to study next, and whether you have enough time."

**MVP goal:** a working prototype on sample student data, with a Streamlit dashboard and n8n automation.

## 2. Problem

Students juggle several deadlines in one week (e.g. DBMS assignment Monday, CN lab record Tuesday, internal exam Wednesday, AI project review Thursday, seminar Friday). Reminder apps only ring at the deadline. They do not:
- Add up the total work.
- Tell which task to start first.
- Warn that three deadlines fall in two days.
- Say that the coming week needs 28 hours but only 15 are free.
- Rebuild the plan when a task slips.

## 3. Goals and Success Measures (MVP)

| Goal | Measure | Target |
|---|---|---|
| Workload is visible | Dashboard shows total pending hours and per-day load | 100% of pending tasks counted |
| Priorities are clear | Every ranked task has a readable reason | 1 reason per task |
| Conflicts are caught | Tasks due within 48 h with combined work > window capacity are flagged | All such cases flagged |
| Overload is caught | Days where demand > capacity are flagged | All such days flagged |
| Plan is usable | Generated plan respects available hours and deadlines | 0 over-capacity days, 0 sessions after deadline |
| Plan updates | Task edit or status change gives a new plan on request | ≤ 2 clicks |
| Reminders work | Test message reaches Telegram/Gmail | Delivered on sample data |

**Non-goals (v1):** official records, grades, attendance, LMS replacement, result prediction, faculty dashboard.

## 4. Users

- **Primary:** college student (single user in MVP, sample data). Needs: quick entry, clear "what now", fair warnings.
- **Secondary (later):** faculty / coordinator who reviews load across a batch. Not in MVP.

## 5. Scope

### 5.1 In scope (MVP)
- Student profile with daily study hours.
- Task CRUD with status (Pending, In Progress, Completed).
- Deterministic workload, priority, conflict, and overload analysis.
- Rule-based scheduler with AI-written explanation and advice.
- Manual trigger ("Run analysis") and daily scheduled run.
- Dashboard with 8 views (Section 9).
- Telegram or Gmail reminders with no duplicates.
- n8n workflows and exports.

### 5.2 Out of scope (MVP)
- Student self-registration and multi-user login. (MVP: one local user, API key for n8n.)
- Google Calendar sync, mobile app.
- LMS integration, grade or attendance data.
- Forecasting from history (rule-based only in MVP).

## 6. Features

### F1. Student Profile
Store student ID, name, branch, year, email (optional), and **study hours per day** (default 3, range 0.5–16). Default study days: Monday–Sunday, editable.

### F2. Task Management
Fields: title, subject, type (Assignment, Lab Record, Exam, Presentation, Project, Seminar, Other), deadline (date + time), estimated hours (> 0), difficulty (Low/Medium/High), importance (Low/Medium/High), progress % (0–100), status.

Rules:
- Status = Completed when progress = 100%. Work remaining can also be set directly.
- **Remaining hours = estimated hours − (estimated hours × progress % / 100).**
- **Overdue** is not stored. It is derived: deadline < now and status ≠ Completed.
- Completed tasks add 0 to pending workload.

### F3. Workload Analysis
- **Pending hours** = sum of remaining hours for all non-completed tasks.
- **Capacity** for a period = study hours per day × number of usable days in the period.
- **Utilisation** = pending hours in period ÷ capacity in period.
- Load level for a period:
  - Normal: utilisation < 0.70
  - Heavy: 0.70 ≤ utilisation ≤ 1.00
  - Overloaded: utilisation > 1.00

### F4. Priority Ranking
Each task gets a 0–100 score from four factors. Weights are fixed in MVP (TRD Section 6):

| Factor | Weight | Meaning |
|---|---|---|
| Urgency | 45% | Days left until deadline; overdue = 100 |
| Importance | 25% | Low 30 / Medium 60 / High 100 |
| Difficulty | 15% | Low 30 / Medium 60 / High 100 |
| Remaining effort | 15% | More remaining work rises earlier |

Bands: Critical ≥ 75, High 55–74, Medium 35–54, Low < 35.
The UI shows the band and the two largest contributing factors in words, e.g. "Critical: due in 1 day; high importance."

### F5. Deadline Conflict Detection
A conflict group is flagged when either condition holds in the next 14 days:
- **Tight window:** two or more tasks due within 48 hours, and their combined remaining hours > capacity in that window.
- **Cluster:** three or more tasks due within 7 days.

The alert names the tasks, the window, and the shortfall in hours.

### F6. Overload Detection
For each day from today to the last deadline, the system spreads each task's remaining hours evenly over the usable days until its deadline. Then per-day demand is compared with daily capacity. Overloaded days and weeks are listed with the excess hours and the tasks that cause them.

### F7. Study Planner
The scheduler is deterministic, so plans are feasible and testable. AI is optional and only writes the explanation.

Rules:
1. Sort tasks by priority score.
2. Fill study days in date order up to daily capacity.
3. Split each task into sessions of 30–90 minutes; add a 10-minute break after each 90-minute block.
4. Never schedule a session after the task deadline. If work does not fit, list it under **Unscheduled** with the missing hours.
5. Show overload before the plan and say that some work cannot fit.
6. Sessions are editable (move, shorten, skip). A skipped session returns its hours to the task and the plan rebuilds.

### F8. Dynamic Rescheduling
Triggered by: progress/status change, deadline or effort change, profile hours change, or "Rebuild plan". The system recalculates workload and builds a new plan, keeps completed sessions, and marks the old plan **Revised**.

### F9. Progress Tracking
Counts of completed, in-progress, pending, and overdue tasks; % of pending hours done; per-subject completion.

### F10. Notifications
- **Daily digest** (default 08:00 local): overdue, due in 24 h, due in 72 h, overloaded days this week, top 3 priority tasks.
- **Conflict/overload alert:** sent once per day when a new flag appears.
- Channel: Telegram bot or Gmail (config choice; Telegram default).
- One message per event per day; a log table stops duplicates.
- Student can turn each type on or off.

## 7. Functional Requirements

| ID | Requirement | Feature |
|---|---|---|
| FR01 | Store and retrieve the student profile, including daily study hours. | F1 |
| FR02 | Create, read, update, and delete tasks with all fields in F2. | F2 |
| FR03 | Reject missing required fields, non-positive hours, invalid dates, and out-of-range values with a clear message. | F2 |
| FR04 | Compute remaining hours per task and total pending hours. | F3 |
| FR05 | Compute daily and weekly capacity and load level (Normal/Heavy/Overloaded). | F3 |
| FR06 | Rank pending tasks by the F4 score and give a reason for each. | F4 |
| FR07 | Detect tight-window and cluster conflicts. | F5 |
| FR08 | Detect overloaded days and weeks and name the causing tasks. | F6 |
| FR09 | Build a plan that respects capacity and deadlines; list unscheduled work. | F7 |
| FR10 | Rebuild the plan when data changes and preserve completed sessions. | F8 |
| FR11 | Show progress statistics and overdue tasks. | F9 |
| FR12 | Send digests and alerts with duplicate protection. | F10 |
| FR13 | Run the full analysis on demand and on a daily schedule from n8n. | F3–F10 |
| FR14 | (Optional) Generate an AI explanation and study tips from the computed results. | F7 |

## 8. Non-Functional Requirements

| Area | Requirement |
|---|---|
| Usability | A new user can add a task in ≤ 3 inputs on one screen. Every warning states the cause and the number. |
| Performance | Analysis for 100 tasks and a 14-day horizon completes in < 2 s. Dashboard first load < 3 s. |
| Reliability | A failed workflow logs the error and leaves task data unchanged. Analysis results are written only after full success. |
| Security | Secrets only in env vars / n8n credentials. API needs an API key. No real student data in the demo. |
| Explainability | Priority, overload, and conflict results show their inputs. AI text never replaces computed numbers. |
| Maintainability | Rules live in one module (`modules/rules.py`) with unit tests. |
| Portability | Runs locally and in Docker with the same commands. |

## 9. Dashboard Views

1. **Overview:** pending/completed/overdue counts, total pending hours, this week's load level, next 5 deadlines, top 3 tasks.
2. **Profile:** student data and study hours/days.
3. **Tasks:** table with filters; add, edit, delete; progress slider; "Mark done".
4. **Workload:** per-day and per-week demand vs capacity bars; overloaded periods highlighted.
5. **Priorities:** ranked list with score band, reason, and remaining hours.
6. **Conflicts:** conflict groups with window, tasks, and shortfall.
7. **Study Plan:** sessions by day; accept, move, skip, rebuild; unscheduled list; AI explanation (if on).
8. **Progress:** status counts, completion %, per-subject summary.

## 10. Data and Demo

- Sample dataset: 1 student, 3 subjects, about 10–12 tasks across 2 weeks, including one tight cluster and one overloaded week, to show every feature.
- All demos use synthetic names and emails.

## 11. Assumptions and Constraints

- Estimated hours are entered by the student and are roughly correct; advice quality depends on them.
- A day has study hours in one block or split; the planner treats capacity as total hours per day in MVP.
- Deadlines use local time (default `Asia/Kolkata`).
- AI provider (Gemini or other) is optional; the app must work fully without it.
- MVP is a prototype, not an official academic record.

## 12. Milestones

| Phase | Output |
|---|---|
| M1 | Schema, sample data, rules module with unit tests |
| M2 | Streamlit views 1–6 and 8 |
| M3 | Planner, rebuild, and view 7 |
| M4 | n8n workflows + notifications |
| M5 | AI explanation, end-to-end demo, docs |

## 13. Acceptance Criteria

The MVP is accepted when all of these pass on sample data:

1. Add/edit/delete task works; invalid input shows an error and saves nothing.
2. Pending hours equal the sum of remaining hours of non-completed tasks.
3. Load level matches the thresholds in F3 on a known test case.
4. Priority order and bands match the F4 formula; each task shows a reason.
5. The seeded tight-window cluster and the 3-task cluster are flagged; no other group is flagged.
6. The seeded overloaded week is flagged with correct excess hours.
7. The plan has no session after a deadline and no day over capacity; leftover work is listed as Unscheduled.
8. Marking a task 100% removes it from pending workload and the rebuilt plan frees its hours.
9. A test digest and alert arrive once, and a second run that day sends no duplicate.
10. Turning AI off still produces a complete analysis and plan.
11. The n8n daily workflow runs end to end and writes one analysis row.

## 14. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Estimates are wrong, plan looks unrealistic | Show "based on your estimates"; let user edit effort and rebuild |
| n8n cannot reach local SQLite file | Use the Python API only (see TRD) |
| AI returns bad or late output | AI is optional; validate and fall back to template text |
| Notification spam | One per event per day via notification log |
| Scope creep to multi-user | Hold login and faculty views for v2 |

## 15. Future Versions

Secure login and multiple students; Google Calendar sync; mobile view; forecast from past completion speed; faculty batch view; LMS import; productivity insights.
