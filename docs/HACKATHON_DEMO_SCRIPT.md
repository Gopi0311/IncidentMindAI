# IncidentMind AI – 5-Minute Live Demonstration Script

## Pre-Demo Reset (Safe & Isolated)
```powershell
cd backend
.\.venv\Scripts\python.exe demo_prep.py --reset-demo --all-scenarios
```
*(Deletes ONLY `[SYNTHETIC DEMO]` rows; real incidents and Hindsight memories are preserved.)*

---

## Sequence

### 0:00–0:30 — Introduce the Problem
- **Talking Points**: During outages, SREs lose critical minutes hunting across logs and past tickets. Worse, naive AI tools can hallucinate fixes or leak secrets. IncidentMind AI solves this with a 5-agent pipeline, verified-only organizational memory, and strict human approval gates.

### 0:30–1:00 — Show the Operations Dashboard (`/dashboard`)
- **Navigation**: Sign in at `/login` -> navigate to **Dashboard** (`/dashboard`).
- **What to Highlight**:
  - Balanced 8-KPI command grid (Total, Open, Investigating, Resolved, Critical, High Severity, Avg Resolution, AI Accuracy).
  - Real-time **Severity Distribution** and **Incidents by Service** charts.
  - **Recent Incidents** table and **Organization / Role** indicator in the collapsible sidebar.

### 1:00–1:45 — Open a Sample Incident (`/incidents` -> `/agent`)
- **Navigation**: Click **Incidents** (`/incidents`) and open one of the `[SYNTHETIC DEMO]` incidents (e.g., Database QueuePool exhaustion or Network 502 timeout), or click **Run demo scenario** on the Dashboard.
- **Expected Result**: Incident details load with sanitized symptoms, error telemetry, status badge, and collaboration/assignment panel.

### 1:45–3:00 — Run the Five-Agent Orchestration (`/agents/control`)
- **Navigation**: Open **Agent Control** (`/agents/control`), select the staged incident, ensure **Memory Agent ON** is checked, and click **Start Orchestration**.
- **Expected Result**:
  - Watch the 5 stages progress: `triage-agent` -> `memory-agent` -> `investigation-agent` -> `remediation-agent` -> `verification-agent`.
  - Click each stage to inspect duration, handoff context, and structured output.

### 3:00–3:45 — Explain Historical Memory & Root-Cause Analysis (`/agent` & `/memory`)
- **Navigation**: View the investigation output in **Incident Agent** (`/agent`) or **Memory Center** (`/memory`).
- **Expected Result**:
  - Show recalled Hindsight memories with similarity reasons and differences from the current incident.
  - Highlight Groq's ranked root-cause hypotheses, `confidence_reasoning`, `evidence_against`, and read-only `validation_steps`.

### 3:45–4:30 — Demonstrate Remediation Approval & Human Verification (`/approvals`)
- **Navigation**: Request approval for a P1/P2 remediation action -> open **Approval Center** (`/approvals`).
- **Expected Result**:
  - Show the pending approval with expected impact, potential risks, and `auto_executable: false`.
  - Approve or request changes as an authorized engineer/admin (note self-approval policy if enabled).
  - Submit an engineer resolution and mark it **Engineer Verified**, confirming only verified resolutions are retained in Hindsight Cloud and recorded in **Audit History**.

### 4:30–5:00 — Show Monitoring and Conclude (`/monitoring`)
- **Navigation**: Open **Live Monitoring** (`/monitoring`).
- **Expected Result**:
  - Show service health cards, active alerts, and deterministic anomaly rules.
  - Conclude with the core safety guarantee: *AI accelerates investigation; humans own production decisions.*
