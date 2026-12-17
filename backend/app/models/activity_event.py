"""AgentActivityEvent SQLAlchemy model for persistent agent execution observability."""

import json
from sqlalchemy import CheckConstraint, Index

from app.extensions import db
from app.models.incident import _format_dt, utc_now

ALLOWED_EVENT_STATUSES = ("success", "running", "skipped", "failed")

ALLOWED_EVENT_TYPES = (
    "incident_received",
    "input_sanitized",
    "memory_recall_started",
    "memory_recall_completed",
    "memory_ranking_completed",
    "evidence_correlation_completed",
    "groq_analysis_started",
    "groq_analysis_completed",
    "recommendation_generated",
    "engineer_feedback_received",
    "resolution_verified",
    "memory_retained",
    "investigation_failed",
    "agent_started",
    "agent_completed",
    "agent_skipped",
    "agent_failed",
    "agent_handoff",
)


def _safe_json_obj(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


class AgentActivityEvent(db.Model):
    """Represents a persistent stage event in the Incident Response Agent lifecycle."""

    __tablename__ = "agent_activity_events"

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
    agent_name = db.Column(
        db.String(80), nullable=False, default="incident-response-agent"
    )
    event_type = db.Column(db.String(60), nullable=False, index=True)
    event_title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="success", index=True)
    duration_ms = db.Column(db.Integer, nullable=True)
    metadata_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    incident = db.relationship("Incident", back_populates="activity_events")

    __table_args__ = (
        CheckConstraint(
            "status IN ('success', 'running', 'skipped', 'failed')",
            name="ck_agent_activity_events_status",
        ),
        Index(
            "ix_activity_incident_created",
            "incident_id",
            "created_at",
            "id",
        ),
    )

    def to_dict(self) -> dict:
        """Serialize AgentActivityEvent cleanly without exposing internal secrets."""
        return {
            "id": self.id,
            "event_id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "investigation_id": self.investigation_id,
            "agent_name": self.agent_name,
            "event_type": self.event_type,
            "event_title": self.event_title,
            "description": self.description,
            "status": self.status,
            "duration_ms": self.duration_ms,
            "metadata": _safe_json_obj(self.metadata_json),
            "timestamp": _format_dt(self.created_at),
            "created_at": _format_dt(self.created_at),
        }
