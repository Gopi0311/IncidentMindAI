"""REST API routes for multi-agent orchestration, status inspection, and failed-agent retry."""

from flask import Blueprint, current_app, g, jsonify, request

from app.agents import (
    OrchestratorAgent,
    get_agent_catalog,
    get_orchestration_agent_output,
    get_orchestration_run,
    list_incident_orchestrations,
)
from app.extensions import limiter
from app.services.auth_service import require_organization, require_role
from app.utils.errors import ValidationError

agents_bp = Blueprint("agents", __name__)
_orchestrator = OrchestratorAgent()


@agents_bp.get("/agents/catalog")
@require_organization
def agent_catalog_route():
    """Return all specialized agents and their responsibilities."""
    return jsonify({"agents": get_agent_catalog()}), 200


@agents_bp.post("/incidents/<int:incident_id>/orchestrate")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_INVESTIGATE", "10 per minute"))
@require_organization
@require_role("admin", "engineer")
def start_orchestration_route(incident_id: int):
    """Run the coordinated multi-agent workflow for an incident."""
    use_memory = True
    force = False
    if request.data:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise ValidationError("Request body must be a valid JSON object when provided.")
        if "use_memory" in payload:
            if not isinstance(payload["use_memory"], bool):
                raise ValidationError("Field 'use_memory' must be a boolean.")
            use_memory = payload["use_memory"]
        if "force" in payload:
            if not isinstance(payload["force"], bool):
                raise ValidationError("Field 'force' must be a boolean.")
            force = payload["force"]

    triggered_by = getattr(g, "current_user_email", None) or "engineer"
    result = _orchestrator.start_orchestration(
        incident_id,
        use_memory=use_memory,
        force=force,
        triggered_by=triggered_by,
    )
    return jsonify(result), 202


@agents_bp.get("/incidents/<int:incident_id>/orchestrations")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def list_orchestrations_route(incident_id: int):
    """List multi-agent orchestration runs for an incident."""
    return jsonify(list_incident_orchestrations(incident_id)), 200


@agents_bp.get("/incidents/<int:incident_id>/orchestrations/<int:run_id>")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def get_orchestration_route(incident_id: int, run_id: int):
    """Retrieve full orchestration status, agent stage outputs, and handoffs."""
    return jsonify(get_orchestration_run(incident_id, run_id)), 200


@agents_bp.get(
    "/incidents/<int:incident_id>/orchestrations/<int:run_id>/agents/<string:agent_key>"
)
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def get_orchestration_agent_route(incident_id: int, run_id: int, agent_key: str):
    """Retrieve an individual specialized agent's output from an orchestration run."""
    return jsonify(
        get_orchestration_agent_output(incident_id, run_id, agent_key)
    ), 200


@agents_bp.post(
    "/incidents/<int:incident_id>/orchestrations/<int:run_id>/agents/<string:agent_key>/retry"
)
@limiter.limit(lambda: current_app.config.get("RATELIMIT_INVESTIGATE", "10 per minute"))
@require_organization
@require_role("admin", "engineer")
def retry_orchestration_agent_route(incident_id: int, run_id: int, agent_key: str):
    """Retry an eligible failed specialized agent within an existing orchestration run."""
    result = _orchestrator.retry_failed_agent(incident_id, run_id, agent_key)
    return jsonify(result), 202


@agents_bp.post("/incidents/<int:incident_id>/orchestrations/<int:run_id>/cancel")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def cancel_orchestration_route(incident_id: int, run_id: int):
    """Cooperatively cancel a queued or running orchestration run."""
    result = _orchestrator.cancel_orchestration(incident_id, run_id)
    return jsonify(result), 200
