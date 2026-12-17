"""Append-only organization-scoped governance audit logging service."""

from __future__ import annotations

import json
import math
from typing import Any

from app.extensions import db
from app.models.collaboration import AuditLogEntry
from app.services.activity_service import sanitize_event_metadata
from app.utils.errors import ValidationError
from app.utils.sanitizer import redact_secrets


def record_audit_event(
    *,
    organization_id: int | None,
    actor_user_id: str | None,
    actor_email: str | None = None,
    action_type: str,
    resource_type: str,
    resource_id: int | str | None = None,
    summary: str,
    incident_id: int | None = None,
    metadata: dict[str, Any] | None = None,
    commit: bool = True,
) -> AuditLogEntry | None:
    """Append an immutable audit log record without persisting secrets."""
    if organization_id is None:
        return None

    clean_summary = redact_secrets(summary).strip()[:300] or action_type
    safe_meta = sanitize_event_metadata(metadata or {})
    entry = AuditLogEntry(
        organization_id=organization_id,
        incident_id=incident_id,
        actor_user_id=(actor_user_id or "system")[:128],
        actor_email=redact_secrets(actor_email)[:200] if actor_email else None,
        action_type=action_type[:80],
        resource_type=resource_type[:60],
        resource_id=str(resource_id)[:60] if resource_id is not None else None,
        summary=clean_summary,
        metadata_json=json.dumps(safe_meta) if safe_meta else None,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()
    return entry


def list_audit_logs(
    *,
    organization_id: int,
    incident_id: int | None = None,
    action_type: str | None = None,
    page: int = 1,
    per_page: int = 50,
) -> dict[str, Any]:
    """Return paginated append-only audit log entries for the active organization."""
    if page < 1:
        raise ValidationError("Query parameter 'page' must be >= 1.")
    if per_page < 1 or per_page > 100:
        raise ValidationError("Query parameter 'per_page' must be between 1 and 100.")

    query = AuditLogEntry.query.filter_by(organization_id=organization_id)
    if incident_id is not None:
        query = query.filter_by(incident_id=incident_id)
    if action_type:
        query = query.filter_by(action_type=action_type.strip())

    total = query.count()
    pages = math.ceil(total / per_page) if total > 0 else 0
    items = (
        query.order_by(AuditLogEntry.created_at.desc(), AuditLogEntry.id.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    return {
        "organization_id": organization_id,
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
