"""SQLAlchemy model for multi-agent orchestration runs and stage handoffs."""

import json
from sqlalchemy import CheckConstraint, Index

from app.extensions import db
from app.models.incident import _format_dt, utc_now

ALLOWED_ORCHESTRATION_STATUSES = (
    "queued",
    "running",
    "completed",
    "partially_completed",
    "degraded",
    "failed",
    "cancelled",
)


def _safe_json(raw: str | None, fallback):
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


class AgentOrchestrationRun(db.Model):
    """Persists coordinated multi-agent execution state, context snapshot, and handoffs."""

    __tablename__ = "agent_orchestration_runs"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    investigation_id = db.Column(
        db.Integer,
        db.ForeignKey("investigations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = db.Column(db.String(25), nullable=False, default="queued", index=True)
    current_stage = db.Column(db.String(40), nullable=False, default="queued")
    task_id = db.Column(db.String(128), nullable=True, index=True)
    use_memory = db.Column(db.Boolean, nullable=False, default=True)
    triggered_by = db.Column(db.String(120), nullable=True)
    total_duration_ms = db.Column(db.Integer, nullable=True)
    error_summary = db.Column(db.Text, nullable=True)
    context_snapshot_json = db.Column(db.Text, nullable=False, default="{}")
    agent_results_json = db.Column(db.Text, nullable=False, default="[]")
    handoffs_json = db.Column(db.Text, nullable=False, default="[]")
    queued_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    started_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    incident = db.relationship("Incident", foreign_keys=[incident_id])
    investigation = db.relationship("Investigation", foreign_keys=[investigation_id])

    __table_args__ = (
        CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'partially_completed', 'degraded', 'failed', 'cancelled')",
            name="ck_orchestration_runs_status",
        ),
        Index(
            "ix_orchestration_incident_created",
            "incident_id",
            "created_at",
            "id",
        ),
    )

    def to_dict(self) -> dict:
        ctx = _safe_json(self.context_snapshot_json, {})
        agents = _safe_json(self.agent_results_json, [])
        handoffs = _safe_json(self.handoffs_json, [])
        return {
            "id": self.id,
            "orchestration_run_id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "investigation_id": self.investigation_id,
            "task_id": self.task_id,
            "status": self.status,
            "current_stage": self.current_stage,
            "use_memory": bool(self.use_memory),
            "triggered_by": self.triggered_by,
            "total_duration_ms": self.total_duration_ms,
            "error_summary": self.error_summary,
            "context_snapshot": ctx if isinstance(ctx, dict) else {},
            "agents": agents if isinstance(agents, list) else [],
            "handoffs": handoffs if isinstance(handoffs, list) else [],
            "queued_at": _format_dt(self.queued_at or self.created_at),
            "started_at": _format_dt(self.started_at),
            "created_at": _format_dt(self.created_at),
            "completed_at": _format_dt(self.completed_at),
        }
