# IncidentMind AI – Project Overview

IncidentMind AI is a human-in-the-loop, multi-agent Site Reliability Engineering (SRE) platform that accelerates incident investigation while enforcing strict human governance and verified-only organizational memory.

## Core Capabilities
- **5-Stage Multi-Agent Orchestration**: Coordinated by `OrchestratorAgent` across `TriageAgent`, `MemoryAgent`, `InvestigationAgent`, `RemediationAgent`, and `VerificationAgent`.
- **Verified-Only Organizational Memory (Hindsight Cloud)**: Recalls historical precedents scoped to each organization's isolated Hindsight bank (`hindsight_bank_id`) and retains **only** engineer-verified resolutions—never unverified AI hypotheses or raw secrets.
- **Structured AI Reasoning (Groq)**: Generates ranked root-cause hypotheses with `confidence_reasoning`, `supporting_current_evidence`, `supporting_historical_evidence`, `evidence_against`, and read-only `validation_steps`.
- **Human-in-the-Loop Governance**:
  - **Approval Center**: Persistent remediation approvals (`pending`, `approved`, `rejected`, `changes_requested`, `cancelled`) with optional `prevent_self_approval` organization policy.
  - **Collaboration**: Sanitized incident comments, active-member assignments, organization-scoped in-app notifications, and append-only audit logs.
- **Enterprise Multi-Tenancy & Security**: Supabase JWT authentication, strict `organization_id` isolation, RBAC (`admin`, `engineer`, `viewer`), rate limiting, and log secret redaction.
