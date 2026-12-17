# IncidentMind AI – Production Readiness Checklist

## Backend & Gunicorn
- [ ] `FLASK_ENV=production` and `FLASK_DEBUG=0` set.
- [ ] `SECRET_KEY` set to a strong random 64-character hex value (not the dev default).
- [ ] `TRUST_PROXY_HEADERS=1` enabled behind Render/reverse proxy (`ProxyFix` active).
- [ ] Gunicorn started with `wsgi:app` (`--workers 2 --timeout 90`).
- [ ] `/api/health` returns `200 OK` without exposing secrets.

## PostgreSQL
- [ ] `DATABASE_URL` points to production PostgreSQL (`postgresql://...`).
- [ ] SQLAlchemy pooling enabled (`pool_pre_ping: True`, `pool_recycle: 300`).
- [ ] Organization-level isolation verified (`X-Organization-Id` + `organization_id` scoping).
- [ ] Local SQLite database (`backend/instance/incidentmind.db`) not copied or merged into production.

## Redis & Celery
- [ ] `REDIS_URL`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` point to managed Redis.
- [ ] `CELERY_TASK_ALWAYS_EAGER=0` in production.
- [ ] Separate Celery worker (`celery -A celery_worker.celery_app worker --loglevel=info`) running and healthy.
- [ ] `RATELIMIT_STORAGE_URI` points to Redis (not `memory://`) when running multiple Gunicorn workers.

## Frontend (Vercel)
- [ ] `VITE_API_BASE_URL` points to the production HTTPS backend URL (`https://<your-backend>/api`), not `http://127.0.0.1:5000/api`.
- [ ] `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY` configured (no `service_role` key).
- [ ] `frontend/vercel.json` SPA rewrite (`/(.*) -> /index.html`) active.
- [ ] `npm run lint`, `npx tsc --noEmit`, and `npm run build` pass with 0 errors.

## Security & External Services
- [ ] `CORS_ORIGINS` restricted to exact production frontend origin(s) (no `*`, no trailing slash).
- [ ] `SUPABASE_URL`, `SUPABASE_JWKS_URL`, and `SUPABASE_JWT_AUDIENCE=authenticated` configured.
- [ ] `GROQ_API_KEY`, `GROQ_MODEL=openai/gpt-oss-120b`, `GROQ_FALLBACK_MODEL=openai/gpt-oss-20b` configured.
- [ ] `HINDSIGHT_API_KEY` and `HINDSIGHT_BASE_URL` configured; verified-only retention enforced.
- [ ] Human-in-the-loop approval required before any remediation execution or resolution verification.
