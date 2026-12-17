# IncidentMind AI

> **Enterprise AI Incident Response Agent powered by Hindsight Cloud Persistent Memory & Groq Reasoning**

---

## Problem Statement

At 2:00 a.m. during a production outage, every minute counts. Stateless LLM troubleshooting assistants analyze each incident from scratch—forgetting which database pool leak caused last week's outage, which config typo broke authentication, or which verified remediation safely restored checkout traffic.

**IncidentMind AI** turns ephemeral incident triage into a compounding engineering memory system for **on-call SREs**:
- **Recalls** past engineer-verified resolutions from **Hindsight Cloud** (`hindsight-client`) before reasoning.
- **Explains** *why* each memory matched, what changed when memory was turned **ON vs OFF**, and whether a fix is a **verified historical fact** or an **unconfirmed AI hypothesis**.
- **Detects** recurring root-cause patterns proactively and measures operational learning over time via a **Learning Curve**.
- **Learns safely**: only engineer-confirmed resolutions (never unverified AI guesses, raw logs, or secrets) are retained in long-term memory.

---

## Architecture

```mermaid
flowchart LR
    SRE["On-Call SRE<br/>(React 19 + Vite + TypeScript)"] -->|Supabase JWT + JSON| API["Flask API & Rate Limiter<br/>(Flask-SQLAlchemy + PyJWT)"]
    SRE <-->|Auth Session| SUPA["Supabase Auth"]

    subgraph Backend Services
        API --> SAN["Secret Redactor &<br/>Prompt Injection Guard"]
        SAN --> AGENT["Incident Agent &<br/>Memory Intelligence Engine"]
        AGENT <--> DB[("SQLite / Supabase<br/>PostgreSQL")]
        AGENT <-->|Recall Verified History<br/>Retain Confirmed Fixes| HS["Hindsight Cloud<br/>(hindsight-client SDK)"]
        AGENT -->|Structured Schema +<br/>Qwen Fallback| GROQ["Groq Inference<br/>(openai/gpt-oss-120b → qwen/qwen3-32b)"]
    end
```

---

## How Hindsight Memory Is Used

### 1. What Is Retained
When an engineer confirms and submits a resolution (`POST /api/incidents/<id>/resolve`), `hindsight_service.retain_verified_resolution` retains a structured `[ENGINEER-VERIFIED INCIDENT RESOLUTION]` document into the configured Hindsight Cloud bank (`HINDSIGHT_BANK_ID`) containing:
- `Incident Key`, `Service`, `Environment`, `Category`, and `Severity`
- Sanitized `Confirmed Root Cause`
- Sanitized `Fix Applied`
- Sanitized `Prevention Notes`
- `Verified By`, `Verified At`, and metadata/tags (`verified-resolution`, `service:<name>`, `env:<env>`, `severity:<tier>`, plus `feedback:confirmed-correct` when the engineer marks the AI's top hypothesis accurate)

### 2. When We Recall
- **During AI Investigation (`POST /api/incidents/<id>/investigate`)**: When `use_memory` is `true` (default), `hindsight_service.recall_similar_incidents` queries Hindsight Cloud with sanitized service, environment, category, symptoms, and log summary before calling Groq. When `use_memory` is `false` (for stateless baseline runs or **Compare** mode), recall is skipped cleanly (`hindsight_status="skipped"`).
- **Explicit Memory Search (`POST /api/memory/recall`)**: Engineers search historical memories with natural language and optional service/environment tag filters on the **Memory Intelligence** page.

### 3. What We Deliberately Never Store
To prevent memory poisoning and credential leaks, IncidentMind AI **never** retains in Hindsight Cloud:
- Unverified AI hypotheses or speculative root causes from `Investigation` runs
- Raw incident stack traces or error logs
- Passwords, API keys, database URLs with embedded credentials, private keys, or Bearer/JWT tokens (stripped by `sanitizer.redact_secrets`)

### 4. How Verification Works
1. AI outputs are validated with Pydantic (`requires_approval: true`, confidence bounded `0.0–1.0`) and stored strictly as unconfirmed hypotheses in SQL.
2. Only human confirmation via `Confirm Resolution` sets `status="resolved"` and commits a `Resolution` row in SQL first (so no audit record is lost if Hindsight is temporarily unreachable).
3. Hindsight retention runs idempotently (`stored_in_hindsight` flag prevents duplicate writes on retries).
4. Optional engineer feedback (`top_hypothesis_correct`) is stored in SQL + Hindsight metadata and boosts verified accurate fixes during recall re-ranking.

### 5. How Memory Changes the Output
- **Side-by-Side Comparison (`Compare` button)**: Executes `Memory: OFF` followed by `Memory: ON` on the same incident and highlights confidence shifts, recalled incident citations, newly surfaced hypotheses, and fix differences.
- **Proactive Pattern Banner**: Alerts the engineer automatically when a new incident matches **2+** past verified resolutions sharing the same root-cause pattern.
- **Explainability & Learning Curve**: Every recalled memory displays `match_reasons`, `source_incident_key`, `historical_root_cause`, `verified_resolution`, and an `"Influenced this analysis"` indicator, while `/dashboard/learning-curve` tracks real confidence, fix citations, and MTTR progression over time.

---

## Tech Stack

- **Frontend:** React 19, TypeScript, Vite, React Router v7, Tailwind CSS v4, Lucide Icons, Recharts, Supabase JS (`@supabase/supabase-js`)
- **Backend:** Python 3.14.3 / Flask, Flask-SQLAlchemy, SQLAlchemy 2.x, Flask-Limiter, Flask-Cors, PyJWT, Gunicorn, Pytest
- **AI & Memory:** Groq Python SDK (`groq`), Official Hindsight Python SDK (`hindsight-client`)
- **Database & Auth:** SQLite (local) / Supabase PostgreSQL (production), Supabase Auth

---

## Local Setup

### 1. Environment Variables (No Secrets Committed)

Copy the example environment files and populate your own keys:

- Backend: copy `backend/.env.example` → `backend/.env`
  - `GROQ_API_KEY`, `GROQ_MODEL=openai/gpt-oss-120b`, `GROQ_FALLBACK_MODEL=qwen/qwen3-32b`
  - `HINDSIGHT_API_KEY`, `HINDSIGHT_BASE_URL=https://api.hindsight.ai`, `HINDSIGHT_BANK_ID=incidentmind-incidents`
  - `SUPABASE_URL`, `SUPABASE_JWT_AUDIENCE=authenticated`
  - `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173`
- Frontend: copy `frontend/.env.example` → `frontend/.env`
  - `VITE_API_BASE_URL=http://127.0.0.1:5000/api` (or `/api` when using Vite proxy)
  - `VITE_SUPABASE_URL`
  - `VITE_SUPABASE_ANON_KEY` (public anon key only—never expose `service_role`)

### 2. Backend Setup & Demo Seed

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# Load 25 realistic resolved incidents across 4 services and retain in Hindsight Cloud
.\.venv\Scripts\python.exe scripts\seed_demo.py

# Start Flask API server (http://127.0.0.1:5000)
.\.venv\Scripts\python.exe run.py
```

### 3. Frontend Setup

```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

### 4. Verification & Tests

```powershell
# Backend test suite (mocked Groq/Hindsight + auth + rate limiting)
cd backend
.\.venv\Scripts\pytest.exe -v

# Frontend lint & production build
cd frontend
npm run lint
npm run build
```

---

## Screenshots (Placeholders)

- `![Agents Landing & Run Demo Scenario](docs/screenshots/01-agents-landing.png)` — *Add screenshot showing AI Agents catalog & one-click `Run demo scenario` button.*
- `![Memory ON vs OFF Comparison](docs/screenshots/02-memory-compare.png)` — *Add screenshot showing side-by-side stateless vs Hindsight-driven investigation diff.*
- `![Proactive Pattern Banner](docs/screenshots/03-proactive-pattern.png)` — *Add screenshot showing "Recurring pattern detected" advisory banner.*
- `![Learning Curve & Replay Mode](docs/screenshots/04-learning-curve.png)` — *Add screenshot showing Recharts Learning Curve trends and chronological Replay Demo.*

---

## Band AI Desktop Workflow Note

If pairing this application with **Band AI Desktop** for screen/audio recording, workflow capture, or desktop prompt shortcuts during hackathon judging:
- **TODO (Manual Setup):** Open Band AI Desktop prior to recording, pin the IncidentMind AI local browser window (`http://127.0.0.1:5173`), and verify desktop notifications do not obscure the top `Recurring pattern detected` banner or side-by-side `Compare` columns. (There is no programmatic Band AI SDK coupling inside this repository; Band AI Desktop operates alongside the web app as your demo capture/companion tool.)
