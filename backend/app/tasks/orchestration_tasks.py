"""Celery tasks executing multi-agent orchestration and failed-stage retries."""

from __future__ import annotations

from celery.exceptions import SoftTimeLimitExceeded

from app.celery_app import celery_app
from app.extensions import db
from app.models import AgentOrchestrationRun
from app.models.incident import utc_now
from app.services import activity_service
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.sanitizer import redact_secrets


@celery_app.task(
    bind=True,
    name="incidentmind.orchestrate_incident",
    max_retries=2,
    default_retry_delay=5,
)
def run_orchestration_task(
    self,
    *,
    run_id: int,
    incident_id: int,
    organization_id: int,
    use_memory: bool = True,
    triggered_by: str = "engineer",
) -> dict:
    """Execute a queued multi-agent orchestration run inside the background worker."""
    from app.agents.orchestrator import OrchestratorAgent

    orchestrator = OrchestratorAgent()
    try:
        return orchestrator.execute_queued_run(
            run_id=run_id,
            incident_id=incident_id,
            organization_id=organization_id,
            use_memory=use_memory,
            triggered_by=triggered_by,
        )
    except SoftTimeLimitExceeded:
        _mark_run_timed_out(run_id=run_id, incident_id=incident_id, organization_id=organization_id)
        return {"run_id": run_id, "status": "failed", "reason": "soft_time_limit_exceeded"}
    except (NotFoundError, ValidationError, ConflictError) as exc:
        _mark_run_failed_terminal(
            run_id=run_id,
            incident_id=incident_id,
            organization_id=organization_id,
            message=redact_secrets(exc.message),
        )
        return {"run_id": run_id, "status": "failed", "reason": redact_secrets(exc.message)}
    except Exception as exc:
        if self.request.retries < self.max_retries and not getattr(
            celery_app.conf, "task_always_eager", False
        ):
            raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))
        _mark_run_failed_terminal(
            run_id=run_id,
            incident_id=incident_id,
            organization_id=organization_id,
            message="Background orchestration worker encountered an unexpected error.",
        )
        return {"run_id": run_id, "status": "failed", "reason": "worker_error"}


@celery_app.task(
    bind=True,
    name="incidentmind.retry_orchestration_agent",
    max_retries=2,
    default_retry_delay=5,
)
def retry_agent_task(
    self,
    *,
    run_id: int,
    incident_id: int,
    organization_id: int,
    agent_key: str,
) -> dict:
    """Execute a queued retry for an eligible failed agent inside the background worker."""
    from app.agents.orchestrator import OrchestratorAgent

    orchestrator = OrchestratorAgent()
    try:
        return orchestrator.execute_agent_retry(
            run_id=run_id,
            incident_id=incident_id,
            organization_id=organization_id,
            agent_key=agent_key,
        )
    except SoftTimeLimitExceeded:
        _mark_run_timed_out(run_id=run_id, incident_id=incident_id, organization_id=organization_id)
        return {"run_id": run_id, "status": "failed", "reason": "soft_time_limit_exceeded"}
    except (NotFoundError, ValidationError, ConflictError) as exc:
        _mark_run_failed_terminal(
            run_id=run_id,
            incident_id=incident_id,
            organization_id=organization_id,
            message=redact_secrets(exc.message),
        )
        return {"run_id": run_id, "status": "failed", "reason": redact_secrets(exc.message)}
    except Exception as exc:
        if self.request.retries < self.max_retries and not getattr(
            celery_app.conf, "task_always_eager", False
        ):
            raise self.retry(exc=exc, countdown=5 * (self.request.retries + 1))
        _mark_run_failed_terminal(
            run_id=run_id,
            incident_id=incident_id,
            organization_id=organization_id,
            message=f"Retry worker failed for agent '{agent_key}'.",
        )
        return {"run_id": run_id, "status": "failed", "reason": "retry_worker_error"}


def _mark_run_timed_out(*, run_id: int, incident_id: int, organization_id: int) -> None:
    run = AgentOrchestrationRun.query.filter_by(
        id=run_id, incident_id=incident_id, organization_id=organization_id
    ).first()
    if run is None or run.status == "cancelled":
        return
    msg = "Background orchestration timed out after exceeding the worker task soft time limit."
    run.status = "failed"
    run.current_stage = "failed"
    run.error_summary = msg
    run.completed_at = utc_now()
    if run.started_at is not None:
        started = run.started_at
        if started.tzinfo is None:
            from datetime import timezone

            started = started.replace(tzinfo=timezone.utc)
        run.total_duration_ms = max(0, int((run.completed_at - started).total_seconds() * 1000))
    db.session.commit()

    activity_service.record_activity_event(
        incident_id=incident_id,
        organization_id=organization_id,
        investigation_id=run.investigation_id,
        agent_name="orchestrator-agent",
        event_type="agent_failed",
        event_title="Orchestration timed out",
        description=msg,
        status="failed",
        metadata={"run_id": run_id, "reason": "soft_time_limit_exceeded"},
    )


def _mark_run_failed_terminal(
    *, run_id: int, incident_id: int, organization_id: int, message: str
) -> None:
    run = AgentOrchestrationRun.query.filter_by(
        id=run_id, incident_id=incident_id, organization_id=organization_id
    ).first()
    if run is None or run.status in ("completed", "partially_completed", "cancelled"):
        return
    safe_msg = redact_secrets(message)
    run.status = "failed"
    run.current_stage = "failed"
    run.error_summary = safe_msg
    run.completed_at = utc_now()
    db.session.commit()

    activity_service.record_activity_event(
        incident_id=incident_id,
        organization_id=organization_id,
        investigation_id=run.investigation_id,
        agent_name="orchestrator-agent",
        event_type="agent_failed",
        event_title="Orchestration worker failed",
        description=safe_msg,
        status="failed",
        metadata={"run_id": run_id},
    )
