# n8n Docker Starter (Hostinger-ready)

This repository runs n8n in Docker, exposes port `5678`, and persists all n8n data in a Docker volume.
The default `docker-compose.yml` is aligned to Hostinger's image-based recommendation.

## Files

- `Dockerfile`: optional custom image (not required for Hostinger compose deployment).
- `docker-compose.yml`: service definition, port mapping, and persistent volume.
- `workflows/hello-world.json`: sample workflow to import and run.
- `scripts/test-container.sh`: simple health test script.

## 1) Build and start

```bash
cp .env.example .env
```

```bash
docker compose up -d
```

Open n8n at: `http://localhost:5678`

If you want to use your custom `Dockerfile` instead of `n8nio/n8n:latest`:

```bash
docker build -t n8n-hostinger .
docker volume create n8n_data
docker run -d --name n8n \
  -p 5678:5678 \
  --env-file .env \
  -v n8n_data:/home/node/.n8n \
  n8n-hostinger
```

## 2) Test container health

```bash
sh scripts/test-container.sh
```

Expected result: `n8n is healthy and reachable.`

## 3) Import and run test workflow

1. In n8n UI, click **Import from File**.
2. Select `workflows/hello-world.json`.
3. Click **Execute workflow**.
4. Confirm `Set Message` outputs:
   - `message: Hello from n8n running in Docker`

## 4) Stop

```bash
docker compose down
```

## Hostinger deployment notes

- Push this repo to GitHub.
- In Hostinger Docker deployment, use `docker-compose.yml` from repo root.
- Expose container port `5678`.
- Attach persistent storage to `/home/node/.n8n` (or keep using Docker named volume if supported).
- In `.env`, set:
  - `N8N_HOST=your-domain.com`
  - `N8N_PROTOCOL=https`
  - `WEBHOOK_URL=https://your-domain.com/`
- Set timezone if needed: `GENERIC_TIMEZONE=Asia/Kolkata` (example).


Notes
Any changes to docker we need to perform
docker network connect proxy n8n
docker restart npm

## SmartLoad AI (MVP)

SmartLoad AI is inside this repo: `modules/`, `app.py`, `tests/`, and the SmartLoad
workflows in `workflows/`. See `SmartLoad_AI_PRD.md` and `SmartLoad_AI_TRD.md`.

### Local run (Python 3.11+)

```bash
cp .env.example .env            # set API_KEY, optional GEMINI_API_KEY and Telegram values
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m modules.seed_sample
.venv/bin/streamlit run app.py                     # dashboard at http://localhost:8501
.venv/bin/uvicorn modules.api:app --port 8000      # API docs at http://localhost:8000/docs
.venv/bin/python -m pytest                         # tests
```

The dashboard shows sample student `S001`. Use the sidebar button to reload the sample data.

### API key

Every API route except `/health` needs the header `X-API-Key: <API_KEY>`.

### n8n workflows

Import these files from `workflows/` into n8n:

- `daily-analysis.json`: daily 07:00 run (analysis + plan + digest).
- `notifications.json`: hourly check for conflict, overload, and 24-hour deadline alerts.
- `ai-study-planner.json`: manual AI explanation via Gemini, with fallback text.
- `task-sync.json`: webhook `POST /webhook/smartload-task` to add a task and rebuild the plan.
- `error-handler.json`: logs workflow failures to `POST /errors`. Set it as the error workflow in n8n settings.

In n8n, set env vars `API_BASE_URL`, `API_KEY`, and `DEFAULT_STUDENT_ID`.

Test report: `documentation/TEST_REPORT.md`. Demo steps: `documentation/DEMO_SCRIPT.md`.
For n8n in Docker on the same host, set `API_BASE_URL=http://host.docker.internal:8000`,
or run `docker compose -f docker-compose.yml -f docker-compose.api.yml up -d`
and set `API_BASE_URL=http://api:8000`.

### Notifications

Set `NOTIFY_CHANNEL=telegram` with `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`, or
`NOTIFY_CHANNEL=gmail` with `SMTP_USER`, `SMTP_PASSWORD`, and `NOTIFY_EMAIL_TO`.
The API sends one message per event type per student per day.