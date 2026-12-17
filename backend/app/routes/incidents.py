"""REST API routes for managing technical incidents."""

from flask import Blueprint, current_app, g, jsonify, request

from app.extensions import limiter
from app.models import Incident
from app.services import (
    activity_service,
    incident_agent,
    incident_service,
    memory_intelligence_service,
)
from app.services.auth_service import require_organization, require_role
from app.utils.errors import ValidationError

incidents_bp = Blueprint("incidents", __name__)


def _parse_int_param(name: str, default: int) -> int:
    """Parse an integer query parameter or raise a clean ValidationError."""
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"Query parameter '{name}' must be an integer.") from exc


def _require_json_object() -> dict:
    """Parse the request JSON body as a dictionary or raise ValidationError."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")
    return payload


@incidents_bp.get("/incidents")
@require_organization
def list_incidents_route():
    """List incidents with optional filtering and pagination."""
    page = _parse_int_param("page", 1)
    per_page = _parse_int_param("per_page", 10)
    search = request.args.get("q") or request.args.get("search")
    service = request.args.get("service") or request.args.get("service_name")

    result = incident_service.list_incidents(
        status=request.args.get("status"),
        severity=request.args.get("severity"),
        service=service,
        search=search,
        page=page,
        per_page=per_page,
    )
    return jsonify(result), 200


@incidents_bp.post("/incidents")
@require_organization
@require_role("admin", "engineer")
def create_incident_route():
    """Create a new incident record."""
    payload = _require_json_object()
    incident = incident_service.create_incident(payload)
    return jsonify(incident.to_dict()), 201


@incidents_bp.get("/incidents/<int:incident_id>")
@require_organization
def get_incident_route(incident_id: int):
    """Retrieve a single incident along with its investigations, resolutions, and proactive patterns."""
    incident = incident_service.get_incident_by_id(incident_id)
    payload = incident.to_dict(include_relations=True)
    payload["proactive_pattern"] = memory_intelligence_service.detect_recurring_pattern(
        incident
    )
    return jsonify(payload), 200


@incidents_bp.patch("/incidents/<int:incident_id>")
@require_organization
@require_role("admin", "engineer")
def update_incident_route(incident_id: int):
    """Partially update an existing incident."""
    payload = _require_json_object()
    incident = incident_service.update_incident(incident_id, payload)
    return jsonify(incident.to_dict()), 200


@incidents_bp.delete("/incidents/<int:incident_id>")
@require_organization
@require_role("admin")
def delete_incident_route(incident_id: int):
    """Delete an incident (resolved incidents require ?force=true)."""
    force_raw = (request.args.get("force") or "").strip().lower()
    force = force_raw in {"true", "1", "yes"}
    result = incident_service.delete_incident(incident_id, force=force)
    return jsonify(result), 200


@incidents_bp.post("/incidents/<int:incident_id>/investigate")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_INVESTIGATE", "10 per minute"))
@require_organization
@require_role("admin", "engineer")
def investigate_incident_route(incident_id: int):
    """Run AI root-cause investigation using optional Hindsight recall and Groq analysis."""
    use_memory = True
    if request.data:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise ValidationError("Request body must be a valid JSON object when provided.")
        if "use_memory" in payload:
            raw_flag = payload["use_memory"]
            if not isinstance(raw_flag, bool):
                raise ValidationError("Field 'use_memory' must be a boolean.")
            use_memory = raw_flag

    result = incident_agent.investigate_incident(incident_id, use_memory=use_memory)
    return jsonify(result), 200


@incidents_bp.post("/incidents/<int:incident_id>/resolve")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def resolve_incident_route(incident_id: int):
    """Save an engineer-verified resolution and retain it in Hindsight Cloud."""
    payload = _require_json_object()
    result = incident_agent.resolve_incident(incident_id, payload)
    return jsonify(result), 200


@incidents_bp.post("/incidents/<int:incident_id>/investigations/<int:investigation_id>/feedback")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def submit_investigation_feedback_route(incident_id: int, investigation_id: int):
    """Record engineer feedback on AI hypotheses/recommendations without auto-retaining unverified AI text."""
    payload = _require_json_object()
    user_email = getattr(g, "current_user_email", None) or "engineer"
    result = incident_agent.submit_investigation_feedback(
        incident_id=incident_id,
        investigation_id=investigation_id,
        payload=payload,
        user_email=user_email,
    )
    return jsonify(result), 200


@incidents_bp.get("/incidents/<int:incident_id>/activity")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def get_incident_activity_route(incident_id: int):
    """Return paginated chronological agent activity events for an incident."""
    page = _parse_int_param("page", 1)
    per_page = _parse_int_param("per_page", 50)
    result = activity_service.list_incident_activity(
        incident_id=incident_id,
        page=page,
        per_page=per_page,
    )
    return jsonify(result), 200


@incidents_bp.get("/incidents/<int:incident_id>/investigations/<int:investigation_id>/activity")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def get_investigation_activity_route(incident_id: int, investigation_id: int):
    """Return paginated chronological agent activity events scoped to one investigation."""
    page = _parse_int_param("page", 1)
    per_page = _parse_int_param("per_page", 50)
    result = activity_service.list_incident_activity(
        incident_id=incident_id,
        investigation_id=investigation_id,
        page=page,
        per_page=per_page,
    )
    return jsonify(result), 200


@incidents_bp.post("/demo/scenario")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def run_demo_scenario_route():
    """Seed realistic historical incidents if missing and stage one open live incident."""
    from scripts.seed_demo import DEMO_TITLE_TAG, seed_realistic_demo

    org_id = g.current_organization_id
    seed_summary = None
    existing_seed_count = Incident.query.filter(
        Incident.organization_id == org_id,
        Incident.title.like(f"{DEMO_TITLE_TAG}%"),
    ).count()
    if existing_seed_count < 25:
        seed_summary = seed_realistic_demo(
            sync_hindsight=True, organization_id=org_id
        )

    live_title = "[LIVE DEMO] Checkout API PostgreSQL QueuePool exhaustion during 2am flash sale"
    open_demo = (
        Incident.query.filter(
            Incident.organization_id == org_id,
            Incident.title == live_title,
            Incident.status.in_(["open", "investigating"]),
        )
        .order_by(Incident.id.desc())
        .first()
    )
    created_live = False
    if open_demo is None:
        open_demo = incident_service.create_incident(
            {
                "title": live_title,
                "service_name": "checkout-api",
                "environment": "production",
                "severity": "critical",
                "category": "database",
                "status": "open",
                "symptoms": (
                    "2:04 AM alert: POST /v2/checkout/orders returning HTTP 500 with 30s timeouts. "
                    "Active Postgres QueuePool connections pinned at 30/30 with 68 queued requests."
                ),
                "error_logs": (
                    "2026-12-16T02:04:11Z ERROR [checkout-api] app.db.session: Timeout acquiring DB session\n"
                    "sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached, "
                    "connection timed out, timeout 30.00\n"
                    "METRICS error_rate_5xx=11.8% active_db_connections=30/30 p99_latency_ms=30410"
                ),
            }
        )
        created_live = True

    return (
        jsonify(
            {
                "incident": open_demo.to_dict(),
                "created_live_incident": created_live,
                "seed_summary": seed_summary,
            }
        ),
        200,
    )
