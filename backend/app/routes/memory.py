"""Authenticated Memory Intelligence API endpoints."""

from flask import Blueprint, current_app, jsonify, request

from app.extensions import limiter
from app.services import memory_intelligence_service
from app.services.auth_service import require_organization
from app.utils.errors import ValidationError

memory_bp = Blueprint("memory", __name__)


@memory_bp.post("/memory/recall")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_MEMORY_RECALL", "20 per minute"))
@require_organization
def recall_memories():
    """Search Hindsight Cloud historical memories with natural language."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be valid JSON.")

    result = memory_intelligence_service.recall_similar_incidents_query(
        query=payload.get("query"),
        service_name=payload.get("service_name"),
        environment=payload.get("environment"),
    )
    return jsonify(result), 200


@memory_bp.route("/memory/search", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config.get("RATELIMIT_MEMORY_RECALL", "20 per minute"))
@require_organization
def search_memories_route():
    """Search Hindsight Cloud memory bank via GET query params or POST JSON body."""
    if request.method == "GET":
        query = request.args.get("q") or request.args.get("query")
        service_name = request.args.get("service") or request.args.get("service_name")
        environment = request.args.get("environment") or request.args.get("env")
    else:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise ValidationError("Request body must be valid JSON.")
        query = payload.get("query") or payload.get("q")
        service_name = payload.get("service_name") or payload.get("service")
        environment = payload.get("environment")

    result = memory_intelligence_service.recall_similar_incidents_query(
        query=query,
        service_name=service_name,
        environment=environment,
    )
    return jsonify(result), 200


@memory_bp.get("/memory/intelligence")
@require_organization
def get_memory_intelligence():
    """Return recurring root-cause groups, verified resolution comparisons, and runbook intelligence."""
    result = memory_intelligence_service.get_memory_intelligence_overview()
    return jsonify(result), 200
