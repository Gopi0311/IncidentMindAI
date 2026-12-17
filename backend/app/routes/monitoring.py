"""REST API routes for live telemetry ingestion, anomaly monitoring, and detection configuration."""

from flask import Blueprint, current_app, g, jsonify, request

from app.extensions import limiter
from app.services import monitoring_service
from app.services.auth_service import require_organization, require_role
from app.utils.errors import ValidationError

monitoring_bp = Blueprint("monitoring", __name__)


def _require_json_object() -> dict:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")
    return payload


@monitoring_bp.post("/monitoring/telemetry")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_TELEMETRY", "60 per minute"))
@require_organization
@require_role("admin", "engineer")
def ingest_telemetry_route():
    """Ingest a telemetry event, evaluate detection rules, and optionally auto-create/investigate an incident."""
    payload = _require_json_object()
    result = monitoring_service.ingest_telemetry_event(payload)
    return jsonify(result), 201


@monitoring_bp.get("/monitoring/overview")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def monitoring_overview_route():
    """Return service health, recent telemetry, active alerts, anomalies, and auto-created incidents."""
    service = request.args.get("service")
    environment = request.args.get("environment")
    raw_limit = request.args.get("limit")
    limit = 30
    if raw_limit is not None and raw_limit != "":
        try:
            limit = int(raw_limit)
        except ValueError as exc:
            raise ValidationError("Query parameter 'limit' must be an integer.") from exc

    overview = monitoring_service.get_monitoring_overview(
        service=service,
        environment=environment,
        telemetry_limit=limit,
    )
    return jsonify(overview), 200


@monitoring_bp.get("/monitoring/config")
@require_organization
def get_monitoring_config_route():
    """Return persistent monitoring thresholds, scope, and automation toggles."""
    cfg = monitoring_service.get_or_create_monitoring_config()
    return jsonify(cfg.to_dict()), 200


@monitoring_bp.patch("/monitoring/config")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin")
def update_monitoring_config_route():
    """Update persistent monitoring thresholds, monitored scope, and automation toggles."""
    payload = _require_json_object()
    user_email = getattr(g, "current_user_email", None) or "engineer"
    updated = monitoring_service.update_monitoring_config(payload, updated_by=user_email)
    return jsonify(updated), 200


@monitoring_bp.patch("/monitoring/alerts/<int:anomaly_id>")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def update_anomaly_status_route(anomaly_id: int):
    """Acknowledge or resolve a detected anomaly alert manually."""
    payload = _require_json_object()
    raw_status = payload.get("status")
    updated = monitoring_service.update_anomaly_status(anomaly_id, raw_status)
    return jsonify(updated), 200
