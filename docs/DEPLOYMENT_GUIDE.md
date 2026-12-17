# IncidentMind AI – Production Deployment Guide

This guide covers deploying IncidentMind AI without modifying local SQLite development defaults.

## Architecture Overview
- **Frontend**: React + TypeScript + Vite SPA deployed to Vercel (`frontend/vercel.json` handles SPA rewrites to `/index.html`).
- **Backend Web API**: Flask + Gunicorn (`backend/wsgi.py`) deployed to Render (`render.yaml`).
- **Async Worker**: Celery worker (`backend/celery_worker.py`) connected to Redis.
- **Database**: PostgreSQL (e.g., Supabase PostgreSQL via `DATABASE_URL`) in production; local SQLite remains the fallback when `DATABASE_URL` is unset.
- **Auth & AI**: Supabase Auth (JWKS / JWT), Groq API, and Hindsight Cloud.

---

## 1. Backend Deployment (Render / Gunicorn)

1. Provision a PostgreSQL database and a Redis instance.
2. Configure all required environment variables from [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md).
3. Build and start the web service from `backend/`:
   ```bash
   pip install -r requirements.txt
   gunicorn --bind 0.0.0.0:$PORT --workers 2 --timeout 90 wsgi:app
   ```
4. Configure the health check path to `/api/health`.
5. On startup, `create_app()` initializes SQLAlchemy tables (`db.create_all()`) and runs `_ensure_schema_columns()` for backward-compatible column additions. Do **not** auto-migrate local SQLite data into production PostgreSQL.

---

## 2. Celery Worker Deployment

Start a separate worker process pointing to the same `DATABASE_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND`:

- **Linux / Production**:
  ```bash
  cd backend
  celery -A celery_worker.celery_app worker --loglevel=info
  ```
- **Windows (local testing)**:
  ```powershell
  cd backend
  .\.venv\Scripts\celery.exe -A celery_worker.celery_app worker --loglevel=info --pool=solo
  ```

Set `CELERY_TASK_ALWAYS_EAGER=0` in production so orchestration runs execute asynchronously in the worker queue rather than blocking web requests.

---

## 3. Frontend Deployment (Vercel)

1. Set the Vercel Root Directory to `frontend`.
2. Configure `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, and `VITE_SUPABASE_ANON_KEY` in Vercel Project Settings (never include `service_role` keys or backend secrets in `VITE_*` variables).
3. Build command and output directory (configured in `frontend/vercel.json`):
   ```bash
   npm run build
   ```
   Output directory: `dist`
4. Ensure `CORS_ORIGINS` on the backend includes the exact production Vercel domain (without a trailing slash).
