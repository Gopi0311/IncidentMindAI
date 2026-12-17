"""Base multi-agent interfaces, scoped SharedAgentContext, and safe activity tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any

from app.services import activity_service
from app.services.activity_service import sanitize_event_metadata
from app.utils.errors import ApiError
from app.utils.sanitizer import redact_secrets, sanitize_log_snippet


@dataclass
class AgentExecutionResult:
    """Structured outcome returned by an individual specialized agent."""

    agent_key: str
    agent_name: str
    role: str
    status: str  # completed | skipped | failed
    duration_ms: int
    summary: str
    output: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    retryable: bool = False
    event_ids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent_key": self.agent_key,
            "agent_name": self.agent_name,
            "role": self.role,
            "status": self.status,
            "duration_ms": int(self.duration_ms),
            "summary": redact_secrets(self.summary),
            "output": sanitize_event_metadata(self.output),
            "error": redact_secrets(self.error) if self.error else None,
            "retryable": bool(self.retryable),
        }


@dataclass
class SharedAgentContext:
    """Structured shared state passed selectively across orchestrated specialized agents."""

    incident_id: int
    incident_key: str
    incident_details: dict[str, Any]
    service_name: str
    environment: str
    severity: str
    use_memory: bool = True
    telemetry_evidence: list[dict[str, Any]] = field(default_factory=list)
    historical_memory: dict[str, Any] = field(default_factory=dict)
    triage_output: dict[str, Any] = field(default_factory=dict)
    investigation_hypotheses: dict[str, Any] = field(default_factory=dict)
    remediation_recommendations: dict[str, Any] = field(default_factory=dict)
    verification_information: dict[str, Any] = field(default_factory=dict)
    previous_agent_outputs: dict[str, dict[str, Any]] = field(default_factory=dict)
    investigation_id: int | None = None

    def scoped_for(self, agent_key: str) -> dict[str, Any]:
        """Return only the context slice required by the target specialized agent."""
        if agent_key == "triage":
            return {
                "incident_id": self.incident_id,
                "incident_key": self.incident_key,
                "incident_details": self.incident_details,
                "service_name": self.service_name,
                "environment": self.environment,
                "severity": self.severity,
                "telemetry_evidence": self.telemetry_evidence[:10],
            }
        if agent_key == "memory":
            return {
                "incident_id": self.incident_id,
                "incident_key": self.incident_key,
                "incident_details": self.incident_details,
                "service_name": self.service_name,
                "environment": self.environment,
                "severity": self.triage_output.get("assessed_severity", self.severity),
                "category": self.triage_output.get(
                    "recommended_category", self.incident_details.get("category")
                ),
                "use_memory": self.use_memory,
                "triage_output": self.triage_output,
            }
        if agent_key == "investigation":
            return {
                "incident_id": self.incident_id,
                "incident_key": self.incident_key,
                "incident_details": self.incident_details,
                "service_name": self.service_name,
                "environment": self.environment,
                "severity": self.triage_output.get("assessed_severity", self.severity),
                "telemetry_evidence": self.telemetry_evidence[:10],
                "triage_output": self.triage_output,
                "historical_memory": self.historical_memory,
            }
        if agent_key == "remediation":
            return {
                "incident_id": self.incident_id,
                "incident_key": self.incident_key,
                "service_name": self.service_name,
                "environment": self.environment,
                "severity": self.severity,
                "triage_output": self.triage_output,
                "historical_memory": self.historical_memory,
                "investigation_hypotheses": self.investigation_hypotheses,
            }
        if agent_key == "verification":
            return {
                "incident_id": self.incident_id,
                "incident_key": self.incident_key,
                "service_name": self.service_name,
                "environment": self.environment,
                "investigation_id": self.investigation_id,
                "investigation_hypotheses": self.investigation_hypotheses,
                "remediation_recommendations": self.remediation_recommendations,
            }
        return {}

    def to_sanitized_snapshot(self) -> dict[str, Any]:
        """Produce a compact, secret-free snapshot suitable for DB persistence & UI inspection."""
        return sanitize_event_metadata(
            {
                "incident_key": self.incident_key,
                "service_name": self.service_name,
                "environment": self.environment,
                "severity": self.severity,
                "use_memory": self.use_memory,
                "telemetry_count": len(self.telemetry_evidence),
                "triage_output": self.triage_output,
                "historical_memory_summary": {
                    "status": self.historical_memory.get("status", "not_run"),
                    "recalled_count": len(self.historical_memory.get("memories") or []),
                    "verified_count": len(self.historical_memory.get("verified_fixes") or []),
                    "unverified_count": len(
                        self.historical_memory.get("unverified_suggestions") or []
                    ),
                },
                "investigation_id": self.investigation_id,
                "hypotheses_count": len(
                    self.investigation_hypotheses.get("root_causes") or []
                ),
                "remediation_count": len(
                    self.remediation_recommendations.get("prioritized_actions") or []
                ),
                "verification_ready_for_human_approval": self.verification_information.get(
                    "ready_for_human_approval", False
                ),
                "completed_agents": list(self.previous_agent_outputs.keys()),
            }
        )


def build_sanitized_incident_payload(incident) -> dict[str, Any]:
    """Normalize an Incident ORM row into sanitized data for agents."""
    return {
        "id": incident.id,
        "organization_id": incident.organization_id,
        "incident_key": incident.incident_key,
        "title": redact_secrets(incident.title),
        "service_name": redact_secrets(incident.service_name),
        "environment": incident.environment,
        "severity": incident.severity,
        "category": incident.category,
        "status": incident.status,
        "symptoms": redact_secrets(incident.symptoms),
        "error_logs": sanitize_log_snippet(incident.error_logs),
    }


class BaseAgent:
    """Common lifecycle wrapper for specialized agents with AgentActivityEvent emission."""

    agent_key: str = "base"
    agent_name: str = "base-agent"
    role: str = "Base Agent"
    description: str = ""

    def should_skip(self, context: SharedAgentContext) -> str | None:
        """Return a skip reason string if this agent should be skipped conditionally."""
        return None

    def execute(
        self, scoped_input: dict[str, Any], context: SharedAgentContext
    ) -> tuple[dict[str, Any], str]:
        """Run agent-specific logic and return (sanitized_output_dict, summary_string)."""
        raise NotImplementedError

    def run(self, context: SharedAgentContext) -> AgentExecutionResult:
        """Execute this agent with timing, sanitization, and activity event persistence."""
        scoped_input = context.scoped_for(self.agent_key)
        skip_reason = self.should_skip(context)
        if skip_reason is not None:
            safe_reason = redact_secrets(skip_reason)
            ev = activity_service.record_activity_event(
                incident_id=context.incident_id,
                investigation_id=context.investigation_id,
                agent_name=self.agent_name,
                event_type="agent_skipped",
                event_title=f"{self.role} skipped",
                description=safe_reason,
                status="skipped",
                duration_ms=0,
                metadata={"agent_key": self.agent_key, "reason": safe_reason},
            )
            result = AgentExecutionResult(
                agent_key=self.agent_key,
                agent_name=self.agent_name,
                role=self.role,
                status="skipped",
                duration_ms=0,
                summary=safe_reason,
                output={"skipped": True, "reason": safe_reason},
                retryable=False,
                event_ids=[ev.id],
            )
            context.previous_agent_outputs[self.agent_key] = result.output
            return result

        started_ev = activity_service.record_activity_event(
            incident_id=context.incident_id,
            investigation_id=context.investigation_id,
            agent_name=self.agent_name,
            event_type="agent_started",
            event_title=f"{self.role} started",
            description=f"{self.role} began processing scoped context for {context.incident_key}.",
            status="running",
            metadata={"agent_key": self.agent_key, "scoped_keys": list(scoped_input.keys())},
        )
        t0 = time.perf_counter()
        try:
            raw_output, summary = self.execute(scoped_input, context)
            duration_ms = int((time.perf_counter() - t0) * 1000)
            safe_output = sanitize_event_metadata(raw_output)
            safe_summary = redact_secrets(summary)
            activity_service.update_activity_event_status(
                started_ev.id, "success", duration_ms=duration_ms
            )
            done_ev = activity_service.record_activity_event(
                incident_id=context.incident_id,
                investigation_id=context.investigation_id,
                agent_name=self.agent_name,
                event_type="agent_completed",
                event_title=f"{self.role} completed",
                description=safe_summary,
                status="success",
                duration_ms=duration_ms,
                metadata={
                    "agent_key": self.agent_key,
                    "summary": safe_summary,
                    "output_keys": list(safe_output.keys())
                    if isinstance(safe_output, dict)
                    else [],
                },
            )
            result = AgentExecutionResult(
                agent_key=self.agent_key,
                agent_name=self.agent_name,
                role=self.role,
                status="completed",
                duration_ms=duration_ms,
                summary=safe_summary,
                output=safe_output if isinstance(safe_output, dict) else {},
                retryable=False,
                event_ids=[started_ev.id, done_ev.id],
            )
            context.previous_agent_outputs[self.agent_key] = result.output
            return result
        except Exception as exc:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            safe_err = (
                redact_secrets(exc.message)
                if isinstance(exc, ApiError)
                else f"{self.role} failed due to an internal error."
            )
            activity_service.update_activity_event_status(
                started_ev.id, "failed", duration_ms=duration_ms
            )
            fail_ev = activity_service.record_activity_event(
                incident_id=context.incident_id,
                investigation_id=context.investigation_id,
                agent_name=self.agent_name,
                event_type="agent_failed",
                event_title=f"{self.role} failed",
                description=safe_err,
                status="failed",
                duration_ms=duration_ms,
                metadata={"agent_key": self.agent_key, "error": safe_err},
            )
            return AgentExecutionResult(
                agent_key=self.agent_key,
                agent_name=self.agent_name,
                role=self.role,
                status="failed",
                duration_ms=duration_ms,
                summary=safe_err,
                output={},
                error=safe_err,
                retryable=True,
                event_ids=[started_ev.id, fail_ev.id],
            )
