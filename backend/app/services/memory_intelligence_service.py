"""Memory Intelligence Engine service for historical recall, root-cause clustering, and verified runbooks."""

from collections import Counter
import hashlib
import json
import re
import time
from flask import current_app
from sqlalchemy.orm import joinedload

from app.models.incident import Incident  # noqa: F401 - ensures relationship mapping loaded
from app.models.investigation import Investigation
from app.models.resolution import Resolution
from app.services import hindsight_service
from app.services.auth_service import resolve_active_organization_id
from app.utils.errors import ValidationError
from app.utils.sanitizer import is_secret_configured

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "when", "were",
    "have", "has", "been", "was", "are", "not", "but", "due", "under", "over",
    "after", "before", "caused", "cause", "using", "across", "during", "while",
})


def _stem_token(token: str) -> str:
    """Apply lightweight suffix normalization for clustering similar root-cause phrases."""
    for suffix in (
        "ions",
        "ion",
        "ated",
        "ation",
        "itions",
        "ition",
        "ment",
        "ness",
        "ing",
        "ed",
        "es",
        "s",
    ):
        if len(token) > len(suffix) + 3 and token.endswith(suffix):
            return token[: -len(suffix)]
    return token


def _root_cause_tokens(text: str) -> set[str]:
    raw = re.findall(r"[a-zA-Z0-9]{3,}", (text or "").lower())
    return {_stem_token(tok) for tok in raw if tok not in _STOPWORDS}


def _jaccard_similarity(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def _validate_optional_filter(value: object, field_name: str, max_len: int) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"Field '{field_name}' must be a string when provided.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        raise ValidationError(f"Field '{field_name}' must be at most {max_len} characters.")
    return cleaned


def recall_similar_incidents_query(
    query: object,
    *,
    service_name: object = None,
    environment: object = None,
    organization_id: int | None = None,
) -> dict:
    """Validate an engineer query, recall historical memories from Hindsight, and explain matches."""
    if not isinstance(query, str) or len(query.strip()) < 3:
        raise ValidationError(
            "Field 'query' is required and must contain at least 3 non-whitespace characters."
        )
    cleaned_query = query.strip()
    if len(cleaned_query) > 500:
        raise ValidationError("Field 'query' must be at most 500 characters.")

    clean_service = _validate_optional_filter(service_name, "service_name", 100)
    clean_env = _validate_optional_filter(environment, "environment", 50)

    org_id = resolve_active_organization_id(organization_id)
    start = time.perf_counter()
    search_result = hindsight_service.search_memories(
        query=cleaned_query,
        service_name=clean_service,
        environment=clean_env,
        organization_id=org_id,
    )
    latency_ms = int((time.perf_counter() - start) * 1000)

    enriched_memories = hindsight_service.enrich_memory_explainability(
        search_result["memories"],
        incident_data={
            "service_name": clean_service or "",
            "environment": clean_env or "",
        },
        query_text=cleaned_query,
    )

    return {
        "query": search_result["query"],
        "filters": {
            "service_name": clean_service,
            "environment": clean_env,
        },
        "hindsight_status": search_result["status"],
        "bank_id": search_result["bank_id"],
        "error": search_result["error"],
        "latency_ms": latency_ms,
        "count": len(enriched_memories),
        "memories": enriched_memories,
    }


def _build_root_cause_clusters(resolutions: list[Resolution]) -> list[dict]:
    """Cluster engineer-verified root causes by normalized text and keyword overlap."""
    clusters: list[dict] = []

    for res in resolutions:
        inc = res.incident
        tokens = _root_cause_tokens(res.confirmed_root_cause)
        norm_text = " ".join(sorted(tokens)) if tokens else res.confirmed_root_cause.strip().lower()

        best_cluster = None
        best_score = 0.0
        for cluster in clusters:
            if norm_text == cluster["norm_text"]:
                best_cluster = cluster
                best_score = 1.0
                break
            sim = _jaccard_similarity(tokens, cluster["tokens"])
            if sim >= 0.45 and sim > best_score:
                best_cluster = cluster
                best_score = sim

        entry = {
            "resolution": res,
            "incident": inc,
        }
        if best_cluster is not None:
            best_cluster["entries"].append(entry)
            best_cluster["tokens"] |= tokens
        else:
            clusters.append(
                {
                    "norm_text": norm_text,
                    "tokens": set(tokens),
                    "entries": [entry],
                }
            )

    grouped: list[dict] = []
    for cluster in clusters:
        entries = cluster["entries"]
        representative: Resolution = entries[0]["resolution"]
        group_hash = hashlib.sha1(
            representative.confirmed_root_cause.encode("utf-8")
        ).hexdigest()[:10]
        services = sorted(
            {e["incident"].service_name for e in entries if e["incident"] is not None}
        )
        environments = sorted(
            {e["incident"].environment for e in entries if e["incident"] is not None}
        )
        categories = sorted(
            {e["incident"].category for e in entries if e["incident"] is not None}
        )
        source_incidents = []
        seen_inc_ids: set[int] = set()
        for e in entries:
            inc = e["incident"]
            r = e["resolution"]
            if inc is None or inc.id in seen_inc_ids:
                continue
            seen_inc_ids.add(inc.id)
            source_incidents.append(
                {
                    "incident_id": inc.id,
                    "incident_key": inc.incident_key,
                    "title": inc.title,
                    "service_name": inc.service_name,
                    "environment": inc.environment,
                    "severity": inc.severity,
                    "verified_by": r.verified_by,
                    "stored_in_hindsight": r.stored_in_hindsight,
                    "resolved_at": inc.resolved_at.isoformat() if inc.resolved_at else None,
                }
            )

        grouped.append(
            {
                "group_id": f"rc-{group_hash}",
                "canonical_root_cause": representative.confirmed_root_cause,
                "fact_source": "engineer_verified",
                "recurrence_count": len(entries),
                "services": services,
                "environments": environments,
                "categories": categories,
                "synced_count": sum(1 for e in entries if e["resolution"].stored_in_hindsight),
                "source_incidents": source_incidents,
                "_entries": entries,
            }
        )

    grouped.sort(key=lambda item: (-item["recurrence_count"], item["canonical_root_cause"].lower()))
    return grouped


def _build_runbook_intelligence(clusters: list[dict]) -> list[dict]:
    """Build advisory runbook procedures strictly from verified resolution groups."""
    runbooks: list[dict] = []
    for cluster in clusters:
        entries = cluster["_entries"]
        procedures = []
        seen_fixes: set[str] = set()
        prevention_list: list[str] = []
        seen_prevention: set[str] = set()

        for entry in entries:
            res: Resolution = entry["resolution"]
            inc = entry["incident"]
            fix_clean = res.fix_applied.strip()
            if fix_clean and fix_clean.lower() not in seen_fixes:
                seen_fixes.add(fix_clean.lower())
                procedures.append(
                    {
                        "action": fix_clean,
                        "verified_by": res.verified_by,
                        "source_incident_id": inc.id if inc else None,
                        "source_incident_key": inc.incident_key if inc else None,
                        "stored_in_hindsight": res.stored_in_hindsight,
                    }
                )
            prev_clean = (res.prevention_notes or "").strip()
            if prev_clean and prev_clean.lower() not in seen_prevention:
                seen_prevention.add(prev_clean.lower())
                prevention_list.append(prev_clean)

        primary_service = (
            Counter(
                e["incident"].service_name for e in entries if e["incident"] is not None
            ).most_common(1)[0][0]
            if any(e["incident"] is not None for e in entries)
            else "general"
        )

        runbooks.append(
            {
                "runbook_id": f"rb-{cluster['group_id']}",
                "title": f"{primary_service}: {cluster['canonical_root_cause'][:90]}",
                "root_cause_pattern": cluster["canonical_root_cause"],
                "services": cluster["services"],
                "verified_occurrences": cluster["recurrence_count"],
                "procedures": procedures,
                "prevention_notes": prevention_list,
                "source_incidents": cluster["source_incidents"],
                "advisory_only": True,
                "guaranteed": False,
                "requires_human_approval": True,
                "disclaimer": (
                    "Generated strictly from verified past resolutions. "
                    "Verify applicability in the target environment before applying; fixes are not guaranteed."
                ),
            }
        )
    return runbooks


def get_memory_intelligence_overview(*, organization_id: int | None = None) -> dict:
    """Compute verified root-cause clusters, resolution comparison, runbooks, and memory metrics."""
    org_id = resolve_active_organization_id(organization_id)
    res_q = Resolution.query.options(joinedload(Resolution.incident))
    inv_q = Investigation.query.options(joinedload(Investigation.incident))
    if org_id is not None:
        res_q = res_q.filter(Resolution.organization_id == org_id)
        inv_q = inv_q.filter(Investigation.organization_id == org_id)

    resolutions = res_q.order_by(Resolution.created_at.desc(), Resolution.id.desc()).all()
    investigations = inv_q.order_by(
        Investigation.created_at.desc(), Investigation.id.desc()
    ).all()

    clusters = _build_root_cause_clusters(resolutions)
    runbook_recommendations = _build_runbook_intelligence(clusters)

    # Remove internal _entries list before returning public payload
    root_cause_groups = [
        {k: v for k, v in cluster.items() if k != "_entries"} for cluster in clusters
    ]

    verified_resolutions = []
    for res in resolutions:
        inc = res.incident
        verified_resolutions.append(
            {
                "id": res.id,
                "incident_id": res.incident_id,
                "incident_key": inc.incident_key if inc else None,
                "incident_title": inc.title if inc else None,
                "service_name": inc.service_name if inc else None,
                "environment": inc.environment if inc else None,
                "severity": inc.severity if inc else None,
                "category": inc.category if inc else None,
                "confirmed_root_cause": res.confirmed_root_cause,
                "fix_applied": res.fix_applied,
                "prevention_notes": res.prevention_notes,
                "verified_by": res.verified_by,
                "stored_in_hindsight": res.stored_in_hindsight,
                "sync_status": "synced" if res.stored_in_hindsight else "pending_or_failed",
                "created_at": res.created_at.isoformat() if res.created_at else None,
            }
        )

    unverified_hypotheses_count = 0
    investigations_with_hindsight = 0
    for inv in investigations:
        if inv.hindsight_status == "used":
            investigations_with_hindsight += 1
        try:
            parsed_causes = json.loads(inv.root_causes_json or "[]")
            if isinstance(parsed_causes, list):
                unverified_hypotheses_count += len(parsed_causes)
        except json.JSONDecodeError:
            pass

    synced_count = sum(1 for res in resolutions if res.stored_in_hindsight)

    return {
        "metrics": {
            "total_verified_resolutions": len(resolutions),
            "synced_to_hindsight": synced_count,
            "pending_or_failed_sync": len(resolutions) - synced_count,
            "unique_root_cause_patterns": len(root_cause_groups),
            "total_investigations": len(investigations),
            "investigations_with_hindsight": investigations_with_hindsight,
            "unverified_ai_hypotheses_count": unverified_hypotheses_count,
            "hindsight_configured": is_secret_configured(
                current_app.config.get("HINDSIGHT_API_KEY", "")
            ),
            "hindsight_bank_id": (
                hindsight_service.resolve_isolated_bank_id(organization_id=org_id)[0]
                or current_app.config.get("HINDSIGHT_BANK_ID", "incidentmind-incidents")
            ),
        },
        "distinction_notice": (
            "Root cause intelligence and runbooks below are derived exclusively from "
            "engineer-verified resolutions stored in SQL and synchronized to Hindsight Cloud. "
            "Unverified AI investigation hypotheses are never promoted as confirmed facts or retained in memory."
        ),
        "root_cause_groups": root_cause_groups,
        "verified_resolutions": verified_resolutions,
        "runbook_intelligence": runbook_recommendations,
    }


def detect_recurring_pattern(incident: Incident) -> dict | None:
    """Detect if an incident matches 2+ past verified resolutions with the same root cause.

    Advisory only — never recommends or executes automated production commands.
    """
    res_q = Resolution.query.options(joinedload(Resolution.incident)).filter(
        Resolution.incident_id != incident.id
    )
    if incident.organization_id is not None:
        res_q = res_q.filter(Resolution.organization_id == incident.organization_id)
    past_resolutions = (
        res_q.order_by(Resolution.created_at.desc(), Resolution.id.desc()).all()
    )
    if len(past_resolutions) < 2:
        return None

    clusters = _build_root_cause_clusters(past_resolutions)
    recurring_clusters = [c for c in clusters if c["recurrence_count"] >= 2]
    if not recurring_clusters:
        return None

    inc_tokens = _root_cause_tokens(
        " ".join(
            filter(
                None,
                [
                    incident.title,
                    incident.symptoms,
                    incident.error_logs or "",
                ],
            )
        )
    )
    if not inc_tokens:
        return None

    best_cluster: dict | None = None
    best_score = 0.0

    for cluster in recurring_clusters:
        cluster_tokens = _root_cause_tokens(cluster["canonical_root_cause"])
        for entry in cluster["_entries"]:
            res_entry = entry.get("resolution")
            if res_entry is not None:
                cluster_tokens |= _root_cause_tokens(res_entry.confirmed_root_cause)
            past_inc = entry.get("incident")
            if past_inc is not None:
                cluster_tokens |= _root_cause_tokens(
                    f"{past_inc.title} {past_inc.symptoms}"
                )

        overlap = inc_tokens & cluster_tokens
        if len(overlap) < 2:
            continue

        service_match = incident.service_name in cluster["services"]
        category_match = incident.category in cluster["categories"]
        similarity = _jaccard_similarity(inc_tokens, cluster_tokens)
        weighted_score = (
            similarity
            + (0.2 if service_match else 0.0)
            + (0.15 if category_match else 0.0)
            + min(len(overlap), 5) * 0.04
        )
        if weighted_score >= 0.25 and weighted_score > best_score:
            best_score = weighted_score
            best_cluster = cluster

    if best_cluster is None:
        return None

    historical_fixes: list[dict] = []
    seen_fixes: set[str] = set()
    for entry in best_cluster["_entries"]:
        res: Resolution = entry["resolution"]
        past_inc = entry["incident"]
        cleaned = res.fix_applied.strip()
        if cleaned and cleaned.lower() not in seen_fixes:
            seen_fixes.add(cleaned.lower())
            historical_fixes.append(
                {
                    "fix_applied": cleaned,
                    "incident_id": past_inc.id if past_inc else None,
                    "incident_key": past_inc.incident_key if past_inc else None,
                    "verified_by": res.verified_by,
                    "stored_in_hindsight": res.stored_in_hindsight,
                }
            )

    return {
        "detected": True,
        "matched_root_cause": best_cluster["canonical_root_cause"],
        "recurrence_count": best_cluster["recurrence_count"],
        "services": best_cluster["services"],
        "matching_incidents": best_cluster["source_incidents"],
        "historical_fixes": historical_fixes,
        "advisory_only": True,
        "requires_approval": True,
    }
