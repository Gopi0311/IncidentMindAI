# IncidentMind AI — Multi-Agent Architecture

IncidentMind AI separates incident response into five specialized, auditable agents coordinated by a deterministic **Orchestrator Agent**. Each agent receives only the scoped slice of `SharedAgentContext` required for its responsibility and persists lifecycle telemetry into `AgentActivityEvent`.

## Execution Pipeline

```text
Incident ──▶ Triage Agent ──▶ Memory Agent ──▶ Investigation Agent ──▶ Remediation Agent ──▶ Verification Agent
                                  │                     │
                            (Hindsight OFF or      (Groq failure marks
                             failure is non-        run failed; allows
                             blocking -> degraded)  targeted stage retry)
```

## Specialized Agents

1. **Triage Agent (`backend/app/agents/triage_agent.py`)**
   - Inspects sanitized incident symptoms, logs, and linked telemetry.
   - Classifies category, confirms or escalates priority based on production/availability signals, and documents priority rationale.

2. **Memory Agent (`backend/app/agents/memory_agent.py`)**
   - Reuses `hindsight_service` to query Hindsight Cloud unless `use_memory=False` (`agent_skipped`).
   - Separates `engineer_verified` historical fixes from unverified records.
   - Non-blocking: unavailable Hindsight records `agent_failed` (`retryable=True`) and marks the run `degraded` while allowing Investigation to proceed.

3. **Investigation Agent (`backend/app/agents/investigation_agent.py`)**
   - Reuses `groq_service`, `hindsight_service.enrich_memory_explainability`, and Phase 6.3 intelligence engines.
   - Enforces Groq per-minute burst rate limits (`RATELIMIT_INVESTIGATE`), generates ranked hypotheses, contradictions, confidence reasoning, and persists `Investigation`.

4. **Remediation Agent (`backend/app/agents/remediation_agent.py`)**
   - Prioritizes actions (`P1`/`P2`/`P3`) with expected impact and risk metadata.
   - Enforces `requires_approval: True` and `auto_executable: False` (never auto-executes commands).
   - Skips safely if `InvestigationAgent` did not produce hypotheses.

5. **Verification Agent (`backend/app/agents/verification_agent.py`)**
   - Audits engineer-submitted `Resolution` records and investigation feedback.
   - Highlights missing verification items and readiness for human approval.
   - Strictly enforces `auto_verified: False` and `human_verification_required: True`.

6. **Orchestrator Agent (`backend/app/agents/orchestrator.py`)**
   - Persists `AgentOrchestrationRun` (`running`, `completed`, `degraded`, `failed`).
   - Emits `agent_started`, `agent_completed`, `agent_skipped`, `agent_failed`, and `agent_handoff` events.
   - Blocks concurrent or recent unforced duplicate runs (`409 Conflict`) and supports retrying individual failed stages (`POST /api/incidents/<id>/orchestrations/<run_id>/agents/<agent_key>/retry`).
