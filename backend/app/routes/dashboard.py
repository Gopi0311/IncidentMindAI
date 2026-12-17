"""REST API route for live dashboard statistics."""

from flask import Blueprint, jsonify

from app.services import analytics_service
from app.services.auth_service import require_organization

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.get("/dashboard/stats")
@require_organization
def dashboard_stats_route():
    """Return real-time aggregated incident statistics from SQLite."""
    stats = analytics_service.get_dashboard_stats()
    return jsonify(stats), 200


@dashboard_bp.get("/dashboard/learning-curve")
@require_organization
def learning_curve_route():
    """Return chronological learning-curve trends and replay stages from SQL."""
    curve = analytics_service.get_learning_curve()
    return jsonify(curve), 200


@dashboard_bp.get("/dashboard/observability")
@require_organization
def observability_route():
    """Return real agent execution observability metrics from persisted activity events."""
    metrics = analytics_service.get_observability_metrics()
    return jsonify(metrics), 200
