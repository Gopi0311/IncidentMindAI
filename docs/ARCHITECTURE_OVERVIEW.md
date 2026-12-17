# IncidentMind AI – Architecture Overview

```
React + TypeScript + Vite (Vercel)
   │  Supabase Auth JWT + X-Organization-Id
   ▼
Flask REST API + Gunicorn (Render)
   ├── Auth & RBAC (Supabase JWKS, admin / engineer / viewer)
   ├── Collaboration & Governance (Approvals, Comments, Assignments, Notifications, Audit)
   ├── OrchestratorAgent ──► Celery Queue (Redis) ──► Celery Worker
   │                              │
   │                              ├── 1. TriageAgent
   │                              ├── 2. MemoryAgent ──────────► Hindsight Cloud (Org Bank)
   │                              ├── 3. InvestigationAgent ───► Groq API (gpt-oss-120b / gpt-oss-20b)
   │                              ├── 4. RemediationAgent (requires_approval: true)
   │                              └── 5. VerificationAgent (auto_verified: false)
   └── SQLAlchemy (PostgreSQL in Prod / SQLite in Local Dev)
```

## Key Architectural Guarantees
1. **No Auto-Execution**: `RemediationAgent` outputs recommendations with `requires_approval: true`; no production mutation is ever executed automatically.
2. **No Auto-Verification**: `VerificationAgent` enforces `human_verification_required: true` and `auto_verified: false` until an authorized engineer submits and verifies a resolution.
3. **Tenant Isolation**: Every incident, investigation, approval, comment, notification, audit log, and Hindsight memory bank is scoped by `organization_id`.
4. **Resilience & Observability**: Secret redaction (`app/utils/sanitizer.py`) runs before LLM prompts or memory retention; `AgentActivityEvent` records stage-by-stage execution timelines.
