"""Triage Agent: classifies severity, category, affected scope, and priority rationale."""

from __future__ import annotations

import re
from typing import Any

from app.agents.base_agent import BaseAgent, SharedAgentContext

_SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}
_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("database", ("sql", "postgres", "pool", "deadlock", "query", "database", "db")),
    ("cache", ("redis", "cache", "eviction", "memcache")),
    (
        "network",
        ("502", "503", "504", "gateway", "timeout", "dns", "tls", "cert", "socket"),
    ),
    ("infrastructure", ("oom", "memory", "cpu", "disk", "pod", "k8s", "container")),
    ("application", ("exception", "traceback", "nullpointer", "500", "crash")),
)


class TriageAgent(BaseAgent):
    """Analyzes incident telemetry and symptoms to assign triage priority and affected scope."""

    agent_key = "triage"
    agent_name = "triage-agent"
    role = "Triage Agent"
    description = (
        "Analyzes incoming incident details and telemetry to determine severity, "
        "category, affected service/environment, and priority rationale."
    )

    def execute(
        self, scoped_input: dict[str, Any], context: SharedAgentContext
    ) -> tuple[dict[str, Any], str]:
        details = scoped_input["incident_details"]
        service_name = scoped_input["service_name"]
        environment = scoped_input["environment"]
        reported_severity = str(scoped_input.get("severity") or "medium").lower()
        telemetry = scoped_input.get("telemetry_evidence") or []

        combined_text = " ".join(
            [
                str(details.get("title") or ""),
                str(details.get("symptoms") or ""),
                str(details.get("error_logs") or ""),
                " ".join(str(t.get("error_message") or "") for t in telemetry),
            ]
        ).lower()

        # Assess category deterministically from text if generic, else preserve explicit category
        current_category = str(details.get("category") or "application").lower()
        recommended_category = current_category
        for cat, keywords in _CATEGORY_KEYWORDS:
            if any(re.search(rf"\b{re.escape(kw)}\b", combined_text) for kw in keywords):
                recommended_category = cat
                break

        reasons: list[str] = []
        assessed_severity = reported_severity

        if environment == "production":
            reasons.append("Impacts production environment.")
        else:
            reasons.append(f"Scoped to {environment} environment.")

        has_availability_signal = any(
            t.get("is_availability_failure") for t in telemetry
        ) or bool(
            re.search(
                r"\b(502|503|504|outage|down|connection refused|pool exhausted|oom)\b",
                combined_text,
            )
        )
        if has_availability_signal:
            reasons.append("Availability-degrading error signature detected in telemetry/logs.")
            if environment == "production" and _SEVERITY_RANK.get(assessed_severity, 2) < 3:
                assessed_severity = "high"

        crit_telemetry = sum(
            1 for t in telemetry if str(t.get("log_level")).lower() in {"critical", "fatal"}
        )
        if crit_telemetry > 0:
            reasons.append(f"{crit_telemetry} linked critical/fatal telemetry event(s).")

        if details.get("error_logs"):
            reasons.append("Raw diagnostic log telemetry available for downstream investigation.")
        else:
            reasons.append("No error log snippet supplied; triage relied on symptom summary.")

        if assessed_severity == reported_severity:
            reasons.append(f"Confirmed reported '{reported_severity}' priority level.")
        else:
            reasons.append(
                f"Escalated recommended triage priority from '{reported_severity}' to '{assessed_severity}'."
            )

        output = {
            "assessed_severity": assessed_severity,
            "reported_severity": reported_severity,
            "recommended_category": recommended_category,
            "affected_services": [service_name],
            "affected_environment": environment,
            "telemetry_signals_count": len(telemetry),
            "availability_impact_detected": has_availability_signal,
            "priority_rationale": " ".join(reasons),
        }
        context.triage_output = output
        summary = (
            f"Classified {service_name} ({environment}) as {assessed_severity.upper()} "
            f"[{recommended_category}]; {len(telemetry)} linked telemetry signal(s)."
        )
        return output, summary
