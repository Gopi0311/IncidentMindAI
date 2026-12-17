"""Investigation Agent: runs Groq reasoning, evidence correlation, and adaptive confidence."""

from __future__ import annotations

from datetime import timedelta
import json
import re
import time
from typing import Any
from flask import current_app

from app.agents.base_agent import BaseAgent, SharedAgentContext
from app.extensions import db
from app.models import AgentActivityEvent, Investigation
from app.models.incident import utc_now
from app.services import groq_service, hindsight_service, incident_agent
from app.services.incident_service import get_incident_by_id
from app.utils.errors import RateLimitError


def _parse_rate_per_minute(raw_limit: str | None, fallback: int = 10) -> int:
    if not raw_limit:
        return fallback
    match = re.match(r"^\s*(\d+)\s+per\s+(minute|min|second|hour)", raw_limit, re.IGNORECASE)
    if not match:
        return fallback
    count = int(match.group(1))
    unit = match.group(2).lower()
    if unit == "hour":
        return max(1, count // 60)
    if unit == "second":
        return max(1, count * 60)
    return max(1, count)


class InvestigationAgent(BaseAgent):
    """Generates ranked root-cause hypotheses using Groq and Phase 6.3 intelligence engines."""

    agent_key = "investigation"
    agent_name = "investigation-agent"
    role = "Investigation Agent"
    description = (
        "Correlates current telemetry with separated historical memory via Groq LLM "
        "to produce ranked root-cause hypotheses, contradictions, and validation steps."
    )

    def execute(
        self, scoped_input: dict[str, Any], context: SharedAgentContext
    ) -> tuple[dict[str, Any], str]:
        if current_app.config.get("RATELIMIT_ENABLED", True):
            limit_str = current_app.config.get("RATELIMIT_INVESTIGATE", "10 per minute")
            max_per_min = _parse_rate_per_minute(limit_str, fallback=10)
            one_min_ago = utc_now() - timedelta(seconds=60)
            recent_groq = AgentActivityEvent.query.filter(
                AgentActivityEvent.agent_name.in_(
                    ["incident-response-agent", "investigation-agent"]
                ),
                AgentActivityEvent.event_type.in_(
                    ["groq_analysis_started", "agent_completed"]
                ),
                AgentActivityEvent.created_at >= one_min_ago,
            ).count()
            if recent_groq >= max_per_min:
                raise RateLimitError(
                    f"Groq rate limit protection active ({max_per_min} runs/min)."
                )

        incident = get_incident_by_id(context.incident_id)
        incident_data = dict(scoped_input["incident_details"])
        incident_data["severity"] = scoped_input.get("severity", incident_data["severity"])

        hist = scoped_input.get("historical_memory") or {}
        hindsight_status = str(hist.get("status") or ("skipped" if not context.use_memory else "unavailable"))
        raw_memories = hist.get("memories") or []
        structured_contexts = hist.get("structured_contexts") or []

        started_t = time.perf_counter()
        analysis, model_used = groq_service.analyze_incident(
            incident_data=incident_data,
            recalled_memories=structured_contexts or raw_memories,
            hindsight_status=hindsight_status,
        )

        enriched_memories = hindsight_service.enrich_memory_explainability(
            raw_memories,
            incident_data=incident_data,
            ai_result=analysis,
        )
        explainability_meta = incident_agent._build_investigation_meta(
            analysis=analysis,
            incident_data=incident_data,
            structured_contexts=structured_contexts,
            enriched_memories=enriched_memories,
            hindsight_status=hindsight_status,
        )
        latency_ms = int((time.perf_counter() - started_t) * 1000)

        investigation = Investigation(
            organization_id=incident.organization_id,
            incident_id=incident.id,
            model_used=model_used,
            summary=analysis["summary"],
            root_causes_json=json.dumps(analysis["root_causes"]),
            recommended_actions_json=json.dumps(analysis["recommended_actions"]),
            recalled_memories_json=json.dumps(enriched_memories),
            analysis_meta_json=json.dumps(explainability_meta),
            hindsight_status=hindsight_status,
            memory_enabled=context.use_memory,
            latency_ms=latency_ms,
        )
        if incident.status == "open":
            incident.status = "investigating"

        db.session.add(investigation)
        db.session.commit()

        context.investigation_id = investigation.id
        context.investigation_hypotheses = {
            "investigation_id": investigation.id,
            "model_used": model_used,
            "summary": analysis["summary"],
            "root_causes": analysis["root_causes"],
            "recommended_actions": analysis["recommended_actions"],
            "warnings": analysis.get("warnings", []),
            "confidence_assessment": explainability_meta.get("confidence_assessment"),
            "evidence_correlation": explainability_meta.get("evidence_correlation"),
            "missing_evidence": explainability_meta.get("missing_evidence", []),
            "hindsight_status": hindsight_status,
        }

        top_cause = analysis["root_causes"][0]
        output = {
            "investigation_id": investigation.id,
            "model_used": model_used,
            "summary": analysis["summary"],
            "hypotheses_count": len(analysis["root_causes"]),
            "top_hypothesis": {
                "cause": top_cause.get("cause"),
                "confidence": top_cause.get("confidence"),
                "confidence_reasoning": top_cause.get("confidence_reasoning"),
                "validation_steps": top_cause.get("validation_steps", [])[:4],
            },
            "confidence_assessment": explainability_meta.get("confidence_assessment"),
            "missing_evidence": explainability_meta.get("missing_evidence", []),
            "warnings": analysis.get("warnings", []),
        }
        summary = (
            f"Persisted investigation #{investigation.id} via {model_used} with "
            f"{len(analysis['root_causes'])} ranked hypothesis(es)."
        )
        return output, summary
