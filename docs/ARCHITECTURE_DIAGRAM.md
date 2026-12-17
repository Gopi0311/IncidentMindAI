# IncidentMind AI – System Architecture Diagram

```mermaid
flowchart TB
    User["SRE / Admin / Viewer Browser"] -->|"HTTPS + Supabase JWT"| FE["React + TypeScript + Vite SPA (Vercel)"]
    FE -->|"REST API + X-Organization-Id"| API["Flask API + Gunicorn (Render)"]

    API -->|"JWKS / JWT Verify"| Supa["Supabase Auth"]
    API -->|"SQLAlchemy ORM"| DB[("PostgreSQL (Prod) / SQLite (Dev)")]
    API -->|"RBAC, Approvals, Comments, Audit"| Gov["Human-in-the-Loop Governance"]

    API -->|"Enqueue Run"| Redis[("Redis Broker & Result Backend")]
    Redis -->|"Consume Task"| Worker["Celery Worker (celery_worker.py)"]

    subgraph FiveAgentPipeline["Five-Agent Orchestration (OrchestratorAgent)"]
        T["1. TriageAgent"] --> M["2. MemoryAgent"]
        M --> I["3. InvestigationAgent"]
        I --> R["4. RemediationAgent (requires_approval: true)"]
        R --> V["5. VerificationAgent (auto_verified: false)"]
    end

    Worker --> FiveAgentPipeline
    M <-->|"Org-Isolated Recall & Verified-Only Retain"| Hindsight["Hindsight Cloud"]
    I <-->|"Bounded Prompt + 413 Retry + Fallback"| Groq["Groq API (gpt-oss-120b / gpt-oss-20b)"]
    FiveAgentPipeline -->|"Persist Runs, Hypotheses, Activity"| DB
```

## Component Summary
- **Frontend**: `frontend/src/` — React 19, TypeScript, Vite, Recharts, Lucide icons.
- **Backend API**: `backend/app/` — Flask blueprints (`auth`, `organizations`, `incidents`, `agents`, `collaboration`, `monitoring`, `memory`, `dashboard`, `health`).
- **Async Pipeline**: `backend/app/tasks/orchestration_tasks.py` + `backend/app/agents/orchestrator.py`.
- **Security**: `app/services/auth_service.py` (Supabase JWT + RBAC), `app/utils/sanitizer.py` (secret redaction).
