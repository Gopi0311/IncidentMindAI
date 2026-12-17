"""Investigation SQLAlchemy model storing AI diagnostic runs."""

import json

from app.extensions import db
from app.models.incident import _format_dt, utc_now


def _safe_json_loads(raw: str | None) -> list:
    """Parse a JSON string into a list, returning [] on empty or malformed input."""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _safe_json_dict(raw: str | None) -> dict:
    """Parse a JSON string into a dictionary, returning {} on empty or malformed input."""
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


class Investigation(db.Model):
    """Represents a structured AI investigation linked to an Incident."""

    __tablename__ = "investigations"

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
    model_used = db.Column(db.String(100), nullable=False)
    summary = db.Column(db.Text, nullable=False)
    root_causes_json = db.Column(db.Text, nullable=False, default="[]")
    recommended_actions_json = db.Column(db.Text, nullable=False, default="[]")
    recalled_memories_json = db.Column(db.Text, nullable=False, default="[]")
    analysis_meta_json = db.Column(db.Text, nullable=True)
    feedback_json = db.Column(db.Text, nullable=True)
    hindsight_status = db.Column(db.String(30), nullable=False, default="not_run")
    memory_enabled = db.Column(db.Boolean, nullable=False, default=True)
    latency_ms = db.Column(db.Integer, nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    incident = db.relationship("Incident", back_populates="investigations")

    def to_dict(self) -> dict:
        """Serialize Investigation to a JSON-compatible dictionary."""
        meta = _safe_json_dict(self.analysis_meta_json)
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "model_used": self.model_used,
            "summary": self.summary,
            "root_causes": _safe_json_loads(self.root_causes_json),
            "recommended_actions": _safe_json_loads(self.recommended_actions_json),
            "recalled_memories": _safe_json_loads(self.recalled_memories_json),
            "historical_comparison": meta.get("historical_comparison"),
            "why_recommended": meta.get("why_recommended"),
            "confidence_assessment": meta.get("confidence_assessment"),
            "evidence_correlation": meta.get("evidence_correlation"),
            "missing_evidence": meta.get("missing_evidence", []),
            "feedback": _safe_json_dict(self.feedback_json) or None,
            "root_causes_json": self.root_causes_json,
            "recommended_actions_json": self.recommended_actions_json,
            "recalled_memories_json": self.recalled_memories_json,
            "hindsight_status": self.hindsight_status,
            "memory_enabled": bool(self.memory_enabled),
            "latency_ms": self.latency_ms,
            "created_at": _format_dt(self.created_at),
        }
