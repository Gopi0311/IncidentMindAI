"""Services for human remediation approvals, comments, assignments, and in-app notifications."""

from __future__ import annotations

import math
from typing import Any

from flask import g

from app.extensions import db
from app.models import (
    ALLOWED_APPROVAL_STATUSES,
    AgentOrchestrationRun,
    InAppNotification,
    IncidentAssignmentHistory,
    IncidentComment,
    Organization,
    OrganizationMembership,
    RemediationApproval,
)
from app.models.incident import utc_now
from app.services import audit_service
from app.services.incident_service import get_incident_by_id
from app.utils.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.utils.sanitizer import redact_secrets, sanitize_user_comment

_DECISION_TO_NOTIFICATION = {
    "approved": ("approval_accepted", "Remediation recommendation approved"),
    "rejected": ("approval_rejected", "Remediation recommendation rejected"),
    "changes_requested": (
        "approval_changes_requested",
        "Changes requested on remediation recommendation",
    ),
}


def _active_org_member_ids(
    organization_id: int,
    *,
    roles: tuple[str, ...] | None = None,
    exclude_user_id: str | None = None,
) -> list[str]:
    query = OrganizationMembership.query.filter_by(
        organization_id=organization_id, status="active"
    )
    if roles:
        query = query.filter(OrganizationMembership.role.in_(list(roles)))
    members = query.all()
    recipients: list[str] = []
    for m in members:
        if exclude_user_id and m.user_id == exclude_user_id:
            continue
        if m.user_id not in recipients:
            recipients.append(m.user_id)
    return recipients


def emit_notifications(
    *,
    organization_id: int | None,
    notification_type: str,
    title: str,
    message: str,
    recipient_user_ids: list[str],
    incident_id: int | None = None,
    approval_id: int | None = None,
    commit: bool = True,
) -> list[InAppNotification]:
    """Create organization- and user-scoped in-app notifications."""
    if organization_id is None or not recipient_user_ids:
        return []

    seen: set[str] = set()
    created: list[InAppNotification] = []
    safe_title = redact_secrets(title).strip()[:200] or notification_type
    safe_msg = redact_secrets(message).strip()[:600] or safe_title

    for uid in recipient_user_ids:
        cleaned_uid = (uid or "").strip()
        if not cleaned_uid or cleaned_uid in seen:
            continue
        seen.add(cleaned_uid)
        notif = InAppNotification(
            organization_id=organization_id,
            recipient_user_id=cleaned_uid,
            incident_id=incident_id,
            approval_id=approval_id,
            notification_type=notification_type,
            title=safe_title,
            message=safe_msg,
            is_read=False,
        )
        db.session.add(notif)
        created.append(notif)

    if commit and created:
        db.session.commit()
    return created


# ---------------------------------------------------------------------------
# Remediation Approval Workflow
# ---------------------------------------------------------------------------


def request_remediation_approval(
    *,
    incident_id: int,
    payload: dict[str, Any],
    actor_user_id: str,
    actor_email: str | None,
) -> RemediationApproval:
    """Create a pending human approval request for an AI remediation suggestion."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    incident = get_incident_by_id(incident_id)
    org_id = incident.organization_id
    if org_id is None:
        raise ValidationError("Incident must belong to an organization to request approval.")

    raw_text = payload.get("recommendation_text") or payload.get("action")
    if not isinstance(raw_text, str) or len(raw_text.strip()) < 5:
        raise ValidationError(
            "Field 'recommendation_text' is required and must be at least 5 characters."
        )
    recommendation_text = redact_secrets(raw_text).strip()[:2000]

    raw_ref = payload.get("recommendation_ref") or "remediation-action"
    if not isinstance(raw_ref, str) or not raw_ref.strip():
        raise ValidationError("Field 'recommendation_ref' must be a non-empty string.")
    recommendation_ref = redact_secrets(raw_ref).strip()[:160]

    priority = str(payload.get("priority") or "P2 - Controlled Mitigation").strip()[:60]
    raw_impact = payload.get("expected_impact")
    expected_impact = (
        redact_secrets(str(raw_impact)).strip()[:1000]
        if raw_impact is not None and str(raw_impact).strip()
        else None
    )
    raw_risks = payload.get("potential_risks")
    potential_risks = (
        redact_secrets(str(raw_risks)).strip()[:1000]
        if raw_risks is not None and str(raw_risks).strip()
        else None
    )

    orch_run_id = payload.get("orchestration_run_id")
    if orch_run_id is not None:
        if not isinstance(orch_run_id, int) or isinstance(orch_run_id, bool):
            raise ValidationError("Field 'orchestration_run_id' must be an integer.")
        run = AgentOrchestrationRun.query.filter_by(
            id=orch_run_id, incident_id=incident.id, organization_id=org_id
        ).first()
        if run is None:
            raise NotFoundError(
                f"Orchestration run {orch_run_id} for incident {incident.id} was not found."
            )

    approval = RemediationApproval(
        organization_id=org_id,
        incident_id=incident.id,
        orchestration_run_id=orch_run_id,
        recommendation_ref=recommendation_ref,
        recommendation_text=recommendation_text,
        priority=priority,
        expected_impact=expected_impact,
        potential_risks=potential_risks,
        requested_by_user_id=actor_user_id,
        requested_by_email=actor_email,
        status="pending",
    )
    db.session.add(approval)
    db.session.flush()

    audit_service.record_audit_event(
        organization_id=org_id,
        incident_id=incident.id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action_type="approval_requested",
        resource_type="remediation_approval",
        resource_id=approval.id,
        summary=(
            f"Requested remediation approval on {incident.incident_key}: "
            f"{recommendation_text[:100]}"
        ),
        metadata={"priority": priority, "recommendation_ref": recommendation_ref},
        commit=False,
    )

    reviewers = _active_org_member_ids(
        org_id, roles=("admin", "engineer"), exclude_user_id=actor_user_id
    )
    org = db.session.get(Organization, org_id)
    if not reviewers and org is not None and not org.prevent_self_approval:
        reviewers = [actor_user_id]

    emit_notifications(
        organization_id=org_id,
        notification_type="approval_requested",
        title=f"Approval requested for {incident.incident_key}",
        message=f"{actor_email or actor_user_id} requested review ({priority}): {recommendation_text[:140]}",
        recipient_user_ids=reviewers,
        incident_id=incident.id,
        approval_id=approval.id,
        commit=False,
    )

    db.session.commit()
    return approval


def list_approvals(
    *,
    organization_id: int,
    status: str | None = None,
    incident_id: int | None = None,
    page: int = 1,
    per_page: int = 25,
) -> dict[str, Any]:
    """List remediation approvals scoped strictly to one organization."""
    if page < 1:
        raise ValidationError("Query parameter 'page' must be >= 1.")
    if per_page < 1 or per_page > 100:
        raise ValidationError("Query parameter 'per_page' must be between 1 and 100.")

    query = RemediationApproval.query.filter_by(organization_id=organization_id)
    if incident_id is not None:
        query = query.filter_by(incident_id=incident_id)
    if status and status.lower() != "all":
        normalized = status.strip().lower()
        if normalized not in ALLOWED_APPROVAL_STATUSES:
            raise ValidationError(
                f"Invalid approval status '{status}'. Allowed: {', '.join(ALLOWED_APPROVAL_STATUSES)}."
            )
        query = query.filter_by(status=normalized)

    total = query.count()
    pages = math.ceil(total / per_page) if total > 0 else 0
    items = (
        query.order_by(RemediationApproval.created_at.desc(), RemediationApproval.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    pending_count = RemediationApproval.query.filter_by(
        organization_id=organization_id, status="pending"
    ).count()

    return {
        "organization_id": organization_id,
        "pending_count": pending_count,
        "items": [item.to_dict() for item in items],
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "pages": pages,
            "has_next": page < pages,
            "has_prev": page > 1 and pages > 0,
        },
    }


def review_remediation_approval(
    *,
    approval_id: int,
    organization_id: int,
    payload: dict[str, Any],
    actor_user_id: str,
    actor_email: str | None,
) -> RemediationApproval:
    """Apply an authorized human decision (approve/reject/changes_requested/cancel) cleanly."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    approval = RemediationApproval.query.filter_by(
        id=approval_id, organization_id=organization_id
    ).first()
    if approval is None:
        raise NotFoundError(f"Remediation approval {approval_id} was not found.")

    raw_decision = payload.get("decision") or payload.get("status")
    if not isinstance(raw_decision, str) or not raw_decision.strip():
        raise ValidationError("Field 'decision' is required.")
    decision = raw_decision.strip().lower()
    if decision not in ("approved", "rejected", "changes_requested", "cancelled"):
        raise ValidationError(
            "Invalid decision. Allowed: approved, rejected, changes_requested, cancelled."
        )

    if approval.status in ("approved", "rejected", "cancelled"):
        raise ConflictError(
            f"Approval #{approval.id} is already in terminal state '{approval.status}'."
        )

    org = db.session.get(Organization, organization_id)
    if (
        decision in ("approved", "rejected", "changes_requested")
        and org is not None
        and org.prevent_self_approval
        and approval.requested_by_user_id == actor_user_id
    ):
        raise ForbiddenError(
            "Organization self-approval restriction prevents approving or reviewing your own remediation request."
        )

    raw_comments = payload.get("approval_comments") or payload.get("comments")
    if raw_comments is not None and not isinstance(raw_comments, str):
        raise ValidationError("Field 'approval_comments' must be a string.")
    clean_comments = (
        sanitize_user_comment(raw_comments, max_chars=2000)
        if isinstance(raw_comments, str) and raw_comments.strip()
        else None
    )
    if decision in ("rejected", "changes_requested") and not clean_comments:
        raise ValidationError(
            f"Field 'approval_comments' is required when marking an approval as '{decision}'."
        )

    approval.status = decision
    approval.reviewed_by_user_id = actor_user_id
    approval.reviewed_by_email = actor_email
    approval.approval_comments = clean_comments
    approval.reviewed_at = utc_now()

    inc = approval.incident
    inc_key = inc.incident_key if inc else f"INC-{approval.incident_id}"

    audit_service.record_audit_event(
        organization_id=organization_id,
        incident_id=approval.incident_id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action_type=f"approval_{decision}",
        resource_type="remediation_approval",
        resource_id=approval.id,
        summary=f"{actor_email or actor_user_id} marked approval #{approval.id} on {inc_key} as {decision}.",
        metadata={
            "decision": decision,
            "has_comments": bool(clean_comments),
            "requested_by_user_id": approval.requested_by_user_id,
        },
        commit=False,
    )

    if decision in _DECISION_TO_NOTIFICATION:
        notif_type, title_prefix = _DECISION_TO_NOTIFICATION[decision]
        recipients = [approval.requested_by_user_id]
        if inc and inc.assigned_to_user_id:
            recipients.append(inc.assigned_to_user_id)
        emit_notifications(
            organization_id=organization_id,
            notification_type=notif_type,
            title=f"{title_prefix} ({inc_key})",
            message=(
                f"{actor_email or actor_user_id} {decision.replace('_', ' ')} "
                f"remediation '{approval.recommendation_text[:100]}'"
                + (f": {clean_comments[:120]}" if clean_comments else "")
            ),
            recipient_user_ids=recipients,
            incident_id=approval.incident_id,
            approval_id=approval.id,
            commit=False,
        )

    db.session.commit()
    return approval


# ---------------------------------------------------------------------------
# Incident Collaboration Comments
# ---------------------------------------------------------------------------


def list_incident_comments(incident_id: int) -> list[dict[str, Any]]:
    """Return chronological discussion comments for an authorized incident."""
    incident = get_incident_by_id(incident_id)
    comments = (
        IncidentComment.query.filter_by(
            organization_id=incident.organization_id, incident_id=incident.id
        )
        .order_by(IncidentComment.created_at.asc(), IncidentComment.id.asc())
        .all()
    )
    return [c.to_dict() for c in comments]


def create_incident_comment(
    *,
    incident_id: int,
    payload: dict[str, Any],
    actor_user_id: str,
    actor_email: str | None,
) -> IncidentComment:
    """Create a sanitized discussion comment on an incident."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    incident = get_incident_by_id(incident_id)
    org_id = incident.organization_id
    if org_id is None:
        raise ValidationError("Incident must belong to an organization to comment.")

    raw_msg = payload.get("message")
    if not isinstance(raw_msg, str):
        raise ValidationError("Field 'message' is required and must be a string.")
    if len(raw_msg.strip()) > 2000:
        raise ValidationError("Comment message must be 2000 characters or fewer.")
    clean_msg = sanitize_user_comment(raw_msg, max_chars=2000)
    if not clean_msg:
        raise ValidationError("Comment message cannot be empty after sanitization.")

    comment = IncidentComment(
        organization_id=org_id,
        incident_id=incident.id,
        user_id=actor_user_id,
        user_email=actor_email,
        message=clean_msg,
    )
    db.session.add(comment)
    db.session.flush()

    audit_service.record_audit_event(
        organization_id=org_id,
        incident_id=incident.id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action_type="comment_created",
        resource_type="incident_comment",
        resource_id=comment.id,
        summary=f"{actor_email or actor_user_id} commented on {incident.incident_key}.",
        metadata={"comment_id": comment.id},
        commit=False,
    )

    recipients = _active_org_member_ids(org_id, exclude_user_id=actor_user_id)
    if incident.assigned_to_user_id and incident.assigned_to_user_id != actor_user_id:
        recipients.insert(0, incident.assigned_to_user_id)
    emit_notifications(
        organization_id=org_id,
        notification_type="incident_comment",
        title=f"New comment on {incident.incident_key}",
        message=f"{actor_email or actor_user_id}: {clean_msg[:150]}",
        recipient_user_ids=recipients,
        incident_id=incident.id,
        commit=False,
    )

    db.session.commit()
    return comment


def update_incident_comment(
    *,
    incident_id: int,
    comment_id: int,
    payload: dict[str, Any],
    actor_user_id: str,
    actor_email: str | None,
) -> IncidentComment:
    """Allow an engineer/admin to edit their own comment cleanly."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    incident = get_incident_by_id(incident_id)
    comment = IncidentComment.query.filter_by(
        id=comment_id, incident_id=incident.id, organization_id=incident.organization_id
    ).first()
    if comment is None:
        raise NotFoundError(f"Comment {comment_id} on incident {incident.id} was not found.")

    if comment.user_id != actor_user_id:
        raise ForbiddenError("You can only edit your own comments.")

    raw_msg = payload.get("message")
    if not isinstance(raw_msg, str):
        raise ValidationError("Field 'message' is required and must be a string.")
    if len(raw_msg.strip()) > 2000:
        raise ValidationError("Comment message must be 2000 characters or fewer.")
    clean_msg = sanitize_user_comment(raw_msg, max_chars=2000)
    if not clean_msg:
        raise ValidationError("Comment message cannot be empty after sanitization.")

    comment.message = clean_msg
    comment.updated_at = utc_now()

    audit_service.record_audit_event(
        organization_id=incident.organization_id,
        incident_id=incident.id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action_type="comment_edited",
        resource_type="incident_comment",
        resource_id=comment.id,
        summary=f"{actor_email or actor_user_id} edited comment #{comment.id} on {incident.incident_key}.",
        commit=False,
    )
    db.session.commit()
    return comment


def delete_incident_comment(
    *,
    incident_id: int,
    comment_id: int,
    actor_user_id: str,
    actor_email: str | None,
    actor_role: str,
) -> dict[str, Any]:
    """Delete an incident comment if caller is author or an organization Admin."""
    incident = get_incident_by_id(incident_id)
    comment = IncidentComment.query.filter_by(
        id=comment_id, incident_id=incident.id, organization_id=incident.organization_id
    ).first()
    if comment is None:
        raise NotFoundError(f"Comment {comment_id} on incident {incident.id} was not found.")

    is_author = comment.user_id == actor_user_id
    is_admin = actor_role == "admin"
    if not is_author and not is_admin:
        raise ForbiddenError(
            "Only the comment author or an organization administrator can delete this comment."
        )

    db.session.delete(comment)
    audit_service.record_audit_event(
        organization_id=incident.organization_id,
        incident_id=incident.id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action_type="comment_deleted",
        resource_type="incident_comment",
        resource_id=comment_id,
        summary=(
            f"Admin {actor_email or actor_user_id} moderated comment #{comment_id} on {incident.incident_key}."
            if is_admin and not is_author
            else f"{actor_email or actor_user_id} deleted comment #{comment_id} on {incident.incident_key}."
        ),
        metadata={"moderated_by_admin": bool(is_admin and not is_author)},
        commit=False,
    )
    db.session.commit()
    return {"deleted": True, "comment_id": comment_id}


# ---------------------------------------------------------------------------
# Incident Assignment & Assignment History
# ---------------------------------------------------------------------------


def assign_incident(
    *,
    incident_id: int,
    payload: dict[str, Any],
    actor_user_id: str,
    actor_email: str | None,
) -> dict[str, Any]:
    """Assign, reassign, or unassign an incident to a verified active organization member."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    incident = get_incident_by_id(incident_id)
    org_id = incident.organization_id
    if org_id is None:
        raise ValidationError("Incident must belong to an organization to assign.")

    raw_assignee = payload.get("assignee_user_id")
    if raw_assignee is not None and not isinstance(raw_assignee, str):
        raise ValidationError("Field 'assignee_user_id' must be a string or null.")
    target_uid = raw_assignee.strip() if isinstance(raw_assignee, str) and raw_assignee.strip() else None

    raw_reason = payload.get("reason")
    if raw_reason is not None and not isinstance(raw_reason, str):
        raise ValidationError("Field 'reason' must be a string.")
    reason = redact_secrets(raw_reason).strip()[:240] if isinstance(raw_reason, str) and raw_reason.strip() else None

    new_email: str | None = None
    if target_uid is not None:
        member = OrganizationMembership.query.filter_by(
            organization_id=org_id, user_id=target_uid, status="active"
        ).first()
        if member is None:
            raise ValidationError(
                "Invalid assignee: user is not an active member of this organization."
            )
        new_email = member.user_email

    prev_uid = incident.assigned_to_user_id
    prev_email = incident.assigned_to_email

    incident.assigned_to_user_id = target_uid
    incident.assigned_to_email = new_email

    history_entry = IncidentAssignmentHistory(
        organization_id=org_id,
        incident_id=incident.id,
        previous_assignee_user_id=prev_uid,
        previous_assignee_email=prev_email,
        new_assignee_user_id=target_uid,
        new_assignee_email=new_email,
        assigned_by_user_id=actor_user_id,
        assigned_by_email=actor_email,
        reason=reason,
    )
    db.session.add(history_entry)
    db.session.flush()

    action_type = "incident_assigned" if target_uid else "incident_unassigned"
    target_label = new_email or target_uid or "unassigned"
    audit_service.record_audit_event(
        organization_id=org_id,
        incident_id=incident.id,
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        action_type=action_type,
        resource_type="incident",
        resource_id=incident.id,
        summary=(
            f"{actor_email or actor_user_id} assigned {incident.incident_key} to {target_label}."
            if target_uid
            else f"{actor_email or actor_user_id} cleared assignee on {incident.incident_key}."
        ),
        metadata={
            "previous_assignee_user_id": prev_uid,
            "new_assignee_user_id": target_uid,
            "reason": reason,
        },
        commit=False,
    )

    if target_uid:
        emit_notifications(
            organization_id=org_id,
            notification_type="incident_assigned",
            title=f"Assigned to {incident.incident_key}: {incident.title[:80]}",
            message=(
                f"{actor_email or actor_user_id} assigned {incident.incident_key} "
                f"({incident.severity} · {incident.service_name}) to you."
                + (f" Note: {reason}" if reason else "")
            ),
            recipient_user_ids=[target_uid],
            incident_id=incident.id,
            commit=False,
        )

    db.session.commit()
    return {
        "incident": incident.to_dict(),
        "assignment": history_entry.to_dict(),
    }


def get_assignment_history(incident_id: int) -> dict[str, Any]:
    """Return current assignee and append-only assignment history for an authorized incident."""
    incident = get_incident_by_id(incident_id)
    rows = (
        IncidentAssignmentHistory.query.filter_by(
            organization_id=incident.organization_id, incident_id=incident.id
        )
        .order_by(IncidentAssignmentHistory.created_at.desc(), IncidentAssignmentHistory.id.desc())
        .all()
    )
    return {
        "incident_id": incident.id,
        "incident_key": incident.incident_key,
        "assigned_to_user_id": incident.assigned_to_user_id,
        "assigned_to_email": incident.assigned_to_email,
        "history": [row.to_dict() for row in rows],
    }


# ---------------------------------------------------------------------------
# In-App Notifications
# ---------------------------------------------------------------------------


def list_notifications(
    *,
    organization_id: int,
    user_id: str,
    unread_only: bool = False,
    page: int = 1,
    per_page: int = 30,
) -> dict[str, Any]:
    """Return organization- and user-scoped notifications plus unread counter."""
    if page < 1:
        raise ValidationError("Query parameter 'page' must be >= 1.")
    if per_page < 1 or per_page > 100:
        raise ValidationError("Query parameter 'per_page' must be between 1 and 100.")

    base_q = InAppNotification.query.filter_by(
        organization_id=organization_id, recipient_user_id=user_id
    )
    unread_count = base_q.filter_by(is_read=False).count()

    filtered = base_q.filter_by(is_read=False) if unread_only else base_q
    total = filtered.count()
    pages = math.ceil(total / per_page) if total > 0 else 0
    items = (
        filtered.order_by(
            InAppNotification.created_at.desc(), InAppNotification.id.desc()
        )
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    return {
        "organization_id": organization_id,
        "unread_count": unread_count,
        "items": [item.to_dict() for item in items],
        "pagination": {
            "page": page,
            "per_page": per_page,
            "total": total,
            "pages": pages,
            "has_next": page < pages,
            "has_prev": page > 1 and pages > 0,
        },
    }


def mark_notification_read(
    *, notification_id: int, organization_id: int, user_id: str
) -> InAppNotification:
    """Mark a single notification as read if owned by user & active org."""
    notif = InAppNotification.query.filter_by(
        id=notification_id, organization_id=organization_id, recipient_user_id=user_id
    ).first()
    if notif is None:
        raise NotFoundError(f"Notification {notification_id} was not found.")
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = utc_now()
        db.session.commit()
    return notif


def mark_all_notifications_read(*, organization_id: int, user_id: str) -> dict[str, Any]:
    """Mark all unread notifications for caller in active organization as read."""
    now = utc_now()
    unread = InAppNotification.query.filter_by(
        organization_id=organization_id, recipient_user_id=user_id, is_read=False
    ).all()
    for notif in unread:
        notif.is_read = True
        notif.read_at = now
    if unread:
        db.session.commit()
    return {"marked_read": len(unread)}
