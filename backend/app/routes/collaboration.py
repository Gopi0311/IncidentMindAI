"""REST API routes for remediation approvals, comments, assignments, notifications, and audit history."""

from flask import Blueprint, current_app, g, jsonify, request

from app.extensions import limiter
from app.services import audit_service, collaboration_service
from app.services.auth_service import require_organization, require_role
from app.services.incident_service import get_incident_by_id
from app.utils.errors import ValidationError

collaboration_bp = Blueprint("collaboration", __name__)


def _parse_int_param(name: str, default: int) -> int:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"Query parameter '{name}' must be an integer.") from exc


def _require_json_object() -> dict:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")
    return payload


# ---------------------------------------------------------------------------
# Remediation Approval Routes
# ---------------------------------------------------------------------------


@collaboration_bp.get("/approvals")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def list_approvals_route():
    """List organization remediation approvals with optional status and incident filters."""
    page = _parse_int_param("page", 1)
    per_page = _parse_int_param("per_page", 25)
    raw_inc = request.args.get("incident_id")
    inc_id = _parse_int_param("incident_id", 0) if raw_inc else None
    result = collaboration_service.list_approvals(
        organization_id=g.current_organization_id,
        status=request.args.get("status"),
        incident_id=inc_id,
        page=page,
        per_page=per_page,
    )
    return jsonify(result), 200


@collaboration_bp.get("/incidents/<int:incident_id>/approvals")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def list_incident_approvals_route(incident_id: int):
    """List remediation approvals scoped to a single incident."""
    incident = get_incident_by_id(incident_id)
    page = _parse_int_param("page", 1)
    per_page = _parse_int_param("per_page", 25)
    result = collaboration_service.list_approvals(
        organization_id=incident.organization_id,
        status=request.args.get("status"),
        incident_id=incident.id,
        page=page,
        per_page=per_page,
    )
    return jsonify(result), 200


@collaboration_bp.post("/incidents/<int:incident_id>/approvals")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def request_remediation_approval_route(incident_id: int):
    """Submit a pending human approval request for an AI remediation recommendation."""
    payload = _require_json_object()
    approval = collaboration_service.request_remediation_approval(
        incident_id=incident_id,
        payload=payload,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
    )
    return jsonify({"approval": approval.to_dict()}), 201


@collaboration_bp.post("/approvals/<int:approval_id>/decision")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def decide_remediation_approval_route(approval_id: int):
    """Approve, reject, request changes on, or cancel a remediation approval request."""
    payload = _require_json_object()
    approval = collaboration_service.review_remediation_approval(
        approval_id=approval_id,
        organization_id=g.current_organization_id,
        payload=payload,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
    )
    return jsonify({"approval": approval.to_dict()}), 200


# ---------------------------------------------------------------------------
# Incident Collaboration Comment Routes
# ---------------------------------------------------------------------------


@collaboration_bp.get("/incidents/<int:incident_id>/comments")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def list_incident_comments_route(incident_id: int):
    """Return chronological discussion comments for an incident."""
    items = collaboration_service.list_incident_comments(incident_id)
    return jsonify({"incident_id": incident_id, "items": items}), 200


@collaboration_bp.post("/incidents/<int:incident_id>/comments")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def create_incident_comment_route(incident_id: int):
    """Add a sanitized discussion comment on an incident."""
    payload = _require_json_object()
    comment = collaboration_service.create_incident_comment(
        incident_id=incident_id,
        payload=payload,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
    )
    return jsonify({"comment": comment.to_dict()}), 201


@collaboration_bp.patch("/incidents/<int:incident_id>/comments/<int:comment_id>")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def update_incident_comment_route(incident_id: int, comment_id: int):
    """Edit own incident comment."""
    payload = _require_json_object()
    comment = collaboration_service.update_incident_comment(
        incident_id=incident_id,
        comment_id=comment_id,
        payload=payload,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
    )
    return jsonify({"comment": comment.to_dict()}), 200


@collaboration_bp.delete("/incidents/<int:incident_id>/comments/<int:comment_id>")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def delete_incident_comment_route(incident_id: int, comment_id: int):
    """Delete own incident comment or allow organization Admin moderation."""
    result = collaboration_service.delete_incident_comment(
        incident_id=incident_id,
        comment_id=comment_id,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
        actor_role=str(g.current_org_role),
    )
    return jsonify(result), 200


# ---------------------------------------------------------------------------
# Incident Assignment Routes
# ---------------------------------------------------------------------------


@collaboration_bp.get("/incidents/<int:incident_id>/assignee")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def get_incident_assignee_route(incident_id: int):
    """Return current incident assignee and assignment history."""
    return jsonify(collaboration_service.get_assignment_history(incident_id)), 200


@collaboration_bp.patch("/incidents/<int:incident_id>/assignee")
@collaboration_bp.put("/incidents/<int:incident_id>/assignee")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin", "engineer")
def assign_incident_route(incident_id: int):
    """Assign, reassign, or clear assignee using active organization memberships."""
    payload = _require_json_object()
    result = collaboration_service.assign_incident(
        incident_id=incident_id,
        payload=payload,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
    )
    return jsonify(result), 200


# ---------------------------------------------------------------------------
# Notification Routes
# ---------------------------------------------------------------------------


@collaboration_bp.get("/notifications")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def list_notifications_route():
    """Return notifications and unread count scoped to caller and active organization."""
    page = _parse_int_param("page", 1)
    per_page = _parse_int_param("per_page", 30)
    unread_only = (request.args.get("unread_only") or "").strip().lower() in {
        "1",
        "true",
        "yes",
    }
    result = collaboration_service.list_notifications(
        organization_id=g.current_organization_id,
        user_id=str(g.current_user_id),
        unread_only=unread_only,
        page=page,
        per_page=per_page,
    )
    return jsonify(result), 200


@collaboration_bp.post("/notifications/<int:notification_id>/read")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def mark_notification_read_route(notification_id: int):
    """Mark one organization-scoped notification belonging to caller as read."""
    notif = collaboration_service.mark_notification_read(
        notification_id=notification_id,
        organization_id=g.current_organization_id,
        user_id=str(g.current_user_id),
    )
    return jsonify({"notification": notif.to_dict()}), 200


@collaboration_bp.post("/notifications/read-all")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def mark_all_notifications_read_route():
    """Mark all unread notifications for caller in active organization as read."""
    result = collaboration_service.mark_all_notifications_read(
        organization_id=g.current_organization_id,
        user_id=str(g.current_user_id),
    )
    return jsonify(result), 200


# ---------------------------------------------------------------------------
# Append-Only Audit History Routes (Read-Only)
# ---------------------------------------------------------------------------


@collaboration_bp.get("/audit-logs")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_DEFAULT", "120 per minute"))
@require_organization
def list_audit_logs_route():
    """Return paginated append-only audit log entries for the active organization."""
    page = _parse_int_param("page", 1)
    per_page = _parse_int_param("per_page", 50)
    raw_inc = request.args.get("incident_id")
    inc_id = _parse_int_param("incident_id", 0) if raw_inc else None
    if inc_id is not None:
        get_incident_by_id(inc_id)
    result = audit_service.list_audit_logs(
        organization_id=g.current_organization_id,
        incident_id=inc_id,
        action_type=request.args.get("action_type"),
        page=page,
        per_page=per_page,
    )
    return jsonify(result), 200
