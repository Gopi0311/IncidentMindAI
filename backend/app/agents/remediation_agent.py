"""Remediation Agent: prioritizes human-approved actions with risk and expected impact."""

from __future__ import annotations

from typing import Any

from app.agents.base_agent import BaseAgent, SharedAgentContext

_RISK_ORDER = {"low": 1, "medium": 2, "high": 3}
_IMPACT_BY_RISK = {
    "low": "Safe diagnostic or non-disruptive mitigation with minimal blast radius.",
    "medium": "Targeted configuration or capacity adjustment; monitor error rate closely.",
    "high": "Service-affecting change (restart/rollback/failover); verify maintenance safety first.",
}


class RemediationAgent(BaseAgent):
    """Prioritizes advisory remediation steps without ever executing production commands."""

    agent_key = "remediation"
    agent_name = "remediation-agent"
    role = "Remediation Agent"
    description = (
        "Prioritizes recommended remediation steps with expected impact, risk level, "
        "and verified historical precedent; never auto-executes destructive actions."
    )

    def should_skip(self, context: SharedAgentContext) -> str | None:
        if not context.investigation_hypotheses.get("root_causes"):
            context.remediation_recommendations = {
                "prioritized_actions": [],
                "advisory_only": True,
                "auto_executable": False,
            }
            return "Skipped Remediation Agent because Investigation Agent produced no hypotheses."
        return None

    def execute(
        self, scoped_input: dict[str, Any], context: SharedAgentContext
    ) -> tuple[dict[str, Any], str]:
        inv = scoped_input.get("investigation_hypotheses") or {}
        hist = scoped_input.get("historical_memory") or {}
        raw_actions = inv.get("recommended_actions") or []
        verified_fixes = hist.get("verified_fixes") or []

        sorted_actions = sorted(
            raw_actions,
            key=lambda item: _RISK_ORDER.get(str(item.get("risk", "medium")).lower(), 2),
        )

        prioritized: list[dict[str, Any]] = []
        for idx, action in enumerate(sorted_actions, start=1):
            risk = str(action.get("risk", "medium")).lower()
            if risk not in _RISK_ORDER:
                risk = "medium"
            tier = (
                "P1 - Safe Validation First"
                if risk == "low"
                else ("P2 - Controlled Mitigation" if risk == "medium" else "P3 - High-Risk Change")
            )
            prioritized.append(
                {
                    "priority_rank": idx,
                    "priority_tier": tier,
                    "action": action.get("action"),
                    "reason": action.get("reason"),
                    "risk": risk,
                    "expected_impact": _IMPACT_BY_RISK[risk],
                    "potential_risks": (
                        "Requires SRE approval and rollback plan before execution."
                        if risk == "high"
                        else "Monitor service latency/error metrics after applying."
                    ),
                    "requires_approval": True,
                    "auto_executable": False,
                }
            )

        historical_precedents = [
            {
                "incident_id": vf.get("historical_incident_id"),
                "verified_fix": vf.get("resolution_details"),
                "root_cause": vf.get("previous_root_cause"),
            }
            for vf in verified_fixes[:3]
        ]

        output = {
            "prioritized_actions": prioritized,
            "verified_historical_precedents": historical_precedents,
            "advisory_only": True,
            "auto_executable": False,
            "requires_human_approval": True,
        }
        context.remediation_recommendations = output
        summary = (
            f"Prioritized {len(prioritized)} advisory action(s) requiring engineer approval "
            f"(referenced {len(historical_precedents)} verified precedent(s))."
        )
        return output, summary
