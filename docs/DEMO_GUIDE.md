# IncidentMind AI — Hackathon Demo & Verification Guide

**Event:** Hack with Hyderabad 4.0  
**Stack:** React + Vite + TypeScript · Python + Flask · SQLite · Groq API · Hindsight Cloud (`hindsight-client`)

---

## 1. Project Overview

**IncidentMind AI** is an AI-powered enterprise incident response console that helps software engineers triage production/staging incidents, recall similar historical incidents from persistent memory, review ranked root-cause hypotheses, and retain engineer-verified fixes so the system gets smarter over time.

Key engineering principles:
* **No fabricated data:** Dashboard metrics come strictly from live SQLite aggregations; AI investigations fail transparently when credentials are missing or providers error.
* **Verified-only memory retention:** Only engineer-confirmed resolutions are stored in Hindsight Cloud—never unverified AI guesses, raw logs, or secrets.
* **Human-in-the-loop safety:** Every recommended action requires human review and approval; there is no automatic command execution.

---

## 2. Architecture Summary

```text
React + Vite + TypeScript UI (port 5173)
        |  HTTP / JSON (VITE_API_BASE_URL=http://127.0.0.1:5000/api)
        v
Python + Flask REST API (port 5000)
  ├── SQLite (SQLAlchemy) ── Incidents, Investigations, Resolutions, Live KPIs
  ├── Hindsight Cloud     ── recall() historical fixes, retain() verified resolutions
  └── Groq API            ── Structured JSON root-cause hypotheses & safe actions
```

---

## 3. Required Environment Variables

### Backend (`backend/.env`)
Copy [`backend/.env.example`](../backend/.env.example) to `backend/.env` and provide real keys locally (`.env` is gitignored):

```dotenv
FLASK_ENV=development
FLASK_DEBUG=1
PORT=5000
SECRET_KEY=replace-with-random-secret
DATABASE_URL=sqlite:///incidentmind.db
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

GROQ_API_KEY=your-real-groq-key
GROQ_MODEL=openai/gpt-oss-120b
GROQ_TIMEOUT_SECONDS=30

HINDSIGHT_API_KEY=your-real-hindsight-cloud-key
HINDSIGHT_BASE_URL=https://api.hindsight.ai
HINDSIGHT_BANK_ID=incidentmind-incidents
HINDSIGHT_TIMEOUT_SECONDS=15
```

### Frontend (`frontend/.env`)
```dotenv
VITE_API_BASE_URL=http://127.0.0.1:5000/api
```

---

## 4. Startup Commands

### Terminal 1 — Backend
```powershell
cd C:\Users\gopiu\OneDrive\Desktop\IncidentMindAi\backend
.\.venv\Scripts\python.exe demo_prep.py   # prepares 6 sample + Demo Incident 1 safely
.\.venv\Scripts\python.exe run.py
```
Backend runs at `http://127.0.0.1:5000`.

### Terminal 2 — Frontend
```powershell
cd C:\Users\gopiu\OneDrive\Desktop\IncidentMindAi\frontend
npm run dev
```
Frontend runs at `http://localhost:5173`.

---

## 5. Standard Demo Workflow

1. **Overview (`/`):** Show live KPIs (total, open, investigating, resolved, critical, high severity, MTTR), severity chart, service breakdown, and recent incidents table.
2. **Settings (`/settings`) & Memory Center (`/memory`):** Click **Run Live Provider Probe** / **Probe Live Connectivity** to confirm SQLite, Groq, and Hindsight Cloud are configured and reachable (API keys are never displayed).
3. **Incidents (`/incidents`):** Demonstrate search (`q`), severity/status/service filters, and pagination.
4. **Analytics (`/analytics`):** Show Recharts severity, status, and service distributions driven by real SQLite data.

---

## 6. Two-Incident Persistent Memory Demonstration

This reproducible flow proves that IncidentMind AI learns from verified resolutions using Hindsight Cloud:

### Step A — Investigate & Verify Incident 1
1. Open the prepared synthetic incident created by `demo_prep.py`:
   * **Title:** `[SYNTHETIC DEMO] Payment service database connection pool exhausted during checkout`
   * **Service:** `payment-service` · **Environment:** `staging` · **Category:** `database` · **Severity:** `high`
2. Click **Investigate with AI**.
   * **Expected Result:** Groq returns a structured JSON investigation (`summary`, ranked `root_causes` with confidence `%` and evidence, `recommended_actions` marked *Human Approval Required*, and safety warnings). If Hindsight has no prior memory for `payment-service` yet, Section C explicitly reports zero recalled memories.
3. Click **Confirm Resolution** and submit:
   * **Confirmed Root Cause:** `Unclosed SQLAlchemy database sessions in payment webhook retry loop exhausted QueuePool.`
   * **Fix Applied:** `Wrapped session lifecycle in a context manager and enabled pool_pre_ping=True.`
   * **Prevention Notes:** `Add alert when active DB pool connections exceed 80% for 2 minutes.`
   * **Verified By:** `gopi.sre`
   * **Expected Result:**
     * **Database Save:** Confirmed (`status` becomes `resolved`, `resolved_at` populated).
     * **Hindsight Memory Sync:** `Stored` (`stored_in_hindsight: true`).

### Step B — Create & Investigate Similar Incident 2
1. Click **New Incident** (`/incidents/new`)—or run `.\.venv\Scripts\python.exe demo_prep.py --stage-second`—with:
   * **Title:** `[SYNTHETIC DEMO] Payment service connection pool saturation on webhook retries`
   * **Service:** `payment-service` · **Environment:** `staging` · **Category:** `database` · **Severity:** `high`
   * **Symptoms:** `Database connection pool exhausted again under retry traffic; checkout workers stall waiting for available PostgreSQL connections.`
   * **Error Logs:** `sqlalchemy.exc.TimeoutError: QueuePool limit of size 15 overflow 5 reached, connection timed out, timeout 30.00`
2. On the new incident's detail page, click **Investigate with AI**.
   * **Expected Result:**
     * **Section C (Historical Memory):** Displays the recalled Hindsight memory from Incident 1 (`[ENGINEER-VERIFIED INCIDENT RESOLUTION]` with the confirmed root cause and fix).
     * **Section B (Root Cause Hypotheses):** Groq incorporates the recalled memory into its ranked hypotheses and cites it in supporting evidence.

---

## 7. Resetting Between Dry Runs

To reset SQLite demo incidents without deleting any real incidents or wiping Hindsight Cloud memory:

```powershell
cd C:\Users\gopiu\OneDrive\Desktop\IncidentMindAi\backend
.\.venv\Scripts\python.exe demo_prep.py --reset-demo
```

---

## 8. Common Errors & Fixes

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `503 provider_unavailable` on **Investigate with AI** | `GROQ_API_KEY` missing or invalid in `backend/.env` | Copy `backend/.env.example` to `backend/.env`, set a valid `GROQ_API_KEY`, and restart `run.py`. |
| **Hindsight Memory Sync: Failed** on **Confirm Resolution** | `HINDSIGHT_API_KEY` missing, invalid, or Hindsight Cloud unreachable | Set a valid `HINDSIGHT_API_KEY` in `backend/.env`. Your SQLite resolution is already saved safely; resubmit the identical resolution to retry sync without duplication. |
| **Backend Disconnected** in UI header | Flask server is not running on port `5000` | Start `backend\.venv\Scripts\python.exe run.py`. |
| `409 Conflict` when deleting a resolved incident | Safety rule preventing accidental deletion of resolved records | Resolved incidents are protected; use `?force=true` via API only for intentional cleanup. |

---

## 9. Current Limitations

* **Standalone Memory Search UI:** Memory Center shows live Hindsight readiness and SQLite resolution sync statuses, as standalone search/reflect endpoints (`/api/memory/recall`, `/api/memory/reflect`) are not exposed yet.
* **Single-User Hackathon Mode:** No user login/RBAC layer; `verified_by` is entered directly by the engineer.
* **No Automated Remediation:** Actions are advisory only and require human execution and verification.
