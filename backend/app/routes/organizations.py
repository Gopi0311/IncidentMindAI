"""REST API routes for organizations, RBAC memberships, and safe legacy data assignment."""

from flask import Blueprint, current_app, g, jsonify, request

from app.extensions import db, limiter
from app.models import (
    ALLOWED_ORG_ROLES,
    ALLOWED_MEMBERSHIP_STATUSES,
    AgentActivityEvent,
    AgentOrchestrationRun,
    DetectedAnomaly,
    Incident,
    Investigation,
    MonitoringConfig,
    Organization,
    OrganizationMembership,
    Resolution,
    TelemetryEvent,
)
from app.models.organization import build_isolated_bank_id, build_org_slug
from app.services import audit_service
from app.services.auth_service import require_auth, require_organization, require_role
from app.utils.errors import ConflictError, NotFoundError, ValidationError
from app.utils.sanitizer import redact_secrets

organizations_bp = Blueprint("organizations", __name__)


def _require_json_object() -> dict:
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")
    return payload


def _generate_unique_slug(base_slug: str) -> str:
    candidate = base_slug
    suffix = 2
    while Organization.query.filter_by(slug=candidate).first() is not None:
        candidate = f"{base_slug[:40]}-{suffix}"
        suffix += 1
    return candidate


@organizations_bp.get("/organizations")
@require_auth
def list_my_organizations_route():
    """List organizations for which the signed-in user holds an active membership."""
    user_id = str(g.current_user_id)
    memberships = (
        OrganizationMembership.query.filter_by(user_id=user_id, status="active")
        .order_by(OrganizationMembership.organization_id.asc())
        .all()
    )
    items = [
        m.organization.to_dict(role=m.role)
        for m in memberships
        if m.organization is not None
    ]
    return jsonify({"organizations": items}), 200


@organizations_bp.post("/organizations")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_auth
def create_organization_route():
    """Create a new tenant organization with an isolated Hindsight bank and admin membership."""
    payload = _require_json_object()
    raw_name = payload.get("name")
    if not isinstance(raw_name, str) or len(raw_name.strip()) < 2 or len(raw_name.strip()) > 120:
        raise ValidationError("Field 'name' is required and must be 2 to 120 characters.")
    clean_name = redact_secrets(raw_name).strip()

    raw_slug = payload.get("slug")
    if raw_slug is not None:
        if not isinstance(raw_slug, str) or not raw_slug.strip():
            raise ValidationError("Field 'slug' must be a non-empty string when provided.")
        slug_base = build_org_slug(raw_slug)
        if Organization.query.filter_by(slug=slug_base).first() is not None:
            raise ConflictError(f"Organization slug '{slug_base}' is already in use.")
        slug = slug_base
    else:
        slug = _generate_unique_slug(build_org_slug(clean_name))

    user_id = str(g.current_user_id)
    user_email = getattr(g, "current_user_email", None)
    bank_id = build_isolated_bank_id(slug, seed=f"{user_id}:{clean_name}")

    org = Organization(
        name=clean_name,
        slug=slug,
        hindsight_bank_id=bank_id,
        created_by=user_id,
    )
    db.session.add(org)
    db.session.flush()

    membership = OrganizationMembership(
        user_id=user_id,
        user_email=user_email,
        organization_id=org.id,
        role="admin",
        status="active",
    )
    db.session.add(membership)
    db.session.commit()

    return jsonify({"organization": org.to_dict(role="admin"), "membership": membership.to_dict()}), 201


@organizations_bp.get("/organizations/<int:org_id>")
@require_organization
def get_organization_route(org_id: int):
    """Return active organization metadata and the caller's role."""
    org: Organization = g.current_organization
    return jsonify({"organization": org.to_dict(role=g.current_org_role)}), 200


@organizations_bp.patch("/organizations/<int:org_id>")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin")
def update_organization_route(org_id: int):
    """Update organization display settings and approval policies (Admin only)."""
    payload = _require_json_object()
    org: Organization = g.current_organization
    changed: list[str] = []

    if "name" in payload:
        raw_name = payload.get("name")
        if not isinstance(raw_name, str) or len(raw_name.strip()) < 2 or len(raw_name.strip()) > 120:
            raise ValidationError("Field 'name' must be 2 to 120 characters.")
        org.name = redact_secrets(raw_name).strip()
        changed.append("name")

    if "prevent_self_approval" in payload:
        raw_policy = payload.get("prevent_self_approval")
        if not isinstance(raw_policy, bool):
            raise ValidationError("Field 'prevent_self_approval' must be a boolean.")
        org.prevent_self_approval = raw_policy
        changed.append("prevent_self_approval")

    if not changed:
        raise ValidationError(
            "Provide at least one field to update ('name' or 'prevent_self_approval')."
        )

    audit_service.record_audit_event(
        organization_id=org.id,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
        action_type="organization_policy_updated",
        resource_type="organization",
        resource_id=org.id,
        summary=f"Updated organization settings ({', '.join(changed)}); prevent_self_approval={org.prevent_self_approval}.",
        metadata={"changed_fields": changed, "prevent_self_approval": bool(org.prevent_self_approval)},
        commit=False,
    )
    db.session.commit()
    return jsonify({"organization": org.to_dict(role=g.current_org_role)}), 200


@organizations_bp.get("/organizations/<int:org_id>/members")
@require_organization
def list_org_members_route(org_id: int):
    """List memberships inside the active organization."""
    memberships = (
        OrganizationMembership.query.filter_by(organization_id=org_id)
        .order_by(OrganizationMembership.created_at.asc(), OrganizationMembership.id.asc())
        .all()
    )
    return jsonify({"organization_id": org_id, "members": [m.to_dict() for m in memberships]}), 200


@organizations_bp.post("/organizations/<int:org_id>/members")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin")
def add_org_member_route(org_id: int):
    """Add a Supabase user ID to the organization with a validated RBAC role (Admin only)."""
    payload = _require_json_object()
    raw_uid = payload.get("user_id")
    if not isinstance(raw_uid, str) or len(raw_uid.strip()) < 2 or len(raw_uid.strip()) > 128:
        raise ValidationError("Field 'user_id' (Supabase user sub) is required.")
    user_id = raw_uid.strip()

    raw_email = payload.get("user_email")
    if raw_email is not None and not isinstance(raw_email, str):
        raise ValidationError("Field 'user_email' must be a string when provided.")
    clean_email = redact_secrets(raw_email).strip()[:200] if isinstance(raw_email, str) and raw_email.strip() else None

    raw_role = str(payload.get("role") or "viewer").strip().lower()
    if raw_role not in ALLOWED_ORG_ROLES:
        raise ValidationError(
            f"Invalid role '{raw_role}'. Allowed: {', '.join(ALLOWED_ORG_ROLES)}."
        )

    existing = OrganizationMembership.query.filter_by(
        user_id=user_id, organization_id=org_id
    ).first()
    if existing is not None:
        raise ConflictError("User already has a membership record in this organization.")

    member = OrganizationMembership(
        user_id=user_id,
        user_email=clean_email,
        organization_id=org_id,
        role=raw_role,
        status="active",
    )
    db.session.add(member)
    db.session.flush()
    audit_service.record_audit_event(
        organization_id=org_id,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
        action_type="membership_added",
        resource_type="organization_membership",
        resource_id=member.id,
        summary=f"Added member {clean_email or user_id} with role '{raw_role}'.",
        metadata={"target_user_id": user_id, "role": raw_role},
        commit=False,
    )
    db.session.commit()
    return jsonify({"membership": member.to_dict()}), 201


@organizations_bp.patch("/organizations/<int:org_id>/members/<int:membership_id>")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin")
def update_org_member_route(org_id: int, membership_id: int):
    """Update a member's RBAC role or active/suspended status (Admin only)."""
    member = OrganizationMembership.query.filter_by(
        id=membership_id, organization_id=org_id
    ).first()
    if member is None:
        raise NotFoundError(f"Membership {membership_id} in organization {org_id} was not found.")

    payload = _require_json_object()
    next_role = member.role
    next_status = member.status

    if "role" in payload:
        r = str(payload["role"]).strip().lower()
        if r not in ALLOWED_ORG_ROLES:
            raise ValidationError(f"Invalid role '{r}'. Allowed: {', '.join(ALLOWED_ORG_ROLES)}.")
        next_role = r

    if "status" in payload:
        s = str(payload["status"]).strip().lower()
        if s not in ALLOWED_MEMBERSHIP_STATUSES:
            raise ValidationError(
                f"Invalid status '{s}'. Allowed: {', '.join(ALLOWED_MEMBERSHIP_STATUSES)}."
            )
        next_status = s

    # Guard against demoting/suspending the sole remaining active admin
    if member.role == "admin" and member.status == "active" and (
        next_role != "admin" or next_status != "active"
    ):
        other_active_admins = OrganizationMembership.query.filter(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
            OrganizationMembership.id != member.id,
        ).count()
        if other_active_admins == 0:
            raise ConflictError(
                "Cannot demote or suspend the last active organization administrator."
            )

    member.role = next_role
    member.status = next_status
    audit_service.record_audit_event(
        organization_id=org_id,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
        action_type="membership_updated",
        resource_type="organization_membership",
        resource_id=member.id,
        summary=f"Updated member {member.user_email or member.user_id} to role='{next_role}', status='{next_status}'.",
        metadata={"target_user_id": member.user_id, "role": next_role, "status": next_status},
        commit=False,
    )
    db.session.commit()
    return jsonify({"membership": member.to_dict()}), 200


@organizations_bp.delete("/organizations/<int:org_id>/members/<int:membership_id>")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin")
def remove_org_member_route(org_id: int, membership_id: int):
    """Remove a membership from the organization (Admin only)."""
    member = OrganizationMembership.query.filter_by(
        id=membership_id, organization_id=org_id
    ).first()
    if member is None:
        raise NotFoundError(f"Membership {membership_id} in organization {org_id} was not found.")

    if member.role == "admin" and member.status == "active":
        other_active_admins = OrganizationMembership.query.filter(
            OrganizationMembership.organization_id == org_id,
            OrganizationMembership.role == "admin",
            OrganizationMembership.status == "active",
            OrganizationMembership.id != member.id,
        ).count()
        if other_active_admins == 0:
            raise ConflictError("Cannot remove the last active organization administrator.")

    target_label = member.user_email or member.user_id
    db.session.delete(member)
    audit_service.record_audit_event(
        organization_id=org_id,
        actor_user_id=str(g.current_user_id),
        actor_email=getattr(g, "current_user_email", None),
        action_type="membership_removed",
        resource_type="organization_membership",
        resource_id=membership_id,
        summary=f"Removed membership #{membership_id} ({target_label}) from organization.",
        metadata={"target_user_id": member.user_id},
        commit=False,
    )
    db.session.commit()
    return jsonify({"deleted": True, "id": membership_id}), 200


def _unassigned_counts() -> dict[str, int]:
    return {
        "incidents": Incident.query.filter(Incident.organization_id.is_(None)).count(),
        "investigations": Investigation.query.filter(Investigation.organization_id.is_(None)).count(),
        "resolutions": Resolution.query.filter(Resolution.organization_id.is_(None)).count(),
        "orchestration_runs": AgentOrchestrationRun.query.filter(
            AgentOrchestrationRun.organization_id.is_(None)
        ).count(),
        "activity_events": AgentActivityEvent.query.filter(
            AgentActivityEvent.organization_id.is_(None)
        ).count(),
        "monitoring_configs": MonitoringConfig.query.filter(
            MonitoringConfig.organization_id.is_(None)
        ).count(),
        "telemetry_events": TelemetryEvent.query.filter(
            TelemetryEvent.organization_id.is_(None)
        ).count(),
        "detected_anomalies": DetectedAnomaly.query.filter(
            DetectedAnomaly.organization_id.is_(None)
        ).count(),
    }


@organizations_bp.get("/organizations/<int:org_id>/legacy-unassigned")
@require_organization
@require_role("admin")
def inspect_unassigned_legacy_route(org_id: int):
    """Allow an authorized admin to inspect pre-migration unassigned (organization_id IS NULL) counts."""
    counts = _unassigned_counts()
    return (
        jsonify(
            {
                "organization_id": org_id,
                "unassigned_counts": counts,
                "total_unassigned": sum(counts.values()),
            }
        ),
        200,
    )


@organizations_bp.post("/organizations/<int:org_id>/migrate-unassigned")
@limiter.limit(lambda: current_app.config.get("RATELIMIT_RESOLVE", "20 per minute"))
@require_organization
@require_role("admin")
def assign_unassigned_legacy_route(org_id: int):
    """Explicitly assign pre-RBAC unassigned records (organization_id IS NULL) to this org (Admin only)."""
    models = (
        ("incidents", Incident),
        ("investigations", Investigation),
        ("resolutions", Resolution),
        ("orchestration_runs", AgentOrchestrationRun),
        ("activity_events", AgentActivityEvent),
        ("monitoring_configs", MonitoringConfig),
        ("telemetry_events", TelemetryEvent),
        ("detected_anomalies", DetectedAnomaly),
    )
    migrated: dict[str, int] = {}
    for label, model in models:
        updated = model.query.filter(model.organization_id.is_(None)).update(
            {"organization_id": org_id}, synchronize_session=False
        )
        migrated[label] = int(updated or 0)
    db.session.commit()

    return (
        jsonify(
            {
                "organization_id": org_id,
                "migrated_counts": migrated,
                "total_migrated": sum(migrated.values()),
            }
        ),
        200,
    )
