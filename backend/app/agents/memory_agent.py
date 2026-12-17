"""Memory Agent: retrieves Hindsight Cloud context and separates verified fixes from unverified suggestions."""

from __future__ import annotations

from typing import Any

from app.agents.base_agent import BaseAgent, SharedAgentContext
from app.services import hindsight_service
from app.utils.errors import ProviderUnavailableError


class MemoryAgent(BaseAgent):
    """Queries Hindsight Cloud and prepares verified vs unverified historical context."""

    agent_key = "memory"
    agent_name = "memory-agent"
    role = "Memory Agent"
    description = (
        "Retrieves similar historical incidents from Hindsight Cloud and separates "
        "engineer-verified fixes from unverified suggestions."
    )

    def should_skip(self, context: SharedAgentContext) -> str | None:
        if not context.use_memory:
            context.historical_memory = {
                "status": "skipped",
                "bank_id": None,
                "memories": [],
                "structured_contexts": [],
                "verified_fixes": [],
                "unverified_suggestions": [],
                "error": None,
            }
            return "Memory recall skipped because Memory: OFF baseline mode was requested."
        return None

    def execute(
        self, scoped_input: dict[str, Any], context: SharedAgentContext
    ) -> tuple[dict[str, Any], str]:
        details = dict(scoped_input["incident_details"])
        details["severity"] = scoped_input.get("severity", details.get("severity"))
        details["category"] = scoped_input.get("category", details.get("category"))

        recall_result = hindsight_service.recall_similar_incidents(
            details, organization_id=details.get("organization_id")
        )
        if recall_result.get("status") != "used":
            reason = recall_result.get("error") or "Hindsight Cloud unavailable."
            context.historical_memory = {
                "status": recall_result.get("status", "unavailable"),
                "bank_id": recall_result.get("bank_id"),
                "memories": [],
                "structured_contexts": [],
                "verified_fixes": [],
                "unverified_suggestions": [],
                "error": reason,
            }
            raise ProviderUnavailableError(
                f"Hindsight memory recall unavailable: {reason}"
            )

        memories = recall_result.get("memories") or []
        structured_contexts = (
            hindsight_service.build_structured_historical_context(
                memories, incident_data=details
            )
            if memories
            else []
        )

        verified_fixes: list[dict[str, Any]] = []
        unverified_suggestions: list[dict[str, Any]] = []
        for ctx in structured_contexts:
            entry = {
                "historical_incident_id": ctx.get("historical_incident_id"),
                "service_name": ctx.get("service_name"),
                "severity": ctx.get("severity"),
                "summary": ctx.get("historical_incident_summary"),
                "previous_root_cause": ctx.get("previous_root_cause"),
                "resolution_details": ctx.get("resolution_details"),
                "engineer_verification_status": ctx.get("engineer_verification_status"),
                "similarity_reasons": ctx.get("similarity_reasons") or [],
                "differences_from_current": ctx.get("differences_from_current") or [],
            }
            if ctx.get("engineer_verification_status") == "engineer_verified":
                verified_fixes.append(entry)
            else:
                unverified_suggestions.append(entry)

        context.historical_memory = {
            "status": "used",
            "bank_id": recall_result.get("bank_id"),
            "memories": memories,
            "structured_contexts": structured_contexts,
            "verified_fixes": verified_fixes,
            "unverified_suggestions": unverified_suggestions,
            "error": None,
        }

        output = {
            "hindsight_status": "used",
            "bank_id": recall_result.get("bank_id"),
            "recalled_count": len(memories),
            "verified_fixes_count": len(verified_fixes),
            "unverified_suggestions_count": len(unverified_suggestions),
            "verified_fixes": verified_fixes[:5],
            "unverified_suggestions": unverified_suggestions[:3],
        }
        summary = (
            f"Recalled {len(memories)} memory item(s): {len(verified_fixes)} engineer-verified "
            f"fix(es) and {len(unverified_suggestions)} unverified record(s)."
        )
        return output, summary
