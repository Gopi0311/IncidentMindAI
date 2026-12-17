"""Service layer for Incident CRUD, filtering, pagination, and validation."""

import math
import re
from flask import g, has_request_context
from sqlalchemy import or_

from app.extensions import db
from app.models import (
    ALLOWED_ENVIRONMENTS,
    ALLOWED_SEVERITIES,
    ALLOWED_STATUSES,
    Incident,
)
from app.models.incident import utc_now
from app.services.auth_service import (
    resolve_active_organization_id,
    verify_resource_ownership,
)
from app.utils.errors import ConflictError, NotFoundError, ValidationError

_KEY_PATTERN = re.compile(r"^INC-(\d+)$")


def _clean_required_str(
    data: dict, field: str, min_len: int = 1, max_len: int | None = None
) -> str:
    """Extract and validate a required non-empty string field."""
    value = data.get(field)
    if not isinstance(value, str):
        raise ValidationError(f"Field '{field}' is required and must be a string.")
    cleaned = value.strip()
    if len(cleaned) < min_len:
        raise ValidationError(
            f"Field '{field}' must be at least {min_len} character(s) long."
        )
    if max_len is not None and len(cleaned) > max_len:
        raise ValidationError(
            f"Field '{field}' must be at most {max_len} characters long."
        )
    return cleaned


def _clean_optional_str(
    data: dict,
    field: str,
    default: str | None = None,
    max_len: int | None = None,
    allow_empty_to_none: bool = False,
) -> str | None:
    """Extract and validate an optional string field."""
    if field not in data or data[field] is None:
        return default
    value = data[field]
    if not isinstance(value, str):
        raise ValidationError(f"Field '{field}' must be a string.")
    cleaned = value.strip()
    if not cleaned:
        return None if allow_empty_to_none else default
    if max_len is not None and len(cleaned) > max_len:
        raise ValidationError(
            f"Field '{field}' must be at most {max_len} characters long."
        )
    return cleaned


def _validate_choice(value: str, field: str, allowed: tuple[str, ...]) -> str:
    """Validate that a string value belongs to a permitted set."""
    normalized = value.strip().lower()
    if normalized not in allowed:
        raise ValidationError(
            f"Invalid '{field}' value '{value}'. Allowed values: {', '.join(allowed)}."
        )
    return normalized


def _generate_next_incident_key() -> str:
    """Generate the next sequential incident key (e.g. INC-0001)."""
    keys = db.session.query(Incident.incident_key).all()
    max_num = 0
    for (key,) in keys:
        match = _KEY_PATTERN.match(key or "")
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"INC-{max_num + 1:04d}"


def create_incident(payload: dict, *, organization_id: int | None = None) -> Incident:
    """Validate input and persist a new Incident record."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    title = _clean_required_str(payload, "title", min_len=3, max_len=200)
    service_name = _clean_required_str(payload, "service_name", min_len=2, max_len=100)
    symptoms = _clean_required_str(payload, "symptoms", min_len=5)

    severity_raw = _clean_required_str(payload, "severity", min_len=1, max_len=20)
    severity = _validate_choice(severity_raw, "severity", ALLOWED_SEVERITIES)

    env_raw = _clean_optional_str(payload, "environment", default="production", max_len=50)
    environment = _validate_choice(env_raw or "production", "environment", ALLOWED_ENVIRONMENTS)

    category = _clean_optional_str(
        payload, "category", default="application", max_len=80
    ) or "application"

    error_logs = _clean_optional_str(
        payload, "error_logs", default=None, allow_empty_to_none=True
    )

    status_raw = _clean_optional_str(payload, "status", default="open", max_len=20)
    status = _validate_choice(status_raw or "open", "status", ALLOWED_STATUSES)
    org_id = resolve_active_organization_id(organization_id)

    incident = Incident(
        organization_id=org_id,
        incident_key=_generate_next_incident_key(),
        title=title,
        service_name=service_name,
        environment=environment,
        severity=severity,
        category=category,
        symptoms=symptoms,
        error_logs=error_logs,
        status=status,
        resolved_at=utc_now() if status == "resolved" else None,
    )
    db.session.add(incident)
    db.session.commit()

    from app.services import activity_service, audit_service

    activity_service.record_activity_event(
        incident_id=incident.id,
        organization_id=incident.organization_id,
        event_type="incident_received",
        event_title="Incident received",
        description=f"Logged {incident.severity} incident for {incident.service_name} ({incident.environment}).",
        status="success",
        metadata={
            "incident_key": incident.incident_key,
            "service_name": incident.service_name,
            "environment": incident.environment,
            "severity": incident.severity,
            "category": incident.category,
        },
    )
    actor_uid = (
        str(getattr(g, "current_user_id", None) or "system")
        if has_request_context()
        else "system"
    )
    actor_email = (
        getattr(g, "current_user_email", None)
        if has_request_context()
        else None
    )
    audit_service.record_audit_event(
        organization_id=incident.organization_id,
        incident_id=incident.id,
        actor_user_id=actor_uid,
        actor_email=actor_email,
        action_type="incident_created",
        resource_type="incident",
        resource_id=incident.id,
        summary=f"Created incident {incident.incident_key} ({incident.severity} · {incident.service_name}).",
        metadata={
            "incident_key": incident.incident_key,
            "service_name": incident.service_name,
            "severity": incident.severity,
        },
    )
    return incident


def list_incidents(
    *,
    status: str | None = None,
    severity: str | None = None,
    service: str | None = None,
    search: str | None = None,
    page: int = 1,
    per_page: int = 10,
    organization_id: int | None = None,
) -> dict:
    """Return filtered, paginated incidents and pagination metadata."""
    if page < 1:
        raise ValidationError("Query parameter 'page' must be >= 1.")
    if per_page < 1 or per_page > 100:
        raise ValidationError("Query parameter 'per_page' must be between 1 and 100.")

    query = Incident.query
    org_id = resolve_active_organization_id(organization_id)
    if org_id is not None:
        query = query.filter(Incident.organization_id == org_id)

    if status:
        validated_status = _validate_choice(status, "status", ALLOWED_STATUSES)
        query = query.filter(Incident.status == validated_status)

    if severity:
        validated_severity = _validate_choice(severity, "severity", ALLOWED_SEVERITIES)
        query = query.filter(Incident.severity == validated_severity)

    if service and service.strip():
        service_term = f"%{service.strip()}%"
        query = query.filter(Incident.service_name.ilike(service_term))

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Incident.incident_key.ilike(term),
                Incident.title.ilike(term),
                Incident.service_name.ilike(term),
                Incident.category.ilike(term),
                Incident.symptoms.ilike(term),
                Incident.error_logs.ilike(term),
            )
        )

    total = query.count()
    pages = math.ceil(total / per_page) if total > 0 else 0
    items = (
        query.order_by(Incident.created_at.desc(), Incident.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    return {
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


def get_incident_by_id(
    incident_id: int, *, organization_id: int | None = None
) -> Incident:
    """Fetch a single Incident by primary key and verify organization ownership."""
    incident = db.session.get(Incident, incident_id)
    if incident is None:
        raise NotFoundError(f"Incident with id {incident_id} was not found.")
    verify_resource_ownership(
        incident, organization_id=organization_id, resource_label=f"Incident {incident_id}"
    )
    return incident


def update_incident(incident_id: int, payload: dict) -> Incident:
    """Validate partial update payload and update an existing Incident."""
    if not isinstance(payload, dict) or not payload:
        raise ValidationError("Request body must be a non-empty JSON object.")

    incident = get_incident_by_id(incident_id)

    updatable_fields = {
        "title",
        "service_name",
        "environment",
        "severity",
        "category",
        "symptoms",
        "error_logs",
        "status",
    }
    unknown_fields = set(payload.keys()) - updatable_fields
    if unknown_fields:
        raise ValidationError(
            f"Unsupported update field(s): {', '.join(sorted(unknown_fields))}."
        )

    if "title" in payload:
        incident.title = _clean_required_str(payload, "title", min_len=3, max_len=200)
    if "service_name" in payload:
        incident.service_name = _clean_required_str(
            payload, "service_name", min_len=2, max_len=100
        )
    if "environment" in payload:
        env_raw = _clean_required_str(payload, "environment", min_len=1, max_len=50)
        incident.environment = _validate_choice(
            env_raw, "environment", ALLOWED_ENVIRONMENTS
        )
    if "severity" in payload:
        sev_raw = _clean_required_str(payload, "severity", min_len=1, max_len=20)
        incident.severity = _validate_choice(sev_raw, "severity", ALLOWED_SEVERITIES)
    if "category" in payload:
        incident.category = _clean_required_str(
            payload, "category", min_len=1, max_len=80
        )
    if "symptoms" in payload:
        incident.symptoms = _clean_required_str(payload, "symptoms", min_len=5)
    if "error_logs" in payload:
        incident.error_logs = _clean_optional_str(
            payload, "error_logs", default=None, allow_empty_to_none=True
        )
    if "status" in payload:
        status_raw = _clean_required_str(payload, "status", min_len=1, max_len=20)
        new_status = _validate_choice(status_raw, "status", ALLOWED_STATUSES)
        if new_status == "resolved" and incident.resolved_at is None:
            incident.resolved_at = utc_now()
        elif new_status != "resolved":
            incident.resolved_at = None
        incident.status = new_status

    db.session.commit()
    return incident


def delete_incident(incident_id: int, force: bool = False) -> dict:
    """Delete an incident unless it is resolved and force is False."""
    incident = get_incident_by_id(incident_id)
    if incident.status == "resolved" and not force:
        raise ConflictError(
            "Resolved incidents are protected from accidental deletion. "
            "Pass '?force=true' to confirm permanent deletion."
        )

    deleted_summary = {
        "deleted": True,
        "id": incident.id,
        "incident_key": incident.incident_key,
    }
    db.session.delete(incident)
    db.session.commit()
    return deleted_summary
