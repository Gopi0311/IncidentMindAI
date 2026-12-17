# IncidentMind AI – Hackathon Presentation (10 Slides)

## Slide 1: Title – IncidentMind AI
- **Title**: IncidentMind AI — Human-in-the-Loop Multi-Agent SRE Incident Response Platform
- **Tagline**: Faster root-cause investigation powered by Groq reasoning and verified-only Hindsight Cloud memory, governed by human approval.

## Slide 2: Problem Statement – Challenges in Traditional Incident Management
- **Alert Fatigue & Context Switching**: Engineers jump across logs, monitoring dashboards, and past tickets during outages.
- **Lost Institutional Knowledge**: Past incident fixes live in scattered docs or chat threads, forcing teams to re-solve recurring failures.
- **Unsafe AI Automation Risks**: Unchecked AI tools can hallucinate fixes, leak secrets in prompts, or mutate production systems without review.

## Slide 3: Our Solution – AI-Powered Incident Response Platform
- **Coordinated 5-Agent Pipeline**: Automates triage, historical memory recall, root-cause investigation, remediation planning, and verification readiness.
- **Verified-Only Organizational Memory**: Recalls past engineer-verified resolutions from organization-isolated Hindsight Cloud banks.
- **Strict Human-in-the-Loop Governance**: AI never auto-executes remediation (`requires_approval: true`) and never auto-verifies fixes (`auto_verified: false`).

## Slide 4: System Architecture
- **Frontend**: React + TypeScript + Vite SPA (`frontend/`) with Recharts analytics and Supabase Auth.
- **Backend**: Flask REST API (`backend/`) with SQLAlchemy (SQLite local dev / PostgreSQL production), Flask-Limiter, and secret redaction.
- **Async Execution**: Celery worker (`celery_worker.py`) backed by Redis (`CELERY_TASK_ALWAYS_EAGER=1` fallback for single-process local demos).
- **AI & Memory**: Groq API (`openai/gpt-oss-120b` + `openai/gpt-oss-20b` fallback) and Hindsight Cloud.

## Slide 5: Five-Agent Architecture
1. **Triage Agent** (`triage-agent`): Evaluates severity, category, affected service, and environment impact.
2. **Memory Agent** (`memory-agent`): Queries organization-isolated Hindsight Cloud memory and separates verified fixes from unverified context.
3. **Investigation Agent** (`investigation-agent`): Runs bounded-context Groq reasoning to produce ranked root-cause hypotheses, contradictions (`evidence_against`), and read-only `validation_steps`.
4. **Remediation Agent** (`remediation-agent`): Ranks P1/P2 mitigation steps, all gated by `requires_approval: true`.
5. **Verification Agent** (`verification-agent`): Enforces `human_verification_required: true` and `auto_verified: false` before any memory retention.

## Slide 6: Intelligent Memory – How Historical Incidents Improve Investigation
- **Verified-Only Retention**: Only engineer-verified resolutions (`engineer_verified: true`) are retained in Hindsight Cloud—never raw error logs or unverified AI guesses.
- **Organization Bank Isolation**: Each organization uses its own `hindsight_bank_id` with cross-org fallback blocked.
- **Explainable Recall**: `MemoryCenterPage` and `IncidentAgentPage` display similarity reasons, differences from the current incident, and `WhyMemoryMatters` accuracy metrics.

## Slide 7: Human-in-the-Loop – Approvals, Verification & Collaboration
- **Approval Center** (`/approvals`): Persistent remediation approvals (`pending`, `approved`, `rejected`, `changes_requested`, `cancelled`) with optional `prevent_self_approval` org policy.
- **Collaboration**: Sanitized incident comments, active-member assignments, organization-scoped notifications with unread counts, and append-only audit logs.
- **RBAC**: Enforced across `admin`, `engineer`, and `viewer` roles.

## Slide 8: Live Monitoring and Analytics
- **Live Monitoring** (`/monitoring`): Telemetry ingestion, deterministic anomaly detection rules, service health cards, and guarded auto-investigation.
- **Operations Dashboard & Analytics** (`/dashboard`, `/analytics`): Real-time severity distribution, incidents by service, MTTR, and AI accuracy with vs. without memory.

## Slide 9: Technology Stack and Security
- **Auth & Isolation**: Supabase JWT/JWKS validation, strict `organization_id` scoping on every resource, and RBAC on every endpoint.
- **Prompt & Log Safety**: Automatic secret redaction (`app/utils/sanitizer.py`) and prompt-delimiter neutralization before Groq/Hindsight calls.
- **Resilience**: Bounded prompt budgets + HTTP 413 compact retry, Groq fallback model, and graceful Hindsight/Redis degradation.

## Slide 10: Impact, Future Scope and Conclusion
- **Impact**: Reduces repetitive triage toil while keeping engineers in full control of production changes and verified knowledge.
- **Future Scope**: Additional telemetry integrations, automated staging Redis/Celery worker scaling, and expanded runbook automation behind human approval gates.
- **Conclusion**: IncidentMind AI demonstrates safe, auditable, enterprise-ready AIOps.
