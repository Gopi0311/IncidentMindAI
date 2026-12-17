"""Live telemetry ingestion, deterministic anomaly detection, auto-incident creation, and monitoring config."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import re
from flask import current_app

from app.extensions import db
from app.models import (
    ALLOWED_ANOMALY_STATUSES,
    ALLOWED_ENVIRONMENTS,
    ALLOWED_LOG_LEVELS,
    AgentActivityEvent,
    DetectedAnomaly,
    Incident,
    Investigation,
    MonitoringConfig,
    TelemetryEvent,
)
from app.models.incident import utc_now
from app.services import activity_service, incident_agent, incident_service
from app.services.activity_service import sanitize_event_metadata
from app.services.auth_service import (
    resolve_active_organization_id,
    verify_resource_ownership,
)
from app.utils.errors import ApiError, NotFoundError, ValidationError
from app.utils.sanitizer import redact_secrets

_AVAILABILITY_RE = re.compile(
    r"\b(502|503|504|bad gateway|service unavailable|connection refused|"
    r"health ?check failed|readiness probe failed|liveness probe failed|"
    r"unreachable|timed out|down|econnrefused)\b",
    re.IGNORECASE,
)

_ABNORMAL_LEVELS = ("warn", "error", "critical", "fatal")
_ERROR_LEVELS = ("error", "critical", "fatal")
_CRITICAL_LEVELS = ("critical", "fatal")


def _normalize_timestamp(raw_ts: object) -> datetime:
    if raw_ts is None or raw_ts == "":
        return utc_now()
    if not isinstance(raw_ts, str):
        raise ValidationError("Field 'timestamp' must be an ISO-8601 string.")
    cleaned = raw_ts.strip()
    if cleaned.endswith("Z"):
        cleaned = f"{cleaned[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise ValidationError(
            "Field 'timestamp' must be a valid ISO-8601 timestamp."
        ) from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _compute_fingerprint(service_name: str, environment: str, message: str) -> str:
    """Create a deterministic normalized signature for deduplicating identical error streams."""
    normalized = message.lower()
    normalized = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27}\b", "<uuid>", normalized)
    normalized = re.sub(r"\b\d+\b", "<n>", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()[:240]
    raw = f"{service_name.lower()}|{environment.lower()}|{normalized}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _detect_availability_failure(
    log_level: str, error_message: str, metadata: dict
) -> bool:
    if log_level not in _ERROR_LEVELS:
        return False
    if metadata.get("availability_failure") is True:
        return True
    for key in ("status_code", "http_status", "status"):
        val = metadata.get(key)
        if isinstance(val, int) and val >= 500:
            return True
    return bool(_AVAILABILITY_RE.search(error_message))


def _infer_category(error_message: str, source: str) -> str:
    hay = f"{error_message} {source}".lower()
    if any(k in hay for k in ("sql", "postgres", "pool", "database", "db")):
        return "database"
    if any(k in hay for k in ("redis", "cache", "eviction", "memcache")):
        return "cache"
    if any(k in hay for k in ("502", "503", "504", "gateway", "timeout", "dns", "tls", "socket")):
        return "network"
    if any(k in hay for k in ("oom", "memory", "cpu", "disk", "pod", "k8s")):
        return "infrastructure"
    return "application"


def _parse_per_minute_limit(raw_limit: str | None, fallback: int = 10) -> int:
    if not raw_limit:
        return fallback
    match = re.match(r"^\s*(\d+)\s+per\s+(minute|min|second|hour)", raw_limit, re.IGNORECASE)
    if not match:
        return fallback
    count = int(match.group(1))
    unit = match.group(2).lower()
    if unit == "hour":
        return max(1, count // 60)
    if unit == "second":
        return max(1, count * 60)
    return max(1, count)


def get_or_create_monitoring_config(
    *, organization_id: int | None = None
) -> MonitoringConfig:
    """Return the MonitoringConfig row scoped to the active organization."""
    org_id = resolve_active_organization_id(organization_id)
    cfg = MonitoringConfig.query.filter_by(organization_id=org_id).order_by(
        MonitoringConfig.id.asc()
    ).first()
    if cfg is None:
        cfg = MonitoringConfig(
            organization_id=org_id,
            monitored_services_json="[]",
            monitored_environments_json=json.dumps(["production", "staging"]),
            error_spike_threshold=5,
            critical_repeat_threshold=3,
            frequency_threshold=8,
            detection_window_minutes=15,
            auto_create_incident=True,
            auto_investigate=False,
        )
        db.session.add(cfg)
        db.session.commit()
    return cfg


def update_monitoring_config(
    payload: dict, *, updated_by: str = "engineer", organization_id: int | None = None
) -> dict:
    """Validate and update monitoring detection thresholds and automation toggles."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    cfg = get_or_create_monitoring_config(organization_id=organization_id)

    if "monitored_services" in payload:
        raw_services = payload.get("monitored_services")
        if not isinstance(raw_services, list):
            raise ValidationError("Field 'monitored_services' must be a list of strings.")
        cleaned_services: list[str] = []
        seen: set[str] = set()
        for item in raw_services[:50]:
            if not isinstance(item, str) or len(item.strip()) < 2 or len(item.strip()) > 100:
                raise ValidationError(
                    "Each monitored service must be a string between 2 and 100 characters."
                )
            norm = item.strip()
            if norm.lower() not in seen:
                seen.add(norm.lower())
                cleaned_services.append(norm)
        cfg.monitored_services_json = json.dumps(cleaned_services)

    if "monitored_environments" in payload:
        raw_envs = payload.get("monitored_environments")
        if not isinstance(raw_envs, list) or not raw_envs:
            raise ValidationError(
                "Field 'monitored_environments' must be a non-empty list of environments."
            )
        cleaned_envs: list[str] = []
        for item in raw_envs:
            if not isinstance(item, str):
                raise ValidationError("Each environment must be a string.")
            norm_env = item.strip().lower()
            if norm_env not in ALLOWED_ENVIRONMENTS:
                raise ValidationError(
                    f"Invalid environment '{item}'. Allowed: {', '.join(ALLOWED_ENVIRONMENTS)}."
                )
            if norm_env not in cleaned_envs:
                cleaned_envs.append(norm_env)
        cfg.monitored_environments_json = json.dumps(cleaned_envs)

    int_fields = {
        "error_spike_threshold": (1, 10000),
        "critical_repeat_threshold": (1, 10000),
        "frequency_threshold": (1, 10000),
        "detection_window_minutes": (1, 1440),
    }
    for field, (min_val, max_val) in int_fields.items():
        if field in payload:
            raw_val = payload.get(field)
            if isinstance(raw_val, bool) or not isinstance(raw_val, int):
                raise ValidationError(f"Field '{field}' must be an integer.")
            if raw_val < min_val or raw_val > max_val:
                raise ValidationError(
                    f"Field '{field}' must be between {min_val} and {max_val}."
                )
            setattr(cfg, field, raw_val)

    for bool_field in ("auto_create_incident", "auto_investigate"):
        if bool_field in payload:
            raw_bool = payload.get(bool_field)
            if not isinstance(raw_bool, bool):
                raise ValidationError(f"Field '{bool_field}' must be a boolean.")
            setattr(cfg, bool_field, raw_bool)

    cfg.updated_by = redact_secrets(updated_by).strip()[:120] or "engineer"
    cfg.updated_at = utc_now()
    db.session.commit()
    return cfg.to_dict()


def _is_within_monitoring_scope(
    cfg_dict: dict, service_name: str, environment: str
) -> bool:
    envs = {e.lower() for e in cfg_dict.get("monitored_environments", [])}
    if envs and environment.lower() not in envs:
        return False
    services = {s.lower() for s in cfg_dict.get("monitored_services", [])}
    if services and service_name.lower() not in services:
        return False
    return True


def _find_active_problem_incident(
    *,
    service_name: str,
    environment: str,
    rule_name: str,
    fingerprint: str,
    organization_id: int | None = None,
) -> Incident | None:
    """Locate an existing active/unresolved incident matching the same service, environment, and problem."""
    q = DetectedAnomaly.query.filter(
        DetectedAnomaly.service_name == service_name,
        DetectedAnomaly.environment == environment,
        DetectedAnomaly.status.in_(["active", "acknowledged"]),
        DetectedAnomaly.incident_id.isnot(None),
    )
    if organization_id is not None:
        q = q.filter(DetectedAnomaly.organization_id == organization_id)
    active_anomalies = q.order_by(DetectedAnomaly.detected_at.desc()).all()
    for anomaly in active_anomalies:
        if anomaly.incident is not None and anomaly.incident.status in (
            "open",
            "investigating",
        ):
            if anomaly.rule_name == rule_name or anomaly.fingerprint == fingerprint:
                return anomaly.incident
    return None


def _try_auto_investigate(
    incident: Incident, cfg_dict: dict
) -> tuple[str, str | None, dict | None]:
    """Trigger AI investigation strictly for eligible uninvestigated incidents within Groq rate limits."""
    if not cfg_dict.get("auto_investigate", False):
        return "disabled", "Automatic investigation is disabled in monitoring config.", None

    if incident.status not in ("open", "investigating"):
        return "not_eligible", f"Incident status '{incident.status}' is not open/investigating.", None

    if incident.severity not in ("critical", "high"):
        return (
            "not_eligible",
            f"Severity '{incident.severity}' does not meet automatic investigation threshold (critical/high).",
            None,
        )

    existing_inv_count = Investigation.query.filter_by(incident_id=incident.id).count()
    if existing_inv_count > 0:
        return (
            "skipped_duplicate",
            "An investigation already exists for this incident; duplicate trigger prevented.",
            None,
        )

    # Guard against exceeding Groq rate limit during telemetry bursts
    limit_str = current_app.config.get("RATELIMIT_INVESTIGATE", "10 per minute")
    max_per_min = _parse_per_minute_limit(limit_str, fallback=10)
    one_min_ago = utc_now() - timedelta(seconds=60)
    groq_q = AgentActivityEvent.query.filter(
        AgentActivityEvent.event_type == "groq_analysis_started",
        AgentActivityEvent.created_at >= one_min_ago,
    )
    if incident.organization_id is not None:
        groq_q = groq_q.filter(
            AgentActivityEvent.organization_id == incident.organization_id
        )
    recent_groq_runs = groq_q.count()
    if recent_groq_runs >= max_per_min:
        activity_service.record_activity_event(
            incident_id=incident.id,
            event_type="groq_analysis_started",
            event_title="Automatic investigation deferred (rate limit)",
            description=(
                f"Deferred automatic Groq investigation to respect per-minute burst limit ({max_per_min}/min)."
            ),
            status="skipped",
            metadata={"rate_limit_per_minute": max_per_min, "recent_runs": recent_groq_runs},
        )
        return (
            "rate_limited",
            f"Deferred: reached automatic Groq investigation cap ({max_per_min}/min).",
            None,
        )

    try:
        # Never automatically marks resolution as verified; Hindsight failures remain non-blocking
        inv_result = incident_agent.investigate_incident(incident.id, use_memory=True)
        return (
            "triggered",
            f"Completed automatic investigation via {inv_result['providers']['groq']['model']}.",
            inv_result,
        )
    except ApiError as exc:
        return "failed", redact_secrets(exc.message), None
    except Exception:
        return (
            "failed",
            "Automatic investigation failed unexpectedly; incident remains open for engineer review.",
            None,
        )


def ingest_telemetry_event(
    payload: dict, *, organization_id: int | None = None
) -> dict:
    """Validate, sanitize, persist telemetry, run detection rules, and optionally create/investigate incident."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    org_id = resolve_active_organization_id(organization_id)

    raw_service = payload.get("service_name")
    if not isinstance(raw_service, str) or len(raw_service.strip()) < 2 or len(raw_service.strip()) > 100:
        raise ValidationError(
            "Field 'service_name' is required and must be 2 to 100 characters."
        )
    service_name = redact_secrets(raw_service).strip()

    raw_env = payload.get("environment") or "production"
    if not isinstance(raw_env, str):
        raise ValidationError("Field 'environment' must be a string.")
    environment = raw_env.strip().lower()
    if environment not in ALLOWED_ENVIRONMENTS:
        raise ValidationError(
            f"Invalid 'environment' value '{raw_env}'. Allowed: {', '.join(ALLOWED_ENVIRONMENTS)}."
        )

    raw_level = payload.get("log_level")
    if not isinstance(raw_level, str) or not raw_level.strip():
        raise ValidationError("Field 'log_level' is required and must be a string.")
    normalized_level = raw_level.strip().lower()
    if normalized_level == "warning":
        normalized_level = "warn"
    if normalized_level not in ALLOWED_LOG_LEVELS:
        raise ValidationError(
            f"Invalid 'log_level' value '{raw_level}'. Allowed: {', '.join(ALLOWED_LOG_LEVELS)}."
        )

    raw_msg = payload.get("error_message")
    if not isinstance(raw_msg, str) or len(raw_msg.strip()) < 3 or len(raw_msg.strip()) > 4000:
        raise ValidationError(
            "Field 'error_message' is required and must be 3 to 4000 characters."
        )
    sanitized_message = redact_secrets(raw_msg).strip()

    raw_source = payload.get("source")
    if not isinstance(raw_source, str) or len(raw_source.strip()) < 2 or len(raw_source.strip()) > 100:
        raise ValidationError(
            "Field 'source' is required and must be 2 to 100 characters."
        )
    sanitized_source = redact_secrets(raw_source).strip()

    raw_meta = payload.get("metadata")
    if raw_meta is None:
        sanitized_meta = {}
    elif isinstance(raw_meta, dict):
        sanitized_meta = sanitize_event_metadata(raw_meta)
    else:
        raise ValidationError("Field 'metadata' must be a JSON object when provided.")

    event_ts = _normalize_timestamp(payload.get("timestamp"))
    is_avail_failure = _detect_availability_failure(
        normalized_level, sanitized_message, sanitized_meta
    )
    fingerprint = _compute_fingerprint(service_name, environment, sanitized_message)

    telemetry = TelemetryEvent(
        organization_id=org_id,
        service_name=service_name,
        environment=environment,
        timestamp=event_ts,
        log_level=normalized_level,
        error_message=sanitized_message,
        source=sanitized_source,
        metadata_json=json.dumps(sanitized_meta),
        is_availability_failure=is_avail_failure,
        fingerprint=fingerprint,
    )
    db.session.add(telemetry)
    db.session.commit()

    cfg = get_or_create_monitoring_config(organization_id=org_id)
    cfg_dict = cfg.to_dict()

    if not _is_within_monitoring_scope(cfg_dict, service_name, environment):
        return {
            "telemetry": telemetry.to_dict(),
            "monitoring_scope": "out_of_scope",
            "anomalies_detected": [],
            "incident": None,
            "incident_created": False,
            "incident_deduplicated": False,
            "auto_investigation": {
                "status": "skipped_out_of_scope",
                "detail": f"{service_name} ({environment}) is outside current monitored scope.",
                "investigation": None,
            },
        }

    window_minutes = cfg_dict["detection_window_minutes"]
    window_start = event_ts - timedelta(minutes=window_minutes)

    tel_window_q = TelemetryEvent.query.filter(
        TelemetryEvent.service_name == service_name,
        TelemetryEvent.environment == environment,
        TelemetryEvent.timestamp >= window_start,
        TelemetryEvent.timestamp <= event_ts,
    )
    if org_id is not None:
        tel_window_q = tel_window_q.filter(TelemetryEvent.organization_id == org_id)
    recent_events = tel_window_q.order_by(
        TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc()
    ).all()

    error_events = [e for e in recent_events if e.log_level in _ERROR_LEVELS]
    critical_events = [e for e in recent_events if e.log_level in _CRITICAL_LEVELS]
    abnormal_events = [e for e in recent_events if e.log_level in _ABNORMAL_LEVELS]
    availability_events = [e for e in recent_events if e.is_availability_failure]

    triggered_rules: list[dict] = []

    if is_avail_failure:
        triggered_rules.append(
            {
                "rule_name": "service_availability_failure",
                "severity": "critical",
                "event_count": len(availability_events),
                "summary": (
                    f"Deterministic rule: service availability failure signal detected for "
                    f"{service_name} ({environment}) from source '{sanitized_source}' "
                    f"({len(availability_events)} availability failure event(s) in {window_minutes}m window)."
                ),
                "refs": [e.id for e in availability_events[:10]],
                "sample_events": availability_events[:5],
            }
        )

    if (
        normalized_level in _CRITICAL_LEVELS
        and len(critical_events) >= cfg_dict["critical_repeat_threshold"]
    ):
        triggered_rules.append(
            {
                "rule_name": "repeated_critical_errors",
                "severity": "critical",
                "event_count": len(critical_events),
                "summary": (
                    f"Deterministic rule: {len(critical_events)} critical/fatal events for "
                    f"{service_name} ({environment}) within {window_minutes}m window "
                    f"(threshold: {cfg_dict['critical_repeat_threshold']})."
                ),
                "refs": [e.id for e in critical_events[:10]],
                "sample_events": critical_events[:5],
            }
        )

    if (
        normalized_level in _ERROR_LEVELS
        and len(error_events) >= cfg_dict["error_spike_threshold"]
    ):
        triggered_rules.append(
            {
                "rule_name": "sudden_error_spike",
                "severity": "high",
                "event_count": len(error_events),
                "summary": (
                    f"Deterministic rule: {len(error_events)} error/critical events for "
                    f"{service_name} ({environment}) within {window_minutes}m window "
                    f"(threshold: {cfg_dict['error_spike_threshold']})."
                ),
                "refs": [e.id for e in error_events[:10]],
                "sample_events": error_events[:5],
            }
        )

    if (
        normalized_level in _ABNORMAL_LEVELS
        and len(abnormal_events) >= cfg_dict["frequency_threshold"]
    ):
        triggered_rules.append(
            {
                "rule_name": "unusual_error_frequency",
                "severity": "high" if len(error_events) > 0 else "medium",
                "event_count": len(abnormal_events),
                "summary": (
                    f"Deterministic rule: {len(abnormal_events)} warning/error events for "
                    f"{service_name} ({environment}) within {window_minutes}m window "
                    f"(threshold: {cfg_dict['frequency_threshold']})."
                ),
                "refs": [e.id for e in abnormal_events[:10]],
                "sample_events": abnormal_events[:5],
            }
        )

    detected_models: list[DetectedAnomaly] = []
    linked_incident: Incident | None = None
    incident_created = False
    incident_deduplicated = False
    auto_inv_status = "disabled" if not cfg_dict["auto_investigate"] else "not_triggered"
    auto_inv_detail: str | None = None
    auto_inv_payload: dict | None = None

    for rule in triggered_rules:
        rule_name = rule["rule_name"]
        anom_q = DetectedAnomaly.query.filter(
            DetectedAnomaly.service_name == service_name,
            DetectedAnomaly.environment == environment,
            DetectedAnomaly.rule_name == rule_name,
            DetectedAnomaly.status.in_(["active", "acknowledged"]),
        )
        if org_id is not None:
            anom_q = anom_q.filter(DetectedAnomaly.organization_id == org_id)
        existing_anomaly = anom_q.order_by(DetectedAnomaly.detected_at.desc()).all()
        matched_anomaly = None
        for cand in existing_anomaly:
            if cand.incident is None or cand.incident.status in ("open", "investigating"):
                matched_anomaly = cand
                break

        # Reuse an active incident for this service/env/problem before creating a new one
        active_inc = linked_incident or _find_active_problem_incident(
            service_name=service_name,
            environment=environment,
            rule_name=rule_name,
            fingerprint=fingerprint,
            organization_id=org_id,
        )

        if active_inc is not None:
            linked_incident = active_inc
            if not incident_created:
                incident_deduplicated = True
        elif cfg_dict["auto_create_incident"]:
            log_lines = [
                f"[{ev.timestamp.isoformat() if ev.timestamp else ''}] {ev.log_level.upper()} ({ev.source}) {ev.error_message}"
                for ev in rule["sample_events"]
            ]
            rule_label = rule_name.replace("_", " ").title()
            linked_incident = incident_service.create_incident(
                {
                    "title": f"[AUTO] {service_name}: {rule_label} in {environment}"[:200],
                    "service_name": service_name,
                    "environment": environment,
                    "severity": rule["severity"],
                    "category": _infer_category(sanitized_message, sanitized_source),
                    "status": "open",
                    "symptoms": (
                        f"{rule['summary']} Source: {sanitized_source}. "
                        f"Telemetry refs: {rule['refs']}. Latest signal: {sanitized_message[:400]}"
                    ),
                    "error_logs": "\n".join(log_lines)[:4000],
                },
                organization_id=org_id,
            )
            incident_created = True
            activity_service.record_activity_event(
                incident_id=linked_incident.id,
                event_type="input_sanitized",
                event_title="Automated telemetry detection attached",
                description=(
                    f"Auto-created from telemetry rule '{rule_name}' across {rule['event_count']} sanitized event(s)."
                ),
                status="success",
                metadata={
                    "rule_name": rule_name,
                    "source": sanitized_source,
                    "telemetry_refs": rule["refs"],
                    "fingerprint": fingerprint,
                    "auto_created": True,
                },
            )

        if matched_anomaly is not None:
            existing_refs = []
            try:
                existing_refs = json.loads(matched_anomaly.telemetry_refs_json or "[]")
            except json.JSONDecodeError:
                existing_refs = []
            merged_refs = list(dict.fromkeys([*(existing_refs or []), *rule["refs"]]))[-25:]
            matched_anomaly.event_count = max(
                int(matched_anomaly.event_count), int(rule["event_count"])
            )
            matched_anomaly.window_minutes = window_minutes
            matched_anomaly.summary = rule["summary"]
            matched_anomaly.severity = rule["severity"]
            matched_anomaly.telemetry_refs_json = json.dumps(merged_refs)
            if matched_anomaly.incident_id is None and linked_incident is not None:
                matched_anomaly.incident_id = linked_incident.id
                matched_anomaly.auto_created_incident = incident_created
            matched_anomaly.updated_at = utc_now()
            anomaly_row = matched_anomaly
        else:
            anomaly_row = DetectedAnomaly(
                organization_id=org_id,
                rule_name=rule_name,
                severity=rule["severity"],
                service_name=service_name,
                environment=environment,
                summary=rule["summary"],
                fingerprint=fingerprint,
                status="active",
                event_count=rule["event_count"],
                window_minutes=window_minutes,
                incident_id=linked_incident.id if linked_incident is not None else None,
                auto_created_incident=incident_created,
                auto_investigation_status="pending" if cfg_dict["auto_investigate"] else "disabled",
                telemetry_refs_json=json.dumps(rule["refs"]),
            )
            db.session.add(anomaly_row)

        db.session.commit()
        detected_models.append(anomaly_row)

    if linked_incident is not None:
        telemetry.incident_id = linked_incident.id
        for ev in recent_events:
            if ev.incident_id is None and ev.log_level in _ABNORMAL_LEVELS:
                ev.incident_id = linked_incident.id
        db.session.commit()

        if detected_models:
            auto_inv_status, auto_inv_detail, auto_inv_payload = _try_auto_investigate(
                linked_incident, cfg_dict
            )
            for row in detected_models:
                row.auto_investigation_status = auto_inv_status
                row.auto_investigation_detail = auto_inv_detail
            db.session.commit()
    elif detected_models:
        auto_inv_status = (
            "not_eligible" if cfg_dict["auto_investigate"] else "disabled"
        )
        auto_inv_detail = (
            "No incident exists because automatic incident creation is disabled."
            if not cfg_dict["auto_create_incident"]
            else None
        )
        for row in detected_models:
            row.auto_investigation_status = auto_inv_status
            row.auto_investigation_detail = auto_inv_detail
        db.session.commit()

    return {
        "telemetry": telemetry.to_dict(),
        "monitoring_scope": "monitored",
        "anomalies_detected": [m.to_dict() for m in detected_models],
        "incident": linked_incident.to_dict() if linked_incident is not None else None,
        "incident_created": incident_created,
        "incident_deduplicated": incident_deduplicated,
        "auto_investigation": {
            "status": auto_inv_status,
            "detail": auto_inv_detail,
            "investigation": (
                auto_inv_payload["investigation"]
                if isinstance(auto_inv_payload, dict)
                else None
            ),
        },
    }


def update_anomaly_status(
    anomaly_id: int, status: str, *, organization_id: int | None = None
) -> dict:
    """Allow an authorized engineer to acknowledge or resolve an active alert manually."""
    anomaly = db.session.get(DetectedAnomaly, anomaly_id)
    if anomaly is None:
        raise NotFoundError(f"Detected anomaly {anomaly_id} was not found.")
    verify_resource_ownership(
        anomaly,
        organization_id=organization_id,
        resource_label=f"Detected anomaly {anomaly_id}",
    )
    if not isinstance(status, str) or status.strip().lower() not in ALLOWED_ANOMALY_STATUSES:
        raise ValidationError(
            f"Invalid anomaly status. Allowed: {', '.join(ALLOWED_ANOMALY_STATUSES)}."
        )
    anomaly.status = status.strip().lower()
    anomaly.updated_at = utc_now()
    db.session.commit()
    return anomaly.to_dict()


def get_monitoring_overview(
    *,
    service: str | None = None,
    environment: str | None = None,
    telemetry_limit: int = 30,
    organization_id: int | None = None,
) -> dict:
    """Return real monitoring overview: service health, telemetry stream, alerts, auto-incidents."""
    org_id = resolve_active_organization_id(organization_id)
    cfg = get_or_create_monitoring_config(organization_id=org_id)
    cfg_dict = cfg.to_dict()

    tel_query = TelemetryEvent.query
    anom_query = DetectedAnomaly.query
    if org_id is not None:
        tel_query = tel_query.filter(TelemetryEvent.organization_id == org_id)
        anom_query = anom_query.filter(DetectedAnomaly.organization_id == org_id)
    if service:
        tel_query = tel_query.filter(TelemetryEvent.service_name == service.strip())
        anom_query = anom_query.filter(DetectedAnomaly.service_name == service.strip())
    if environment:
        tel_query = tel_query.filter(
            TelemetryEvent.environment == environment.strip().lower()
        )
        anom_query = anom_query.filter(
            DetectedAnomaly.environment == environment.strip().lower()
        )

    recent_telemetry = (
        tel_query.order_by(TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc())
        .limit(min(max(telemetry_limit, 1), 100))
        .all()
    )

    anomalies = (
        anom_query.order_by(DetectedAnomaly.detected_at.desc(), DetectedAnomaly.id.desc())
        .limit(50)
        .all()
    )
    active_alerts = [a for a in anomalies if a.status == "active"]

    # Derive real per-service health strictly from persisted telemetry, active anomalies, and open incidents
    known_services: set[str] = set(cfg_dict.get("monitored_services") or [])
    for ev in recent_telemetry:
        known_services.add(ev.service_name)
    for anom in anomalies:
        known_services.add(anom.service_name)

    window_cutoff = utc_now() - timedelta(minutes=cfg_dict["detection_window_minutes"])
    service_health: list[dict] = []
    for svc in sorted(known_services):
        svc_ev_q = TelemetryEvent.query.filter(
            TelemetryEvent.service_name == svc,
            TelemetryEvent.timestamp >= window_cutoff,
        )
        svc_inc_q = Incident.query.filter(
            Incident.service_name == svc,
            Incident.status.in_(["open", "investigating"]),
        )
        last_ev_q = TelemetryEvent.query.filter_by(service_name=svc)
        if org_id is not None:
            svc_ev_q = svc_ev_q.filter(TelemetryEvent.organization_id == org_id)
            svc_inc_q = svc_inc_q.filter(Incident.organization_id == org_id)
            last_ev_q = last_ev_q.filter(TelemetryEvent.organization_id == org_id)

        svc_window_events = svc_ev_q.all()
        svc_error_count = sum(
            1 for e in svc_window_events if e.log_level in _ERROR_LEVELS
        )
        svc_crit_count = sum(
            1 for e in svc_window_events if e.log_level in _CRITICAL_LEVELS
        )
        svc_active_anoms = [a for a in active_alerts if a.service_name == svc]
        svc_open_incidents = svc_inc_q.count()
        last_ev = last_ev_q.order_by(
            TelemetryEvent.timestamp.desc(), TelemetryEvent.id.desc()
        ).first()

        if any(a.severity == "critical" for a in svc_active_anoms) or svc_crit_count > 0:
            health_state = "critical"
        elif svc_active_anoms or svc_open_incidents > 0 or svc_error_count > 0:
            health_state = "degraded"
        elif last_ev is not None:
            health_state = "healthy"
        else:
            health_state = "awaiting_telemetry"

        service_health.append(
            {
                "service_name": svc,
                "status": health_state,
                "recent_events_in_window": len(svc_window_events),
                "errors_in_window": svc_error_count,
                "active_alerts": len(svc_active_anoms),
                "open_incidents": svc_open_incidents,
                "last_telemetry_at": last_ev.to_dict()["timestamp"] if last_ev else None,
            }
        )

    # Collect automatically created incidents with latest investigation status
    auto_incident_ids: list[int] = []
    for anom in anomalies:
        if anom.auto_created_incident and anom.incident_id and anom.incident_id not in auto_incident_ids:
            auto_incident_ids.append(anom.incident_id)

    auto_incidents: list[dict] = []
    for inc_id in auto_incident_ids:
        inc = db.session.get(Incident, inc_id)
        if inc is None:
            continue
        latest_inv = inc.investigations[0] if inc.investigations else None
        inc_dict = inc.to_dict()
        inc_dict["latest_investigation"] = (
            {
                "id": latest_inv.id,
                "model_used": latest_inv.model_used,
                "hindsight_status": latest_inv.hindsight_status,
                "created_at": latest_inv.to_dict()["created_at"],
            }
            if latest_inv is not None
            else None
        )
        matching_rules = [
            a.rule_name for a in anomalies if a.incident_id == inc.id
        ]
        inc_dict["triggered_rules"] = list(dict.fromkeys(matching_rules))
        auto_incidents.append(inc_dict)

    return {
        "config": cfg_dict,
        "summary": {
            "monitored_services_count": len(service_health),
            "total_telemetry_events": (
                TelemetryEvent.query.filter_by(organization_id=org_id).count()
                if org_id is not None
                else TelemetryEvent.query.count()
            ),
            "active_alerts_count": len(active_alerts),
            "total_detected_anomalies": len(anomalies),
            "auto_created_incidents_count": len(auto_incidents),
        },
        "service_health": service_health,
        "recent_telemetry": [ev.to_dict() for ev in recent_telemetry],
        "active_alerts": [a.to_dict() for a in active_alerts],
        "detected_anomalies": [a.to_dict() for a in anomalies],
        "auto_created_incidents": auto_incidents,
    }
