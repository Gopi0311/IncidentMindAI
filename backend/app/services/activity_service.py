"""Service layer for recording, sanitizing, and querying persistent agent activity events."""

import json
import math
import re

from app.extensions import db
from app.models import (
    ALLOWED_EVENT_STATUSES,
    ALLOWED_EVENT_TYPES,
    AgentActivityEvent,
    Incident,
    Investigation,
)
from app.services.auth_service import resolve_active_organization_id
from app.services.incident_service import get_incident_by_id
from app.utils.errors import NotFoundError, ValidationError
from app.utils.sanitizer import redact_secrets

_SENSITIVE_KEY_RE = re.compile(
    r"(api[_-]?key|secret|password|passwd|pwd|token|jwt|auth|credential|dsn|private[_-]?key|service[_-]?role)",
    re.IGNORECASE,
)


def sanitize_event_metadata(value: object) -> object:
    """Recursively strip sensitive keys and redact credential strings in metadata."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_secrets(value)[:500]
    if isinstance(value, dict):
        sanitized: dict[str, object] = {}
        for k, v in value.items():
            key_str = str(k)
            if _SENSITIVE_KEY_RE.search(key_str):
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = sanitize_event_metadata(v)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [sanitize_event_metadata(item) for item in value[:25]]
    return redact_secrets(str(value))[:500]


def record_activity_event(
    *,
    incident_id: int,
    organization_id: int | None = None,
    event_type: str,
    event_title: str,
    description: str,
    status: str = "success",
    investigation_id: int | None = None,
    agent_name: str = "incident-response-agent",
    duration_ms: int | None = None,
    metadata: dict | None = None,
    commit: bool = True,
) -> AgentActivityEvent:
    """Validate, sanitize, and persist an AgentActivityEvent row."""
    if event_type not in ALLOWED_EVENT_TYPES:
        raise ValidationError(f"Unsupported activity event type '{event_type}'.")
    if status not in ALLOWED_EVENT_STATUSES:
        raise ValidationError(f"Unsupported activity event status '{status}'.")

    org_id = resolve_active_organization_id(organization_id)
    if org_id is None:
        inc = db.session.get(Incident, incident_id)
        if inc is not None:
            org_id = inc.organization_id

    safe_title = redact_secrets(event_title).strip()[:200]
    safe_desc = redact_secrets(description).strip()[:2000]
    safe_meta = sanitize_event_metadata(metadata or {})

    event = AgentActivityEvent(
        organization_id=org_id,
        incident_id=incident_id,
        investigation_id=investigation_id,
        agent_name=agent_name.strip()[:80] or "incident-response-agent",
        event_type=event_type,
        event_title=safe_title,
        description=safe_desc,
        status=status,
        duration_ms=int(duration_ms) if duration_ms is not None else None,
        metadata_json=json.dumps(safe_meta),
    )
    db.session.add(event)
    if commit:
        db.session.commit()
    return event


def attach_investigation_to_events(event_ids: list[int], investigation_id: int) -> None:
    """Link events emitted earlier in a live run to the persisted Investigation row."""
    if not event_ids:
        return
    AgentActivityEvent.query.filter(AgentActivityEvent.id.in_(event_ids)).update(
        {"investigation_id": investigation_id}, synchronize_session=False
    )
    db.session.commit()


def update_activity_event_status(
    event_id: int, status: str, *, duration_ms: int | None = None
) -> None:
    """Transition an in-progress activity event to its terminal status."""
    if status not in ALLOWED_EVENT_STATUSES:
        raise ValidationError(f"Unsupported activity event status '{status}'.")
    event = db.session.get(AgentActivityEvent, event_id)
    if event is None:
        return
    event.status = status
    if duration_ms is not None:
        event.duration_ms = int(duration_ms)
    db.session.commit()


def list_incident_activity(
    *,
    incident_id: int,
    investigation_id: int | None = None,
    page: int = 1,
    per_page: int = 50,
    organization_id: int | None = None,
) -> dict:
    """Return paginated chronological activity events for an incident or specific investigation."""
    if page < 1:
        raise ValidationError("Query parameter 'page' must be >= 1.")
    if per_page < 1 or per_page > 100:
        raise ValidationError("Query parameter 'per_page' must be between 1 and 100.")

    incident = get_incident_by_id(incident_id, organization_id=organization_id)
    query = AgentActivityEvent.query.filter(AgentActivityEvent.incident_id == incident.id)
    if incident.organization_id is not None:
        query = query.filter(AgentActivityEvent.organization_id == incident.organization_id)

    if investigation_id is not None:
        investigation = Investigation.query.filter_by(
            id=investigation_id, incident_id=incident.id
        ).first()
        if investigation is None:
            raise NotFoundError(
                f"Investigation {investigation_id} for incident {incident.id} was not found."
            )
        query = query.filter(AgentActivityEvent.investigation_id == investigation.id)

    total = query.count()
    pages = math.ceil(total / per_page) if total > 0 else 0
    items = (
        query.order_by(AgentActivityEvent.created_at.asc(), AgentActivityEvent.id.asc())
        .offset((page - 1) * per_page)
        .limit(per_page)
        .all()
    )

    return {
        "incident_id": incident.id,
        "incident_key": incident.incident_key,
        "investigation_id": investigation_id,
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
