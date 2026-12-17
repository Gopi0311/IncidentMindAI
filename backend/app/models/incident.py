"""Incident SQLAlchemy model."""

from datetime import datetime, timezone
from sqlalchemy import CheckConstraint, Index

from app.extensions import db

ALLOWED_SEVERITIES = ("critical", "high", "medium", "low")
ALLOWED_STATUSES = ("open", "investigating", "resolved")
ALLOWED_ENVIRONMENTS = ("production", "staging", "development", "qa")


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


def _format_dt(value: datetime | None) -> str | None:
    """Serialize a datetime to ISO-8601 UTC string."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


class Incident(db.Model):
    """Represents a technical incident reported for investigation and resolution."""

    __tablename__ = "incidents"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    incident_key = db.Column(db.String(20), unique=True, nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    service_name = db.Column(db.String(100), nullable=False, index=True)
    environment = db.Column(db.String(50), nullable=False, default="production")
    severity = db.Column(db.String(20), nullable=False, index=True)
    category = db.Column(db.String(80), nullable=False, default="application")
    symptoms = db.Column(db.Text, nullable=False)
    error_logs = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="open", index=True)
    assigned_to_user_id = db.Column(db.String(128), nullable=True, index=True)
    assigned_to_email = db.Column(db.String(200), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    resolved_at = db.Column(db.DateTime(timezone=True), nullable=True)

    investigations = db.relationship(
        "Investigation",
        back_populates="incident",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Investigation.created_at.desc()",
    )
    resolutions = db.relationship(
        "Resolution",
        back_populates="incident",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Resolution.created_at.desc()",
    )
    activity_events = db.relationship(
        "AgentActivityEvent",
        back_populates="incident",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="AgentActivityEvent.created_at.asc(), AgentActivityEvent.id.asc()",
    )

    __table_args__ = (
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low')",
            name="ck_incidents_severity",
        ),
        CheckConstraint(
            "status IN ('open', 'investigating', 'resolved')",
            name="ck_incidents_status",
        ),
        Index("ix_incidents_status_severity", "status", "severity"),
        Index("ix_incidents_service_created", "service_name", "created_at"),
    )

    def resolution_time_minutes(self) -> float | None:
        """Compute resolution duration in minutes when resolved_at is present."""
        if self.created_at is None or self.resolved_at is None:
            return None
        created = (
            self.created_at
            if self.created_at.tzinfo is not None
            else self.created_at.replace(tzinfo=timezone.utc)
        )
        resolved = (
            self.resolved_at
            if self.resolved_at.tzinfo is not None
            else self.resolved_at.replace(tzinfo=timezone.utc)
        )
        minutes = (resolved - created).total_seconds() / 60.0
        return round(max(minutes, 0.0), 2)

    def to_dict(self, include_relations: bool = False) -> dict:
        """Serialize Incident to a JSON-compatible dictionary."""
        data = {
            "id": self.id,
            "organization_id": self.organization_id,
            "incident_key": self.incident_key,
            "title": self.title,
            "service_name": self.service_name,
            "environment": self.environment,
            "severity": self.severity,
            "category": self.category,
            "symptoms": self.symptoms,
            "error_logs": self.error_logs,
            "status": self.status,
            "assigned_to_user_id": self.assigned_to_user_id,
            "assigned_to_email": self.assigned_to_email,
            "created_at": _format_dt(self.created_at),
            "resolved_at": _format_dt(self.resolved_at),
            "resolution_time_minutes": self.resolution_time_minutes(),
        }
        if include_relations:
            data["investigations"] = [item.to_dict() for item in self.investigations]
            data["resolutions"] = [item.to_dict() for item in self.resolutions]
        return data
