# IncidentMind AI – Known Limitations

1. **Local Redis & Separate Celery Worker**:
   - In environments without Docker Desktop or `redis-server` running locally, asynchronous Celery queue execution cannot run in a separate worker process. Local single-process demos must set `CELERY_TASK_ALWAYS_EAGER=1` in `backend/.env`.
2. **Groq Free/On-Demand Tier Token Limits**:
   - Groq enforces per-request TPM limits (HTTP 413). While `groq_service.py` now bounds recalled memories (top 5 / 6,000 chars), truncates telemetry, and retries HTTP 413 with a 2-memory compact prompt, accounts with very low TPM caps (< 2,500 tokens) can still hit HTTP 413.
3. **Database Migrations**:
   - Schema evolution uses SQLAlchemy `db.create_all()` plus `_ensure_schema_columns()` in `app/__init__.py` rather than Alembic versioned migrations.
4. **Live Authenticated Browser E2E Coverage**:
   - Automated backend tests (91 tests) cover auth, RBAC, collaboration, approvals, orchestration, and Groq/Hindsight error handling with local SQLite and mocks. Live authenticated browser walkthroughs require configured Supabase test accounts (`Admin`, `Engineer`, `Viewer`).
5. **No Automated Remediation Execution**:
   - By design, IncidentMind AI does not execute infrastructure commands automatically; all remediation actions are human-reviewed recommendations.
