"""Database models for live telemetry ingestion, anomaly detection, and monitoring config."""

from datetime import datetime, timezone
import json
from sqlalchemy import CheckConstraint, Index

from app.extensions import db
from app.models.incident import _format_dt, utc_now

ALLOWED_LOG_LEVELS = ("debug", "info", "warn", "error", "critical", "fatal")
ALLOWED_ANOMALY_STATUSES = ("active", "acknowledged", "resolved")
ALLOWED_ANOMALY_RULES = (
    "sudden_error_spike",
    "repeated_critical_errors",
    "service_availability_failure",
    "unusual_error_frequency",
)


def _safe_json_load(raw: str | None, fallback):
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


class MonitoringConfig(db.Model):
    """Persistent configuration governing telemetry monitoring and deterministic detection rules."""

    __tablename__ = "monitoring_configs"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    monitored_services_json = db.Column(db.Text, nullable=False, default="[]")
    monitored_environments_json = db.Column(
        db.Text, nullable=False, default='["production", "staging"]'
    )
    error_spike_threshold = db.Column(db.Integer, nullable=False, default=5)
    critical_repeat_threshold = db.Column(db.Integer, nullable=False, default=3)
    frequency_threshold = db.Column(db.Integer, nullable=False, default=8)
    detection_window_minutes = db.Column(db.Integer, nullable=False, default=15)
    auto_create_incident = db.Column(db.Boolean, nullable=False, default=True)
    auto_investigate = db.Column(db.Boolean, nullable=False, default=False)
    updated_by = db.Column(db.String(120), nullable=True)
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    def to_dict(self) -> dict:
        services = _safe_json_load(self.monitored_services_json, [])
        environments = _safe_json_load(
            self.monitored_environments_json, ["production", "staging"]
        )
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "monitored_services": services if isinstance(services, list) else [],
            "monitored_environments": (
                environments if isinstance(environments, list) else ["production", "staging"]
            ),
            "error_spike_threshold": int(self.error_spike_threshold),
            "critical_repeat_threshold": int(self.critical_repeat_threshold),
            "frequency_threshold": int(self.frequency_threshold),
            "detection_window_minutes": int(self.detection_window_minutes),
            "auto_create_incident": bool(self.auto_create_incident),
            "auto_investigate": bool(self.auto_investigate),
            "updated_by": self.updated_by,
            "updated_at": _format_dt(self.updated_at),
        }


class TelemetryEvent(db.Model):
    """Sanitized telemetry log event received from a monitored service."""

    __tablename__ = "telemetry_events"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    service_name = db.Column(db.String(100), nullable=False, index=True)
    environment = db.Column(db.String(50), nullable=False, index=True)
    timestamp = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)
    log_level = db.Column(db.String(20), nullable=False, index=True)
    error_message = db.Column(db.Text, nullable=False)
    source = db.Column(db.String(100), nullable=False)
    metadata_json = db.Column(db.Text, nullable=True, default="{}")
    is_availability_failure = db.Column(db.Boolean, nullable=False, default=False)
    fingerprint = db.Column(db.String(128), nullable=False, index=True)
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utc_now, index=True)

    __table_args__ = (
        CheckConstraint(
            "log_level IN ('debug', 'info', 'warn', 'error', 'critical', 'fatal')",
            name="ck_telemetry_events_log_level",
        ),
        Index(
            "ix_telemetry_service_env_ts",
            "service_name",
            "environment",
            "timestamp",
        ),
    )

    def to_dict(self) -> dict:
        meta = _safe_json_load(self.metadata_json, {})
        ts = self.timestamp
        if ts is not None and ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "service_name": self.service_name,
            "environment": self.environment,
            "timestamp": _format_dt(ts),
            "log_level": self.log_level,
            "error_message": self.error_message,
            "source": self.source,
            "metadata": meta if isinstance(meta, dict) else {},
            "is_availability_failure": bool(self.is_availability_failure),
            "fingerprint": self.fingerprint,
            "incident_id": self.incident_id,
            "created_at": _format_dt(self.created_at),
        }


class DetectedAnomaly(db.Model):
    """Persistent alert produced by deterministic anomaly detection rules."""

    __tablename__ = "detected_anomalies"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    rule_name = db.Column(db.String(60), nullable=False, index=True)
    severity = db.Column(db.String(20), nullable=False, index=True)
    service_name = db.Column(db.String(100), nullable=False, index=True)
    environment = db.Column(db.String(50), nullable=False)
    summary = db.Column(db.Text, nullable=False)
    fingerprint = db.Column(db.String(128), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="active", index=True)
    event_count = db.Column(db.Integer, nullable=False, default=1)
    window_minutes = db.Column(db.Integer, nullable=False, default=15)
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    auto_created_incident = db.Column(db.Boolean, nullable=False, default=False)
    auto_investigation_status = db.Column(db.String(40), nullable=False, default="disabled")
    auto_investigation_detail = db.Column(db.Text, nullable=True)
    telemetry_refs_json = db.Column(db.Text, nullable=False, default="[]")
    detected_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    incident = db.relationship("Incident", foreign_keys=[incident_id])

    __table_args__ = (
        CheckConstraint(
            "status IN ('active', 'acknowledged', 'resolved')",
            name="ck_detected_anomalies_status",
        ),
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low')",
            name="ck_detected_anomalies_severity",
        ),
        Index(
            "ix_detected_anomalies_scope_status",
            "service_name",
            "environment",
            "rule_name",
            "status",
        ),
    )

    def to_dict(self) -> dict:
        refs = _safe_json_load(self.telemetry_refs_json, [])
        inc_summary = None
        if self.incident is not None:
            latest_inv = self.incident.investigations[0] if self.incident.investigations else None
            inc_summary = {
                "id": self.incident.id,
                "incident_key": self.incident.incident_key,
                "title": self.incident.title,
                "status": self.incident.status,
                "severity": self.incident.severity,
                "latest_investigation_id": latest_inv.id if latest_inv else None,
                "investigations_count": len(self.incident.investigations),
                "hindsight_status": latest_inv.hindsight_status if latest_inv else None,
            }
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "rule_name": self.rule_name,
            "severity": self.severity,
            "service_name": self.service_name,
            "environment": self.environment,
            "summary": self.summary,
            "fingerprint": self.fingerprint,
            "status": self.status,
            "event_count": int(self.event_count),
            "window_minutes": int(self.window_minutes),
            "incident_id": self.incident_id,
            "incident": inc_summary,
            "auto_created_incident": bool(self.auto_created_incident),
            "auto_investigation_status": self.auto_investigation_status,
            "auto_investigation_detail": self.auto_investigation_detail,
            "telemetry_refs": refs if isinstance(refs, list) else [],
            "detected_at": _format_dt(self.detected_at),
            "updated_at": _format_dt(self.updated_at),
        }
