"""Hindsight Cloud memory service using the official hindsight-client SDK."""

from datetime import datetime, timezone
import re
from types import SimpleNamespace
from aiohttp.client_exceptions import ClientResponseError
from flask import current_app, has_app_context, has_request_context
from hindsight_client import Hindsight
from hindsight_client_api.exceptions import ApiException, NotFoundException
from sqlalchemy.orm import joinedload

from app.services.auth_service import resolve_active_organization_id
from app.services.intelligence_engines import compute_memory_ranking_signals
from app.utils.sanitizer import is_secret_configured, redact_secrets, sanitize_log_snippet

_INCIDENT_KEY_RE = re.compile(r"\b(INC-\d+)\b", re.IGNORECASE)
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "when", "were",
    "have", "has", "been", "was", "are", "not", "but", "error", "incident", "service",
    "issue", "after", "before", "under", "over", "due", "high", "low", "failed",
})


def _get_verified_banks() -> set[tuple[str, str]]:
    """Return the per-app cache of verified Hindsight bank IDs."""
    return current_app.extensions.setdefault("hindsight_verified_banks", set())


def _get_hindsight_settings() -> tuple[str, str, str, float]:
    """Read Hindsight Cloud settings from Flask config."""
    base_url = (
        current_app.config.get("HINDSIGHT_BASE_URL", "https://api.hindsight.ai")
        or "https://api.hindsight.ai"
    )
    api_key = current_app.config.get("HINDSIGHT_API_KEY", "") or ""
    bank_id = (
        current_app.config.get("HINDSIGHT_BANK_ID", "incidentmind-incidents")
        or "incidentmind-incidents"
    )
    timeout_seconds = float(current_app.config.get("HINDSIGHT_TIMEOUT_SECONDS", 15.0))
    return base_url, api_key, bank_id, timeout_seconds


def resolve_isolated_bank_id(
    *,
    organization_id: int | None = None,
    explicit_bank_id: str | None = None,
) -> tuple[str | None, str | None]:
    """Resolve an organization-isolated Hindsight bank ID, disabling cross-org fallback."""
    if explicit_bank_id:
        return explicit_bank_id, None

    _, _, cfg_bank_id, _ = _get_hindsight_settings()
    org_id = resolve_active_organization_id(organization_id)

    if org_id is not None:
        if has_app_context():
            from app.extensions import db
            from app.models.organization import Organization

            org = db.session.get(Organization, org_id)
            if org is None or not org.hindsight_bank_id:
                return (
                    None,
                    "Organization-isolated Hindsight memory bank is unavailable; cross-organization access blocked.",
                )
            return org.hindsight_bank_id, None
        return (
            None,
            "Organization memory bank cannot be verified outside application context.",
        )

    if has_request_context():
        return (
            None,
            "Active organization context is required for Hindsight memory isolation.",
        )

    return cfg_bank_id, None


def create_hindsight_client(
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    timeout_seconds: float | None = None,
) -> Hindsight | None:
    """Safely initialize Hindsight client, or return None if API key is missing."""
    cfg_url, cfg_key, _, cfg_timeout = _get_hindsight_settings()
    resolved_url = base_url or cfg_url
    resolved_key = api_key if api_key is not None else cfg_key
    resolved_timeout = timeout_seconds if timeout_seconds is not None else cfg_timeout

    if not is_secret_configured(resolved_key):
        return None

    return Hindsight(
        base_url=resolved_url,
        api_key=resolved_key,
        timeout=resolved_timeout,
        max_attempts=2,
    )


def ensure_bank_exists(
    client: Hindsight,
    bank_id: str,
    base_url: str = "",
) -> None:
    """Verify the target Hindsight memory bank exists, creating it if missing."""
    verified_banks = _get_verified_banks()
    cache_key = (base_url, bank_id)
    if cache_key in verified_banks:
        return

    try:
        client.get_bank_config(bank_id)
        verified_banks.add(cache_key)
    except NotFoundException:
        client.create_bank(
            bank_id=bank_id,
            name="IncidentMind AI Incidents",
            mission=(
                "Persist and recall engineer-verified production incident root causes, "
                "remediation steps, and prevention learnings."
            ),
        )
        verified_banks.add(cache_key)
    except (ClientResponseError, ApiException) as exc:
        if getattr(exc, "status", None) != 404:
            raise
        client.create_bank(
            bank_id=bank_id,
            name="IncidentMind AI Incidents",
            mission=(
                "Persist and recall engineer-verified production incident root causes, "
                "remediation steps, and prevention learnings."
            ),
        )
        verified_banks.add(cache_key)


def _to_json_safe(value: object):
    """Recursively convert Pydantic models, dates, and containers to JSON-safe values."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if hasattr(value, "model_dump"):
        return _to_json_safe(value.model_dump())
    if hasattr(value, "to_dict"):
        return _to_json_safe(value.to_dict())
    if isinstance(value, SimpleNamespace):
        return _to_json_safe(vars(value))
    if isinstance(value, dict):
        return {str(k): _to_json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json_safe(v) for v in value]
    return str(value)


def _serialize_recall_result(item: object) -> dict:
    """Convert a Hindsight RecallResult object into a plain JSON-safe dictionary."""
    return {
        "id": getattr(item, "id", None),
        "text": getattr(item, "text", ""),
        "type": getattr(item, "type", None),
        "context": getattr(item, "context", None),
        "document_id": getattr(item, "document_id", None),
        "metadata": _to_json_safe(getattr(item, "metadata", None) or {}),
        "tags": _to_json_safe(getattr(item, "tags", None) or []),
        "scores": _to_json_safe(getattr(item, "scores", None)),
        "occurred_start": str(getattr(item, "occurred_start", None))
        if getattr(item, "occurred_start", None) is not None
        else None,
        "mentioned_at": str(getattr(item, "mentioned_at", None))
        if getattr(item, "mentioned_at", None) is not None
        else None,
    }


def _build_recall_query(incident_data: dict) -> str:
    """Build a focused technical recall query without leaking sensitive raw logs."""
    error_hint = sanitize_log_snippet(incident_data.get("error_logs"), max_chars=400)
    parts = [
        f"Service: {incident_data['service_name']}",
        f"Environment: {incident_data['environment']}",
        f"Severity: {incident_data.get('severity', 'unknown')}",
        f"Category: {incident_data['category']}",
        f"Title: {incident_data['title']}",
        f"Symptoms: {redact_secrets(incident_data['symptoms'])}",
    ]
    if error_hint:
        parts.append(f"Error signature: {error_hint}")
    return "\n".join(parts)


def _filter_irrelevant_memories(memories: list[dict], incident_data: dict) -> list[dict]:
    """Drop clearly low-relevance noise when Hindsight provides numeric relevance scores."""
    if not memories:
        return []

    target_service = str(incident_data.get("service_name") or "").strip().lower()
    target_category = str(incident_data.get("category") or "").strip().lower()
    query_terms = _tokenize_terms(
        " ".join(
            filter(
                None,
                [
                    incident_data.get("title"),
                    incident_data.get("symptoms"),
                    incident_data.get("error_logs"),
                ],
            )
        )
    )

    filtered: list[dict] = []
    for mem in memories:
        score = _extract_primary_score(mem.get("scores"))
        if score is not None and score < 0.25:
            metadata = mem.get("metadata") if isinstance(mem.get("metadata"), dict) else {}
            tags = mem.get("tags") if isinstance(mem.get("tags"), list) else []
            mem_service = str(
                metadata.get("service_name") or _extract_tag_value(tags, "service:") or ""
            ).lower()
            mem_category = str(metadata.get("category") or "").lower()
            mem_terms = _tokenize_terms(mem.get("text", ""))
            has_domain_match = (
                (target_service and mem_service == target_service)
                or (target_category and mem_category == target_category)
                or len(query_terms & mem_terms) >= 2
            )
            if not has_domain_match:
                continue
        filtered.append(mem)
    return filtered


def recall_similar_incidents(
    incident_data: dict,
    *,
    client: Hindsight | None = None,
    bank_id: str | None = None,
    organization_id: int | None = None,
) -> dict:
    """Recall relevant historical incidents and verified fixes from Hindsight Cloud."""
    base_url, _, _, _ = _get_hindsight_settings()
    resolved_bank_id, bank_err = resolve_isolated_bank_id(
        organization_id=organization_id,
        explicit_bank_id=bank_id,
    )
    if bank_err or not resolved_bank_id:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "memories": [],
            "error": bank_err or "Organization-isolated Hindsight bank is unavailable.",
        }

    owns_client = client is None
    hs_client = client or create_hindsight_client()

    if hs_client is None:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "memories": [],
            "error": "Hindsight Cloud API key is not configured.",
        }

    query = _build_recall_query(incident_data)
    try:
        ensure_bank_exists(hs_client, resolved_bank_id, base_url=base_url)
        response = hs_client.recall(
            bank_id=resolved_bank_id,
            query=query,
            max_tokens=2048,
            budget="mid",
        )
        raw_results = getattr(response, "results", None) or []
        serialized = [_serialize_recall_result(item) for item in raw_results]
        relevant = _filter_irrelevant_memories(serialized, incident_data)
        memories = _rerank_memories_with_feedback(
            relevant, incident_data=incident_data, organization_id=organization_id
        )
        return {
            "status": "used",
            "bank_id": resolved_bank_id,
            "memories": memories,
            "error": None,
        }
    except TimeoutError:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "memories": [],
            "error": "Hindsight Cloud recall timed out — running in degraded mode without historical memory.",
        }
    except ApiException as exc:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "memories": [],
            "error": f"Hindsight API error (HTTP {getattr(exc, 'status', 'unknown')}).",
        }
    except Exception:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "memories": [],
            "error": "Hindsight Cloud is unreachable or failed to respond.",
        }
    finally:
        if owns_client and hasattr(hs_client, "close"):
            try:
                hs_client.close()
            except Exception:
                pass


def retain_verified_resolution(
    *,
    incident_key: str,
    service_name: str,
    environment: str,
    category: str,
    severity: str,
    confirmed_root_cause: str,
    fix_applied: str,
    prevention_notes: str | None,
    verified_by: str,
    resolution_id: int,
    hypothesis_accurate: bool | None = None,
    client: Hindsight | None = None,
    bank_id: str | None = None,
    organization_id: int | None = None,
) -> dict:
    """Retain an engineer-verified incident resolution into Hindsight Cloud.

    Never retains raw error logs, unverified AI hypotheses, or unredacted secrets.
    """
    base_url, _, _, _ = _get_hindsight_settings()
    resolved_bank_id, bank_err = resolve_isolated_bank_id(
        organization_id=organization_id,
        explicit_bank_id=bank_id,
    )
    if bank_err or not resolved_bank_id:
        return {
            "stored": False,
            "bank_id": resolved_bank_id,
            "error": bank_err or "Organization-isolated Hindsight bank is unavailable.",
        }

    if not (confirmed_root_cause.strip() and fix_applied.strip() and verified_by.strip()):
        return {
            "stored": False,
            "bank_id": resolved_bank_id,
            "error": "Only complete, engineer-verified resolutions can be retained.",
        }

    owns_client = client is None
    hs_client = client or create_hindsight_client()
    if hs_client is None:
        return {
            "stored": False,
            "bank_id": resolved_bank_id,
            "error": "Hindsight Cloud API key is not configured.",
        }

    safe_root_cause = redact_secrets(confirmed_root_cause).strip()
    safe_fix = redact_secrets(fix_applied).strip()
    safe_prevention = redact_secrets(prevention_notes).strip() if prevention_notes else "None recorded"
    safe_verifier = redact_secrets(verified_by).strip()
    verified_at = datetime.now(timezone.utc).isoformat()

    content = (
        "[ENGINEER-VERIFIED INCIDENT RESOLUTION]\n"
        f"Incident Key: {incident_key}\n"
        f"Service: {service_name}\n"
        f"Environment: {environment}\n"
        f"Category: {category}\n"
        f"Severity: {severity}\n"
        f"Confirmed Root Cause: {safe_root_cause}\n"
        f"Fix Applied: {safe_fix}\n"
        f"Prevention Notes: {safe_prevention}\n"
        f"Verified By: {safe_verifier}\n"
        f"Verified At: {verified_at}\n"
    )

    document_id = f"incidentmind-{incident_key.lower()}-resolution-{resolution_id}"

    try:
        ensure_bank_exists(hs_client, resolved_bank_id, base_url=base_url)
        retain_metadata = {
            "incident_key": incident_key,
            "service_name": service_name,
            "environment": environment,
            "severity": severity,
            "category": category,
            "verified_by": safe_verifier,
            "resolution_id": str(resolution_id),
        }
        retain_tags = [
            "verified-resolution",
            f"service:{service_name}",
            f"env:{environment}",
            f"severity:{severity}",
        ]
        if hypothesis_accurate is True:
            retain_metadata["hypothesis_accurate"] = "true"
            retain_tags.append("feedback:confirmed-correct")
        elif hypothesis_accurate is False:
            retain_metadata["hypothesis_accurate"] = "false"

        response = hs_client.retain(
            bank_id=resolved_bank_id,
            content=content,
            context="engineer_verified_incident_resolution",
            document_id=document_id,
            metadata=retain_metadata,
            tags=retain_tags,
        )
        success = bool(getattr(response, "success", False))
        if not success:
            return {
                "stored": False,
                "bank_id": resolved_bank_id,
                "error": "Hindsight retain returned success=False.",
            }
        return {
            "stored": True,
            "bank_id": resolved_bank_id,
            "document_id": document_id,
            "operation_id": getattr(response, "operation_id", None),
            "items_count": getattr(response, "items_count", None),
            "error": None,
        }
    except TimeoutError:
        return {
            "stored": False,
            "bank_id": resolved_bank_id,
            "error": "Hindsight Cloud retention timed out — resolution saved safely in SQL.",
        }
    except ApiException as exc:
        return {
            "stored": False,
            "bank_id": resolved_bank_id,
            "error": f"Hindsight API error (HTTP {getattr(exc, 'status', 'unknown')}).",
        }
    except Exception:
        return {
            "stored": False,
            "bank_id": resolved_bank_id,
            "error": "Hindsight Cloud is unreachable or failed during retention.",
        }
    finally:
        if owns_client and hasattr(hs_client, "close"):
            try:
                hs_client.close()
            except Exception:
                pass


def probe_hindsight_connectivity() -> str:
    """Perform an explicit lightweight connectivity check when requested."""
    client = create_hindsight_client(timeout_seconds=5.0)
    if client is None:
        return "not_configured"
    try:
        client.get_version()
        return "reachable"
    except Exception:
        return "unreachable"
    finally:
        if hasattr(client, "close"):
            try:
                client.close()
            except Exception:
                pass


def _tokenize_terms(text: str | None) -> set[str]:
    """Extract normalized technical keywords (>= 3 chars) for factual match explanation."""
    if not text:
        return set()
    tokens = re.findall(r"[a-zA-Z0-9_-]{3,}", text.lower())
    return {tok for tok in tokens if tok not in _STOPWORDS}


def _parse_structured_memory_text(text: str) -> dict[str, str]:
    """Parse structured lines written by retain_verified_resolution."""
    parsed: dict[str, str] = {}
    for line in (text or "").splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        normalized_key = key.strip().lower().replace(" ", "_")
        cleaned_val = value.strip()
        if cleaned_val:
            parsed[normalized_key] = cleaned_val
    return parsed


def _extract_primary_score(scores: object) -> float | None:
    """Extract a numeric relevance score from Hindsight RecallScores when provided."""
    if isinstance(scores, (int, float)):
        return round(float(scores), 4)
    if not isinstance(scores, dict):
        return None
    for preferred_key in ("rerank_score", "overall", "score", "similarity", "combined", "semantic"):
        val = scores.get(preferred_key)
        if isinstance(val, (int, float)):
            return round(float(val), 4)
    numeric_vals = [float(v) for v in scores.values() if isinstance(v, (int, float))]
    if numeric_vals:
        return round(max(numeric_vals), 4)
    return None


def _extract_tag_value(tags: list, prefix: str) -> str | None:
    for tag in tags:
        if isinstance(tag, str) and tag.startswith(prefix):
            return tag[len(prefix) :].strip() or None
    return None


def _lookup_incidents_by_key(
    keys: set[str], *, organization_id: int | None = None
) -> dict:
    """Safely look up matching SQLAlchemy Incident + Resolution records scoped by organization."""
    if not keys or not has_app_context():
        return {}
    try:
        from app.models.incident import Incident

        org_id = resolve_active_organization_id(organization_id)
        query = Incident.query.options(joinedload(Incident.resolutions)).filter(
            Incident.incident_key.in_(sorted(keys))
        )
        if org_id is not None:
            query = query.filter(Incident.organization_id == org_id)
        incidents = query.all()
        return {inc.incident_key.upper(): inc for inc in incidents}
    except Exception:
        return {}


def search_memories(
    query: str,
    *,
    service_name: str | None = None,
    environment: str | None = None,
    max_tokens: int = 2048,
    client: Hindsight | None = None,
    bank_id: str | None = None,
    organization_id: int | None = None,
) -> dict:
    """Search Hindsight Cloud memories using a natural-language engineer query."""
    base_url, _, _, _ = _get_hindsight_settings()
    safe_query = redact_secrets(query or "").strip()
    resolved_bank_id, bank_err = resolve_isolated_bank_id(
        organization_id=organization_id,
        explicit_bank_id=bank_id,
    )
    if bank_err or not resolved_bank_id:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "query": safe_query,
            "memories": [],
            "error": bank_err or "Organization-isolated Hindsight bank is unavailable.",
        }

    owns_client = client is None
    hs_client = client or create_hindsight_client()

    if hs_client is None:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "query": safe_query,
            "memories": [],
            "error": "Hindsight Cloud API key is not configured.",
        }

    tags: list[str] = []
    if service_name and service_name.strip():
        tags.append(f"service:{service_name.strip()}")
    if environment and environment.strip():
        tags.append(f"env:{environment.strip()}")

    try:
        ensure_bank_exists(hs_client, resolved_bank_id, base_url=base_url)
        recall_kwargs: dict = {
            "bank_id": resolved_bank_id,
            "query": safe_query,
            "max_tokens": max_tokens,
            "budget": "mid",
        }
        if tags:
            recall_kwargs["tags"] = tags
            recall_kwargs["tags_match"] = "all"

        response = hs_client.recall(**recall_kwargs)
        raw_results = getattr(response, "results", None) or []
        search_ctx = {
            "service_name": service_name.strip() if isinstance(service_name, str) and service_name.strip() else "",
            "environment": environment.strip() if isinstance(environment, str) and environment.strip() else "",
            "title": safe_query,
            "symptoms": safe_query,
        }
        memories = _rerank_memories_with_feedback(
            [_serialize_recall_result(item) for item in raw_results],
            incident_data=search_ctx,
            organization_id=organization_id,
        )
        return {
            "status": "used",
            "bank_id": resolved_bank_id,
            "query": safe_query,
            "memories": memories,
            "error": None,
        }
    except TimeoutError:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "query": safe_query,
            "memories": [],
            "error": "Hindsight Cloud search timed out — running in degraded mode without historical memory.",
        }
    except ApiException as exc:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "query": safe_query,
            "memories": [],
            "error": f"Hindsight API error (HTTP {getattr(exc, 'status', 'unknown')}).",
        }
    except Exception:
        return {
            "status": "unavailable",
            "bank_id": resolved_bank_id,
            "query": safe_query,
            "memories": [],
            "error": "Hindsight Cloud is unreachable or failed to respond.",
        }
    finally:
        if owns_client and hasattr(hs_client, "close"):
            try:
                hs_client.close()
            except Exception:
                pass


def _extract_incident_key_from_memory(mem: dict, parsed: dict | None = None) -> str | None:
    """Resolve an incident key (e.g. INC-0001) from metadata, parsed lines, or document_id."""
    metadata = mem.get("metadata") if isinstance(mem.get("metadata"), dict) else {}
    parsed_map = parsed if parsed is not None else _parse_structured_memory_text(mem.get("text", ""))
    inc_key = metadata.get("incident_key") or parsed_map.get("incident_key")
    if not inc_key:
        key_match = _INCIDENT_KEY_RE.search(mem.get("document_id") or "") or _INCIDENT_KEY_RE.search(
            mem.get("text") or ""
        )
        if key_match:
            inc_key = key_match.group(1).upper()
    if isinstance(inc_key, str) and inc_key.strip():
        return inc_key.strip().upper()
    return None


def _rerank_memories_with_feedback(
    memories: list[dict],
    *,
    incident_data: dict | None = None,
    organization_id: int | None = None,
) -> list[dict]:
    """Rank recalled memories using multi-signal relevance, verified precedence, and feedback."""
    if not memories:
        return []

    keys = {
        key
        for mem in memories
        if (key := _extract_incident_key_from_memory(mem)) is not None
    }
    incidents_by_key = _lookup_incidents_by_key(keys, organization_id=organization_id)

    ranked: list[tuple[float, int, dict]] = []
    for idx, mem in enumerate(memories):
        parsed = _parse_structured_memory_text(mem.get("text", ""))
        inc_key = _extract_incident_key_from_memory(mem, parsed)
        db_incident = incidents_by_key.get(inc_key) if inc_key else None
        latest_resolution = (
            max(db_incident.resolutions, key=lambda r: (r.created_at, r.id))
            if db_incident and db_incident.resolutions
            else None
        )

        metadata = mem.get("metadata") if isinstance(mem.get("metadata"), dict) else {}
        tags = mem.get("tags") if isinstance(mem.get("tags"), list) else []

        mem_service = (
            (db_incident.service_name if db_incident else None)
            or metadata.get("service_name")
            or parsed.get("service")
            or _extract_tag_value(tags, "service:")
        )
        mem_env = (
            (db_incident.environment if db_incident else None)
            or metadata.get("environment")
            or parsed.get("environment")
            or _extract_tag_value(tags, "env:")
        )
        mem_severity = (
            (db_incident.severity if db_incident else None)
            or metadata.get("severity")
            or parsed.get("severity")
            or _extract_tag_value(tags, "severity:")
        )
        mem_category = (
            (db_incident.category if db_incident else None)
            or metadata.get("category")
            or parsed.get("category")
        )
        is_verified = bool(
            latest_resolution
            or mem.get("context") == "engineer_verified_incident_resolution"
            or "verified-resolution" in tags
        )

        feedback_accurate: bool | None = (
            latest_resolution.hypothesis_accurate
            if latest_resolution is not None
            else None
        )
        if feedback_accurate is None:
            if "feedback:confirmed-correct" in tags or metadata.get("hypothesis_accurate") == "true":
                feedback_accurate = True
            elif metadata.get("hypothesis_accurate") == "false":
                feedback_accurate = False

        hindsight_score = _extract_primary_score(mem.get("scores"))
        ranking_info = compute_memory_ranking_signals(
            mem_service=mem_service,
            mem_environment=mem_env,
            mem_severity=mem_severity,
            mem_category=mem_category,
            mem_text=mem.get("text", ""),
            is_verified=is_verified,
            feedback_accurate=feedback_accurate,
            hindsight_score=hindsight_score,
            incident_data=incident_data,
        )

        boost = 0.15 if feedback_accurate is True else (-0.10 if feedback_accurate is False else 0.0)

        mem_copy = dict(mem)
        mem_copy["_feedback_accurate"] = feedback_accurate
        mem_copy["_ranking_boost"] = boost
        mem_copy["_ranking_info"] = ranking_info
        ranked.append((ranking_info["sort_weight"], -idx, mem_copy))

    ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
    result: list[dict] = []
    for pos, (_, _, mem_copy) in enumerate(ranked, start=1):
        ranking_info = dict(mem_copy["_ranking_info"])
        ranking_info["rank_position"] = pos
        mem_copy["_ranking_info"] = ranking_info
        result.append(mem_copy)
    return result


def enrich_memory_explainability(
    memories: list[dict],
    *,
    incident_data: dict | None = None,
    ai_result: dict | None = None,
    query_text: str | None = None,
) -> list[dict]:
    """Attach factual explainability metadata to each recalled Hindsight memory."""
    if not memories:
        return []

    parsed_rows: list[tuple[dict, dict, str | None]] = []
    candidate_keys: set[str] = set()

    for mem in memories:
        metadata = mem.get("metadata") if isinstance(mem.get("metadata"), dict) else {}
        parsed = _parse_structured_memory_text(mem.get("text", ""))
        inc_key = metadata.get("incident_key") or parsed.get("incident_key")
        if not inc_key:
            key_match = _INCIDENT_KEY_RE.search(mem.get("document_id") or "") or _INCIDENT_KEY_RE.search(
                mem.get("text") or ""
            )
            if key_match:
                inc_key = key_match.group(1).upper()
        if isinstance(inc_key, str) and inc_key.strip():
            inc_key = inc_key.strip().upper()
            candidate_keys.add(inc_key)
        else:
            inc_key = None
        parsed_rows.append((mem, parsed, inc_key))

    incidents_by_key = _lookup_incidents_by_key(candidate_keys)

    target_service = (incident_data or {}).get("service_name", "") or ""
    target_env = (incident_data or {}).get("environment", "") or ""
    target_category = (incident_data or {}).get("category", "") or ""
    target_severity = (incident_data or {}).get("severity", "") or ""
    symptom_terms = _tokenize_terms(
        " ".join(
            filter(
                None,
                [
                    query_text,
                    (incident_data or {}).get("title"),
                    (incident_data or {}).get("symptoms"),
                ],
            )
        )
    )
    error_terms = _tokenize_terms((incident_data or {}).get("error_logs"))
    query_terms = symptom_terms | error_terms

    ai_text_blob = ""
    if ai_result:
        parts = [ai_result.get("summary") or ""]
        for item in ai_result.get("root_causes") or []:
            parts.append(item.get("cause") or item.get("title") or "")
            parts.extend(item.get("evidence") or [])
            parts.extend(item.get("supporting_historical_evidence") or [])
        for act in ai_result.get("recommended_actions") or []:
            parts.append(act.get("action") or "")
            parts.append(act.get("reason") or "")
        ai_text_blob = " ".join(parts).lower()

    enriched: list[dict] = []
    for mem, parsed, inc_key in parsed_rows:
        metadata = mem.get("metadata") if isinstance(mem.get("metadata"), dict) else {}
        tags = mem.get("tags") if isinstance(mem.get("tags"), list) else []
        db_incident = incidents_by_key.get(inc_key) if inc_key else None
        latest_resolution = (
            max(db_incident.resolutions, key=lambda r: (r.created_at, r.id))
            if db_incident and db_incident.resolutions
            else None
        )

        mem_service = (
            (db_incident.service_name if db_incident else None)
            or metadata.get("service_name")
            or parsed.get("service")
            or _extract_tag_value(tags, "service:")
        )
        mem_env = (
            (db_incident.environment if db_incident else None)
            or metadata.get("environment")
            or parsed.get("environment")
            or _extract_tag_value(tags, "env:")
        )
        mem_category = (
            (db_incident.category if db_incident else None)
            or metadata.get("category")
            or parsed.get("category")
        )
        mem_severity = (
            (db_incident.severity if db_incident else None)
            or metadata.get("severity")
            or parsed.get("severity")
            or _extract_tag_value(tags, "severity:")
        )

        historical_root_cause = (
            latest_resolution.confirmed_root_cause
            if latest_resolution
            else parsed.get("confirmed_root_cause")
        )
        verified_resolution = (
            latest_resolution.fix_applied if latest_resolution else parsed.get("fix_applied")
        )
        prevention_notes = (
            latest_resolution.prevention_notes
            if latest_resolution
            else parsed.get("prevention_notes")
        )
        verified_by = (
            latest_resolution.verified_by
            if latest_resolution
            else (metadata.get("verified_by") or parsed.get("verified_by"))
        )
        is_verified = bool(
            latest_resolution
            or mem.get("context") == "engineer_verified_incident_resolution"
            or "verified-resolution" in tags
        )

        historical_summary = (
            db_incident.symptoms
            if (db_incident and db_incident.symptoms)
            else (
                db_incident.title
                if (db_incident and db_incident.title)
                else (metadata.get("summary") or parsed.get("summary"))
            )
        )

        same_service = bool(
            target_service and mem_service and target_service.lower() == str(mem_service).lower()
        )
        same_env = bool(
            target_env and mem_env and target_env.lower() == str(mem_env).lower()
        )
        same_category = bool(
            target_category and mem_category and target_category.lower() == str(mem_category).lower()
        )
        same_severity = bool(
            target_severity and mem_severity and target_severity.lower() == str(mem_severity).lower()
        )

        mem_text_combined = " ".join(
            filter(
                None,
                [
                    mem.get("text", ""),
                    historical_summary or "",
                    historical_root_cause or "",
                    verified_resolution or "",
                ],
            )
        )
        mem_terms = _tokenize_terms(mem_text_combined)
        matching_error_signatures = sorted(error_terms & mem_terms)[:6]
        matching_symptoms = sorted(symptom_terms & mem_terms)[:6]
        shared_terms = sorted(query_terms & mem_terms)[:6]

        match_reasons: list[str] = []
        differences_from_current: list[str] = []

        if same_service:
            match_reasons.append(f"Exact service match: {mem_service}")
        elif target_service and mem_service:
            differences_from_current.append(
                f"Different service: current '{target_service}' vs historical '{mem_service}'"
            )

        if same_env:
            match_reasons.append(f"Same environment: {mem_env}")
        elif target_env and mem_env:
            differences_from_current.append(
                f"Different environment: current '{target_env}' vs historical '{mem_env}'"
            )

        if same_category:
            match_reasons.append(f"Same category: {mem_category}")
        elif target_category and mem_category:
            differences_from_current.append(
                f"Different category: current '{target_category}' vs historical '{mem_category}'"
            )

        if target_severity and mem_severity and not same_severity:
            differences_from_current.append(
                f"Different severity: current '{target_severity}' vs historical '{mem_severity}'"
            )

        if matching_error_signatures:
            match_reasons.append(
                f"Matching error/failure signatures: {', '.join(matching_error_signatures)}"
            )
        if matching_symptoms:
            match_reasons.append(
                f"Shared infrastructure/symptom signals: {', '.join(matching_symptoms)}"
            )
        elif shared_terms:
            match_reasons.append(f"Shared technical terms: {', '.join(shared_terms)}")

        if is_verified:
            match_reasons.append("Stored as an engineer-verified incident resolution")
        else:
            differences_from_current.append(
                "Historical record lacks engineer confirmation (cannot treat as proven fix)"
            )

        if db_incident is None:
            differences_from_current.append(
                "Source SQL incident details not present locally; relying on Hindsight memory snippet only"
            )

        if not match_reasons:
            match_reasons.append("Semantic match returned by Hindsight recall")

        raw_score = _extract_primary_score(mem.get("scores"))
        resolution_relevance = assess_resolution_relevance(
            same_service=same_service,
            same_environment=same_env,
            same_category=same_category,
            matching_error_signatures=matching_error_signatures,
            matching_symptoms=matching_symptoms,
            hindsight_score=raw_score,
            is_verified=is_verified,
            has_resolution=bool(verified_resolution),
        )

        influenced_investigation: bool | None = None
        influence_details: str | None = None
        if ai_result is not None:
            matched_signals: list[str] = []
            if inc_key and inc_key.lower() in ai_text_blob:
                matched_signals.append(f"AI output explicitly cites {inc_key}")
            doc_id = mem.get("document_id")
            if isinstance(doc_id, str) and doc_id.lower() in ai_text_blob:
                matched_signals.append(f"AI output cites document {doc_id}")
            if not matched_signals and (historical_root_cause or verified_resolution):
                ai_terms = _tokenize_terms(ai_text_blob)
                res_terms = _tokenize_terms(
                    f"{historical_root_cause or ''} {verified_resolution or ''}"
                )
                overlap = sorted(ai_terms & res_terms)
                if len(overlap) >= 2:
                    matched_signals.append(
                        f"AI hypotheses/actions align with historical resolution terms ({', '.join(overlap[:4])})"
                    )

            influenced_investigation = bool(matched_signals)
            influence_details = (
                "; ".join(matched_signals)
                if matched_signals
                else "Provided in Hindsight context to the model, though not explicitly cited in the generated output."
            )

        mem_copy = dict(mem)
        feedback_accurate = mem_copy.pop("_feedback_accurate", None)
        ranking_boost = mem_copy.pop("_ranking_boost", 0.0)
        ranking_info = mem_copy.pop("_ranking_info", None)
        if feedback_accurate is None and latest_resolution is not None:
            feedback_accurate = latest_resolution.hypothesis_accurate
        if feedback_accurate is True and "Confirmed accurate in prior resolution feedback" not in match_reasons:
            match_reasons.append("Confirmed accurate in prior engineer resolution feedback")
        if ranking_info is None:
            ranking_info = compute_memory_ranking_signals(
                mem_service=mem_service,
                mem_environment=mem_env,
                mem_severity=mem_severity,
                mem_category=mem_category,
                mem_text=mem.get("text", ""),
                is_verified=is_verified,
                feedback_accurate=feedback_accurate,
                hindsight_score=raw_score,
                incident_data=incident_data,
            )
            ranking_info["rank_position"] = len(enriched) + 1

        mem_copy["explainability"] = {
            "source_incident_id": db_incident.id if db_incident else None,
            "source_incident_key": inc_key,
            "source_incident_title": db_incident.title if db_incident else None,
            "historical_summary": historical_summary,
            "service_name": mem_service,
            "environment": mem_env,
            "category": mem_category,
            "severity": mem_severity,
            "verification_status": "engineer_verified" if is_verified else "unverified",
            "historical_root_cause": historical_root_cause,
            "verified_resolution": verified_resolution,
            "prevention_notes": prevention_notes if prevention_notes != "None recorded" else None,
            "verified_by": verified_by,
            "stored_in_hindsight": latest_resolution.stored_in_hindsight if latest_resolution else is_verified,
            "feedback_confirmed_accurate": feedback_accurate,
            "ranking_boost": ranking_boost,
            "ranking": ranking_info,
            "relevance_score": raw_score,
            "relevance_scores": mem.get("scores"),
            "match_reasons": match_reasons,
            "differences_from_current": differences_from_current,
            "resolution_relevance": resolution_relevance,
            "influenced_investigation": influenced_investigation,
            "influence_details": influence_details,
        }
        enriched.append(mem_copy)

    return enriched


def assess_resolution_relevance(
    *,
    same_service: bool,
    same_environment: bool,
    same_category: bool,
    matching_error_signatures: list[str],
    matching_symptoms: list[str],
    hindsight_score: float | None,
    is_verified: bool,
    has_resolution: bool,
) -> dict:
    """Evaluate whether a historical resolution is factually relevant without treating unverified notes as proven."""
    if not is_verified:
        return {
            "relevance_tier": "low",
            "is_applicable": False,
            "proven_fix_allowed": False,
            "advisory_status": "unverified_context_only",
            "rationale": "Historical note is not engineer-verified and must never be treated as a proven fix.",
            "signals": {
                "same_service": same_service,
                "same_environment": same_environment,
                "same_category": same_category,
                "matching_error_signatures": matching_error_signatures,
                "matching_symptoms": matching_symptoms,
                "hindsight_relevance_score": hindsight_score,
                "engineer_verified": False,
            },
        }

    strong_signals = 0
    if same_service:
        strong_signals += 2
    if same_category:
        strong_signals += 1
    if same_environment:
        strong_signals += 1
    if matching_error_signatures:
        strong_signals += 2
    if len(matching_symptoms) >= 2:
        strong_signals += 1
    if hindsight_score is not None and hindsight_score >= 0.7:
        strong_signals += 2
    elif hindsight_score is not None and hindsight_score >= 0.45:
        strong_signals += 1

    if strong_signals >= 4 and has_resolution:
        tier = "high"
    elif strong_signals >= 2 and has_resolution:
        tier = "moderate"
    else:
        tier = "low"

    is_applicable = bool(has_resolution and tier in {"high", "moderate"})
    return {
        "relevance_tier": tier,
        "is_applicable": is_applicable,
        "proven_fix_allowed": True,
        "advisory_status": (
            "relevant_verified_precedent"
            if is_applicable
            else "weak_or_partial_verified_match"
        ),
        "rationale": (
            "Engineer-verified resolution aligns with current service/error/symptom signals (still requires human validation)."
            if is_applicable
            else "Verified historical record shares limited signals with the current incident; verify applicability carefully."
        ),
        "signals": {
            "same_service": same_service,
            "same_environment": same_environment,
            "same_category": same_category,
            "matching_error_signatures": matching_error_signatures,
            "matching_symptoms": matching_symptoms,
            "hindsight_relevance_score": hindsight_score,
            "engineer_verified": True,
        },
    }


def build_structured_historical_context(
    memories: list[dict],
    *,
    incident_data: dict,
) -> list[dict]:
    """Convert raw recalled Hindsight memories into structured, non-fabricated historical context records."""
    enriched = enrich_memory_explainability(memories, incident_data=incident_data)
    contexts: list[dict] = []
    for item in enriched:
        exp = item.get("explainability") or {}
        contexts.append(
            {
                "historical_incident_id": exp.get("source_incident_id"),
                "historical_incident_key": exp.get("source_incident_key"),
                "historical_incident_summary": exp.get("historical_summary"),
                "service": exp.get("service_name"),
                "environment": exp.get("environment"),
                "severity": exp.get("severity"),
                "category": exp.get("category"),
                "previous_root_cause": exp.get("historical_root_cause"),
                "resolution_details": {
                    "fix_applied": exp.get("verified_resolution"),
                    "prevention_notes": exp.get("prevention_notes"),
                    "verified_by": exp.get("verified_by"),
                },
                "engineer_verification_status": exp.get("verification_status"),
                "memory_relevance_score": exp.get("relevance_score"),
                "similarity_reasons": exp.get("match_reasons") or [],
                "differences_from_current": exp.get("differences_from_current") or [],
                "resolution_relevance": exp.get("resolution_relevance"),
            }
        )
    return contexts
