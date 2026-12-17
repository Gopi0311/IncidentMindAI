"""Orchestrator Agent coordinating specialized incident response agents asynchronously."""

from __future__ import annotations

from datetime import timedelta, timezone
import json
import time
from typing import Any
from flask import current_app

from app.agents.base_agent import (
    AgentExecutionResult,
    BaseAgent,
    SharedAgentContext,
    build_sanitized_incident_payload,
)
from app.agents.investigation_agent import InvestigationAgent
from app.agents.memory_agent import MemoryAgent
from app.agents.remediation_agent import RemediationAgent
from app.agents.triage_agent import TriageAgent
from app.agents.verification_agent import VerificationAgent
from app.celery_app import celery_app, verify_redis_broker_available
from app.extensions import db
from app.models import AgentOrchestrationRun, TelemetryEvent
from app.models.incident import utc_now
from app.services import activity_service
from app.services.incident_service import get_incident_by_id
from app.utils.errors import ConflictError, NotFoundError, ProviderUnavailableError, ValidationError
from app.utils.sanitizer import redact_secrets

AGENT_CLASSES: dict[str, type[BaseAgent]] = {
    "triage": TriageAgent,
    "memory": MemoryAgent,
    "investigation": InvestigationAgent,
    "remediation": RemediationAgent,
    "verification": VerificationAgent,
}

PIPELINE_ORDER: tuple[str, ...] = (
    "triage",
    "memory",
    "investigation",
    "remediation",
    "verification",
)

_AGENT_RESPONSIBILITIES: dict[str, list[str]] = {
    "triage": [
        "Analyze incoming symptoms, logs, and telemetry signals",
        "Verify severity/priority alignment and category classification",
        "Identify impacted service and environment scope",
    ],
    "memory": [
        "Query Hindsight Cloud for similar historical incidents",
        "Separate engineer-verified resolutions from unverified suggestions",
        "Handle Hindsight outages gracefully without blocking triage",
    ],
    "investigation": [
        "Synthesize ranked root-cause hypotheses with Groq LLM",
        "Correlate supporting and contradictory evidence signals",
        "Compute adaptive confidence reasoning and read-only validation steps",
    ],
    "remediation": [
        "Prioritize safe validation and mitigation steps with expected impact",
        "Flag risk tiers and historical verified precedents",
        "Require human engineer approval (never auto-executes commands)",
    ],
    "verification": [
        "Audit engineer-confirmed resolution evidence and feedback",
        "Surface missing verification artifacts before sign-off",
        "Recommend approval readiness without auto-verifying incidents",
    ],
}


def get_agent_catalog() -> list[dict[str, Any]]:
    """Return role metadata and responsibilities for every specialized platform agent."""
    items = [
        {
            "agent_key": "orchestrator",
            "agent_name": "orchestrator-agent",
            "role": "Orchestrator Agent",
            "stage_order": 0,
            "description": (
                "Coordinates agent execution order, manages scoped context handoffs, "
                "prevents duplicate runs, and executes safely via asynchronous Celery workers."
            ),
            "responsibilities": [
                "Coordinate Triage -> Memory -> Investigation -> Remediation -> Verification",
                "Enforce scoped context passing and record agent_handoff audit trails",
                "Prevent duplicate concurrent or redundant orchestration executions",
                "Support asynchronous worker retries, cancellation, and crash recovery",
            ],
        }
    ]
    for idx, key in enumerate(PIPELINE_ORDER, start=1):
        cls = AGENT_CLASSES[key]
        items.append(
            {
                "agent_key": cls.agent_key,
                "agent_name": cls.agent_name,
                "role": cls.role,
                "stage_order": idx,
                "description": cls.description,
                "responsibilities": _AGENT_RESPONSIBILITIES[key],
            }
        )
    return items


def _record_handoff(
    *,
    context: SharedAgentContext,
    from_agent: str,
    to_agent: str,
    reason: str,
    payload_keys: list[str],
    handoffs: list[dict[str, Any]],
) -> int:
    safe_reason = redact_secrets(reason)
    handoff_record = {
        "from_agent": from_agent,
        "to_agent": to_agent,
        "reason": safe_reason,
        "payload_keys": payload_keys,
        "timestamp": utc_now().isoformat(),
    }
    handoffs.append(handoff_record)
    ev = activity_service.record_activity_event(
        incident_id=context.incident_id,
        organization_id=context.incident_details.get("organization_id"),
        investigation_id=context.investigation_id,
        agent_name="orchestrator-agent",
        event_type="agent_handoff",
        event_title=f"Handoff: {from_agent} -> {to_agent}",
        description=safe_reason,
        status="success",
        metadata={
            "from_agent": from_agent,
            "to_agent": to_agent,
            "payload_keys": payload_keys,
        },
    )
    return ev.id


def _build_initial_context(incident, *, use_memory: bool) -> SharedAgentContext:
    telemetry_rows = (
        TelemetryEvent.query.filter_by(incident_id=incident.id)
        .order_by(TelemetryEvent.timestamp.desc())
        .limit(10)
        .all()
    )
    return SharedAgentContext(
        incident_id=incident.id,
        incident_key=incident.incident_key,
        incident_details=build_sanitized_incident_payload(incident),
        service_name=incident.service_name,
        environment=incident.environment,
        severity=incident.severity,
        use_memory=use_memory,
        telemetry_evidence=[row.to_dict() for row in telemetry_rows],
    )


def _derive_run_status(results: list[dict[str, Any]]) -> tuple[str, str | None]:
    by_key = {item["agent_key"]: item["status"] for item in results}
    failed_msgs = [
        f"{item.get('role', item['agent_key'])}: {item.get('error') or item.get('summary')}"
        for item in results
        if item.get("status") == "failed"
    ]
    error_summary = redact_secrets(" | ".join(failed_msgs))[:1000] if failed_msgs else None

    if by_key.get("investigation") == "failed" or by_key.get("triage") == "failed":
        return "failed", error_summary
    if failed_msgs:
        return "partially_completed", error_summary
    return "completed", None


def _duration_since(started_at) -> int:
    if started_at is None:
        return 0
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    return max(0, int((utc_now() - started_at).total_seconds() * 1000))


class OrchestratorAgent:
    """Coordinates specialized incident response agents and asynchronous Celery execution."""

    def start_orchestration(
        self,
        incident_id: int,
        *,
        use_memory: bool = True,
        force: bool = False,
        triggered_by: str = "engineer",
    ) -> dict[str, Any]:
        """Validate permissions/ownership, create a queued run, and enqueue background execution."""
        incident = get_incident_by_id(incident_id)
        if (
            not incident.title
            or len(incident.title.strip()) < 3
            or not incident.symptoms
            or len(incident.symptoms.strip()) < 5
        ):
            raise ValidationError(
                "Incident lacks sufficient title and symptoms for multi-agent orchestration."
            )

        active_running = AgentOrchestrationRun.query.filter(
            AgentOrchestrationRun.incident_id == incident.id,
            AgentOrchestrationRun.status.in_(["queued", "running"]),
        ).first()
        if active_running is not None:
            raise ConflictError(
                f"Orchestration run #{active_running.id} is already '{active_running.status}' for this incident."
            )

        if not force:
            dedupe_cutoff = utc_now() - timedelta(minutes=5)
            recent_dup = (
                AgentOrchestrationRun.query.filter(
                    AgentOrchestrationRun.incident_id == incident.id,
                    AgentOrchestrationRun.use_memory == use_memory,
                    AgentOrchestrationRun.status.in_(
                        ["completed", "partially_completed", "degraded"]
                    ),
                    AgentOrchestrationRun.created_at >= dedupe_cutoff,
                )
                .order_by(AgentOrchestrationRun.id.desc())
                .first()
            )
            if recent_dup is not None:
                raise ConflictError(
                    f"Duplicate orchestration prevented: run #{recent_dup.id} completed recently "
                    "for this incident. Pass force=true to start a new run or retry a failed agent."
                )

        context = _build_initial_context(incident, use_memory=use_memory)
        now = utc_now()
        run = AgentOrchestrationRun(
            organization_id=incident.organization_id,
            incident_id=incident.id,
            status="queued",
            current_stage="queued",
            use_memory=use_memory,
            triggered_by=redact_secrets(triggered_by).strip()[:120] or "engineer",
            queued_at=now,
            created_at=now,
            context_snapshot_json=json.dumps(context.to_sanitized_snapshot()),
        )
        db.session.add(run)
        db.session.commit()

        from app.tasks.orchestration_tasks import run_orchestration_task

        is_eager = bool(current_app.config.get("CELERY_TASK_ALWAYS_EAGER", False))
        broker_url = current_app.config.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")

        if not is_eager:
            try:
                verify_redis_broker_available(broker_url)
            except ProviderUnavailableError as exc:
                run.status = "failed"
                run.current_stage = "failed"
                run.error_summary = redact_secrets(exc.message)
                run.completed_at = utc_now()
                db.session.commit()
                raise

        try:
            async_result = run_orchestration_task.apply_async(
                kwargs={
                    "run_id": run.id,
                    "incident_id": incident.id,
                    "organization_id": incident.organization_id,
                    "use_memory": use_memory,
                    "triggered_by": run.triggered_by,
                }
            )
        except Exception as exc:
            run.status = "failed"
            run.current_stage = "failed"
            run.error_summary = "Failed to enqueue orchestration task onto Celery broker."
            run.completed_at = utc_now()
            db.session.commit()
            raise ProviderUnavailableError(
                "Background worker queue (Redis/Celery) could not accept the task. Verify Redis availability."
            ) from exc

        run_latest = db.session.get(AgentOrchestrationRun, run.id)
        if run_latest is not None:
            run = run_latest
        if getattr(async_result, "id", None) and not run.task_id:
            run.task_id = str(async_result.id)
            db.session.commit()

        run_dict = run.to_dict()
        return {
            "orchestration_run_id": run.id,
            "status": run.status,
            "queued_at": run_dict["queued_at"],
            "task_id": run.task_id,
            "orchestration": run_dict,
            "incident": incident.to_dict(),
            "investigation": (
                run.investigation.to_dict() if run.investigation is not None else None
            ),
        }

    def execute_queued_run(
        self,
        *,
        run_id: int,
        incident_id: int,
        organization_id: int | None,
        use_memory: bool = True,
        triggered_by: str = "engineer",
    ) -> dict[str, Any]:
        """Run or resume a queued/running orchestration workflow inside the background worker."""
        incident = get_incident_by_id(incident_id, organization_id=organization_id)
        run = AgentOrchestrationRun.query.filter_by(
            id=run_id, incident_id=incident.id, organization_id=organization_id
        ).first()
        if run is None:
            raise NotFoundError(
                f"Orchestration run {run_id} for incident {incident.id} was not found."
            )

        # Idempotency & terminal guards
        if run.status in ("completed", "partially_completed"):
            return {"run_id": run.id, "status": run.status, "idempotent_skip": True}
        if run.status == "cancelled":
            activity_service.record_activity_event(
                incident_id=incident.id,
                organization_id=organization_id,
                investigation_id=run.investigation_id,
                agent_name="orchestrator-agent",
                event_type="agent_skipped",
                event_title="Queued orchestration cancelled before execution",
                description="Worker observed cancelled status and skipped stage execution cleanly.",
                status="skipped",
                metadata={"run_id": run.id},
            )
            return {"run_id": run.id, "status": "cancelled", "idempotent_skip": True}

        run.status = "running"
        run.started_at = run.started_at or utc_now()
        run.error_summary = None
        db.session.commit()

        context = _build_initial_context(incident, use_memory=use_memory)
        existing_dict = run.to_dict()
        results_dicts: list[dict[str, Any]] = list(existing_dict["agents"])
        by_key: dict[str, dict[str, Any]] = {
            item["agent_key"]: item for item in results_dicts
        }
        handoffs: list[dict[str, Any]] = list(existing_dict["handoffs"])
        collected_event_ids: list[int] = []

        # Restore checkpoint outputs for crash-recovery idempotency
        snapshot = existing_dict.get("context_snapshot") or {}
        if isinstance(snapshot.get("triage_output"), dict):
            context.triage_output = snapshot["triage_output"]
        if run.investigation_id is not None and run.investigation is not None:
            inv_d = run.investigation.to_dict()
            context.investigation_id = run.investigation_id
            context.investigation_hypotheses = {
                "investigation_id": run.investigation_id,
                "model_used": inv_d["model_used"],
                "summary": inv_d["summary"],
                "root_causes": inv_d["root_causes"],
                "recommended_actions": inv_d["recommended_actions"],
                "hindsight_status": inv_d["hindsight_status"],
            }
        for k, entry in by_key.items():
            context.previous_agent_outputs[k] = entry.get("output") or {}

        previous_key = "incident"
        for agent_key in PIPELINE_ORDER:
            # Refresh status before each stage to honor cooperative cancellation
            db.session.expire(run)
            fresh_run = db.session.get(AgentOrchestrationRun, run.id)
            if fresh_run is None or fresh_run.status == "cancelled":
                return {"run_id": run_id, "status": "cancelled", "stopped_between_stages": True}

            existing_entry = by_key.get(agent_key)
            if existing_entry and existing_entry.get("status") == "completed":
                previous_key = agent_key
                continue

            run.current_stage = agent_key
            db.session.commit()

            scoped_keys = list(context.scoped_for(agent_key).keys())
            handoff_ev_id = _record_handoff(
                context=context,
                from_agent=previous_key,
                to_agent=agent_key,
                reason=f"Orchestrator handed scoped context to {AGENT_CLASSES[agent_key].role}.",
                payload_keys=scoped_keys,
                handoffs=handoffs,
            )
            collected_event_ids.append(handoff_ev_id)

            agent = AGENT_CLASSES[agent_key]()
            res: AgentExecutionResult = agent.run(context)
            collected_event_ids.extend(res.event_ids)
            by_key[agent_key] = res.to_dict()
            previous_key = agent_key

            ordered_results = [by_key[k] for k in PIPELINE_ORDER if k in by_key]
            run.investigation_id = context.investigation_id
            run.agent_results_json = json.dumps(ordered_results)
            run.handoffs_json = json.dumps(handoffs)
            run.context_snapshot_json = json.dumps(context.to_sanitized_snapshot())
            db.session.commit()

        if context.investigation_id is not None:
            activity_service.attach_investigation_to_events(
                collected_event_ids, context.investigation_id
            )

        ordered_final = [by_key[k] for k in PIPELINE_ORDER if k in by_key]
        final_status, err_summary = _derive_run_status(ordered_final)
        run.status = final_status
        run.current_stage = final_status
        run.error_summary = err_summary
        run.total_duration_ms = _duration_since(run.started_at)
        run.completed_at = utc_now()
        run.context_snapshot_json = json.dumps(context.to_sanitized_snapshot())
        db.session.commit()

        return {
            "orchestration_run_id": run.id,
            "status": run.status,
            "total_duration_ms": run.total_duration_ms,
        }

    def retry_failed_agent(
        self,
        incident_id: int,
        run_id: int,
        agent_key: str,
    ) -> dict[str, Any]:
        """Validate eligibility and queue asynchronous retry for a failed stage."""
        incident = get_incident_by_id(incident_id)
        if agent_key not in AGENT_CLASSES:
            raise ValidationError(
                f"Unknown agent '{agent_key}'. Valid agents: {', '.join(PIPELINE_ORDER)}."
            )

        run = AgentOrchestrationRun.query.filter_by(
            id=run_id, incident_id=incident.id, organization_id=incident.organization_id
        ).first()
        if run is None:
            raise NotFoundError(
                f"Orchestration run {run_id} for incident {incident.id} was not found."
            )

        if run.status in ("queued", "running"):
            raise ConflictError(
                f"Orchestration run #{run.id} is currently '{run.status}' and cannot be retried yet."
            )

        run_dict = run.to_dict()
        existing_agents: list[dict[str, Any]] = list(run_dict["agents"])
        by_key = {item["agent_key"]: item for item in existing_agents}
        target_entry = by_key.get(agent_key)
        if target_entry is None:
            raise ValidationError(f"Agent '{agent_key}' has not executed in run #{run.id}.")
        if target_entry.get("status") != "failed":
            raise ConflictError(
                f"Agent '{agent_key}' has status '{target_entry.get('status')}' and is not eligible for retry."
            )

        is_eager = bool(current_app.config.get("CELERY_TASK_ALWAYS_EAGER", False))
        broker_url = current_app.config.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
        if not is_eager:
            verify_redis_broker_available(broker_url)

        run.status = "queued"
        run.current_stage = agent_key
        run.error_summary = None
        db.session.commit()

        from app.tasks.orchestration_tasks import retry_agent_task

        try:
            async_result = retry_agent_task.apply_async(
                kwargs={
                    "run_id": run.id,
                    "incident_id": incident.id,
                    "organization_id": incident.organization_id,
                    "agent_key": agent_key,
                }
            )
        except Exception as exc:
            run.status = "failed"
            run.current_stage = "failed"
            run.error_summary = f"Failed to enqueue retry task for agent '{agent_key}'."
            db.session.commit()
            raise ProviderUnavailableError(
                "Background worker queue (Redis/Celery) could not accept the retry task."
            ) from exc

        run_latest = db.session.get(AgentOrchestrationRun, run.id)
        if run_latest is not None:
            run = run_latest
        if getattr(async_result, "id", None) and not run.task_id:
            run.task_id = str(async_result.id)
            db.session.commit()

        run_dict = run.to_dict()
        return {
            "orchestration_run_id": run.id,
            "status": run.status,
            "queued_at": run_dict["queued_at"],
            "retried_agent": agent_key,
            "task_id": run.task_id,
            "orchestration": run_dict,
            "investigation": (
                run.investigation.to_dict() if run.investigation is not None else None
            ),
        }

    def execute_agent_retry(
        self,
        *,
        run_id: int,
        incident_id: int,
        organization_id: int | None,
        agent_key: str,
    ) -> dict[str, Any]:
        """Execute retry for a failed agent stage inside the background worker."""
        incident = get_incident_by_id(incident_id, organization_id=organization_id)
        run = AgentOrchestrationRun.query.filter_by(
            id=run_id, incident_id=incident.id, organization_id=organization_id
        ).first()
        if run is None:
            raise NotFoundError(
                f"Orchestration run {run_id} for incident {incident.id} was not found."
            )
        if run.status == "cancelled":
            return {"run_id": run.id, "status": "cancelled", "idempotent_skip": True}

        run.status = "running"
        run.current_stage = agent_key
        run.started_at = run.started_at or utc_now()
        db.session.commit()

        run_dict = run.to_dict()
        existing_agents: list[dict[str, Any]] = list(run_dict["agents"])
        by_key = {item["agent_key"]: item for item in existing_agents}

        context = _build_initial_context(incident, use_memory=bool(run.use_memory))
        snapshot = run_dict["context_snapshot"]
        if isinstance(snapshot.get("triage_output"), dict):
            context.triage_output = snapshot["triage_output"]
        if run.investigation_id is not None and run.investigation is not None:
            inv_d = run.investigation.to_dict()
            context.investigation_id = run.investigation_id
            context.investigation_hypotheses = {
                "investigation_id": run.investigation_id,
                "model_used": inv_d["model_used"],
                "summary": inv_d["summary"],
                "root_causes": inv_d["root_causes"],
                "recommended_actions": inv_d["recommended_actions"],
                "hindsight_status": inv_d["hindsight_status"],
            }

        for item in existing_agents:
            context.previous_agent_outputs[item["agent_key"]] = item.get("output") or {}

        stages_to_run = [agent_key]
        if agent_key == "investigation":
            stages_to_run.extend(["remediation", "verification"])
        elif agent_key == "remediation":
            stages_to_run.append("verification")

        handoffs: list[dict[str, Any]] = list(run_dict["handoffs"])
        new_event_ids: list[int] = []

        for stage in stages_to_run:
            if stage != agent_key and by_key.get(stage, {}).get("status") == "completed":
                continue
            run.current_stage = stage
            db.session.commit()

            handoff_id = _record_handoff(
                context=context,
                from_agent="orchestrator",
                to_agent=stage,
                reason=f"Retry execution initiated for {AGENT_CLASSES[stage].role}.",
                payload_keys=list(context.scoped_for(stage).keys()),
                handoffs=handoffs,
            )
            new_event_ids.append(handoff_id)

            res = AGENT_CLASSES[stage]().run(context)
            new_event_ids.extend(res.event_ids)
            by_key[stage] = res.to_dict()

        updated_agents = [by_key[k] for k in PIPELINE_ORDER if k in by_key]
        if context.investigation_id is not None:
            activity_service.attach_investigation_to_events(
                new_event_ids, context.investigation_id
            )
            run.investigation_id = context.investigation_id

        final_status, err_summary = _derive_run_status(updated_agents)
        run.status = final_status
        run.current_stage = final_status
        run.error_summary = err_summary
        run.agent_results_json = json.dumps(updated_agents)
        run.handoffs_json = json.dumps(handoffs)
        run.context_snapshot_json = json.dumps(context.to_sanitized_snapshot())
        run.completed_at = utc_now()
        run.total_duration_ms = _duration_since(run.started_at)
        db.session.commit()

        return {
            "orchestration_run_id": run.id,
            "status": run.status,
            "retried_agent": agent_key,
        }

    def cancel_orchestration(self, incident_id: int, run_id: int) -> dict[str, Any]:
        """Safely cancel a queued or running orchestration run."""
        incident = get_incident_by_id(incident_id)
        run = AgentOrchestrationRun.query.filter_by(
            id=run_id, incident_id=incident.id, organization_id=incident.organization_id
        ).first()
        if run is None:
            raise NotFoundError(
                f"Orchestration run {run_id} for incident {incident.id} was not found."
            )
        if run.status not in ("queued", "running"):
            raise ConflictError(
                f"Orchestration run #{run.id} cannot be cancelled because its status is '{run.status}'."
            )

        run.status = "cancelled"
        run.current_stage = "cancelled"
        run.error_summary = "Orchestration cancelled by authorized engineer."
        run.completed_at = utc_now()
        run.total_duration_ms = _duration_since(run.started_at or run.queued_at)
        db.session.commit()

        if run.task_id and not bool(
            current_app.config.get("CELERY_TASK_ALWAYS_EAGER", False)
        ):
            try:
                celery_app.control.revoke(run.task_id, terminate=False)
            except Exception:
                pass

        activity_service.record_activity_event(
            incident_id=incident.id,
            organization_id=incident.organization_id,
            investigation_id=run.investigation_id,
            agent_name="orchestrator-agent",
            event_type="agent_skipped",
            event_title="Orchestration cancelled",
            description="Orchestration run cancelled cleanly by authorized user.",
            status="skipped",
            metadata={"run_id": run.id, "task_id": run.task_id},
        )

        return {
            "orchestration_run_id": run.id,
            "status": run.status,
            "orchestration": run.to_dict(),
        }


def list_incident_orchestrations(incident_id: int) -> dict[str, Any]:
    incident = get_incident_by_id(incident_id)
    run_q = AgentOrchestrationRun.query.filter_by(incident_id=incident.id)
    if incident.organization_id is not None:
        run_q = run_q.filter_by(organization_id=incident.organization_id)
    runs = (
        run_q.order_by(AgentOrchestrationRun.created_at.desc(), AgentOrchestrationRun.id.desc())
        .limit(20)
        .all()
    )
    return {
        "incident_id": incident.id,
        "incident_key": incident.incident_key,
        "runs": [r.to_dict() for r in runs],
    }


def get_orchestration_run(incident_id: int, run_id: int) -> dict[str, Any]:
    incident = get_incident_by_id(incident_id)
    run = AgentOrchestrationRun.query.filter_by(
        id=run_id, incident_id=incident.id
    ).first()
    if run is None:
        raise NotFoundError(
            f"Orchestration run {run_id} for incident {incident.id} was not found."
        )
    return {
        "orchestration": run.to_dict(),
        "incident": incident.to_dict(),
        "investigation": run.investigation.to_dict() if run.investigation else None,
    }


def get_orchestration_agent_output(
    incident_id: int, run_id: int, agent_key: str
) -> dict[str, Any]:
    if agent_key not in AGENT_CLASSES:
        raise ValidationError(
            f"Unknown agent '{agent_key}'. Valid agents: {', '.join(PIPELINE_ORDER)}."
        )
    data = get_orchestration_run(incident_id, run_id)
    agents = data["orchestration"]["agents"]
    matched = next((a for a in agents if a["agent_key"] == agent_key), None)
    if matched is None:
        raise NotFoundError(
            f"Agent '{agent_key}' output was not found in orchestration run {run_id}."
        )
    return {
        "incident_id": incident_id,
        "run_id": run_id,
        "orchestration_status": data["orchestration"]["status"],
        "agent": matched,
    }
