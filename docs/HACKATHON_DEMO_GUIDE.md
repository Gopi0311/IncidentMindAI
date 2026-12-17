# IncidentMind AI – Hackathon Demo Guide

## 1. Pre-Demo Preparation (Safe & Repeatable)

All synthetic demo incidents are prefixed with `[SYNTHETIC DEMO]` (or `[LIVE DEMO]` via `POST /api/demo/scenario`) so real user records and Hindsight Cloud verified memories are never deleted.

### Start Local Services
1. **Backend API**:
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe run.py
   ```
2. **Optional Async Worker** (requires Redis running on `127.0.0.1:6379`):
   ```powershell
   cd backend
   .\.venv\Scripts\celery.exe -A celery_worker.celery_app worker --loglevel=info --pool=solo
   ```
   *(If Redis is unavailable, set `CELERY_TASK_ALWAYS_EAGER=1` in local dev `.env` to run orchestration in-process, or demonstrate the graceful `ProviderUnavailableError` degraded handling.)*
3. **Frontend**:
   ```powershell
   cd frontend
   npm run dev
   ```

### Stage Synthetic Demo Scenarios
```powershell
cd backend
.\.venv\Scripts\python.exe demo_prep.py --reset-demo --all-scenarios
```
This removes only `[SYNTHETIC DEMO]` SQLite rows and stages Database, Network, and API Availability scenarios.

---

## 2. Live Demo Walkthrough (5 Minutes)

1. **Login & Organization Context**: Sign in via Supabase Auth (`/login`) and select the demo organization.
2. **Dashboard & Incidents**: Show open incidents, severity metrics, and `[SYNTHETIC DEMO]` isolation.
3. **Multi-Agent Orchestration**: Open a staged incident -> **Agent Control Center** -> **Run Multi-Agent Orchestration**. Highlight the 5 stages:
   - `TriageAgent`: Severity, category, and service impact classification.
   - `MemoryAgent`: Recalls verified precedent from organization-isolated Hindsight Cloud bank.
   - `InvestigationAgent`: Structured root-cause hypotheses via Groq (`openai/gpt-oss-120b` with `openai/gpt-oss-20b` fallback), confidence reasoning, and contradictions.
   - `RemediationAgent`: Prioritized P1/P2 actions, all marked `requires_approval: true`.
   - `VerificationAgent`: Confirms `human_verification_required: true`, `auto_verified: false`.
4. **Human Approval & Collaboration**:
   - Open **Approval Center** (`/approvals`) to approve/reject/request changes (with self-approval policy enforcement).
   - Add an incident comment and assign an active organization member.
   - Check the **Notification Center** and append-only **Audit History**.
5. **Verified-Only Memory Retention**:
   - Submit an engineer resolution and mark it **Engineer Verified**.
   - Show that only verified resolutions are retained in Hindsight Cloud, then run a follow-up incident to show memory recall in action.

---

## 3. Fallback Demonstration (If Groq, Hindsight, or Redis Is Unavailable)
- **Redis Unavailable**: `/api/health` and `verify_redis_broker_available()` report the broker status cleanly without crashing the app; `CELERY_TASK_ALWAYS_EAGER=1` can be used for local single-process demos.
- **Hindsight Cloud Unavailable**: `MemoryAgent` degrades gracefully (`hindsight_status: "unavailable"`), and `InvestigationAgent` continues using current incident telemetry while noting missing historical context in `warnings`.
- **Groq Unavailable / Rate Limited**: `groq_service` falls back from `openai/gpt-oss-120b` to `openai/gpt-oss-20b`, and surfaces structured `ProviderUnavailableError` messages in the UI if both fail.
