"""Phase 6.3 intelligence engines: Memory Ranking, Evidence Correlation, and Adaptive Confidence."""

from __future__ import annotations

import re

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "from", "that", "this", "into", "when", "were",
    "have", "has", "been", "was", "are", "not", "but", "due", "under", "over",
    "after", "before", "error", "incident", "service", "issue", "line", "file",
})


def _tokens(text: str | None) -> set[str]:
    if not text:
        return set()
    return {
        tok
        for tok in re.findall(r"[a-zA-Z0-9_-]{3,}", text.lower())
        if tok not in _STOPWORDS
    }


def _dedupe(items: list[str], limit: int = 10) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in items:
        if not isinstance(raw, str):
            continue
        cleaned = raw.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            out.append(cleaned)
            if len(out) >= limit:
                break
    return out


def compute_memory_ranking_signals(
    *,
    mem_service: str | None,
    mem_environment: str | None,
    mem_severity: str | None,
    mem_category: str | None,
    mem_text: str,
    is_verified: bool,
    feedback_accurate: bool | None,
    hindsight_score: float | None,
    incident_data: dict | None,
) -> dict:
    """Evaluate multi-signal ranking weight and human-readable ranking factors without inventing scores."""
    target_service = str((incident_data or {}).get("service_name") or "").strip().lower()
    target_env = str((incident_data or {}).get("environment") or "").strip().lower()
    target_severity = str((incident_data or {}).get("severity") or "").strip().lower()
    target_category = str((incident_data or {}).get("category") or "").strip().lower()

    norm_service = str(mem_service or "").strip().lower()
    norm_env = str(mem_environment or "").strip().lower()
    norm_severity = str(mem_severity or "").strip().lower()
    norm_category = str(mem_category or "").strip().lower()

    same_service = bool(target_service and norm_service and target_service == norm_service)
    same_environment = bool(target_env and norm_env and target_env == norm_env)
    same_severity = bool(target_severity and norm_severity and target_severity == norm_severity)
    same_category = bool(target_category and norm_category and target_category == norm_category)

    mem_terms = _tokens(mem_text)
    error_terms = _tokens((incident_data or {}).get("error_logs"))
    symptom_terms = _tokens(
        f"{(incident_data or {}).get('title', '')} {(incident_data or {}).get('symptoms', '')}"
    )
    matched_errors = sorted(error_terms & mem_terms)[:5]
    matched_symptoms = sorted(symptom_terms & mem_terms)[:5]

    factors: list[str] = []
    weight = 0.0

    # Hindsight semantic score contributes only when returned by Hindsight (never fabricated)
    if hindsight_score is not None:
        weight += max(0.0, min(1.0, hindsight_score)) * 4.0
        factors.append(f"Hindsight semantic score: {hindsight_score:.2f}")
    else:
        factors.append("Hindsight numeric score unavailable; ranked by domain signals & return order")

    if same_service:
        weight += 2.5
        factors.append(f"Exact service match ({mem_service})")
    if matched_errors:
        weight += min(len(matched_errors), 3) * 0.8
        factors.append(f"Matching error signature ({', '.join(matched_errors[:3])})")
    if same_category:
        weight += 1.2
        factors.append(f"Same category ({mem_category})")
    if same_environment:
        weight += 1.0
        factors.append(f"Same environment ({mem_environment})")
    if same_severity:
        weight += 0.5
        factors.append(f"Matching severity ({mem_severity})")
    if matched_symptoms:
        weight += min(len(matched_symptoms), 3) * 0.4
        factors.append(f"Shared symptom signals ({', '.join(matched_symptoms[:3])})")

    has_domain_alignment = bool(
        same_service
        or matched_errors
        or same_category
        or len(matched_symptoms) >= 2
        or (hindsight_score is not None and hindsight_score >= 0.55)
    )

    # Prioritize verified resolutions ONLY when genuinely relevant to the target incident
    if is_verified and has_domain_alignment:
        weight += 2.0
        factors.append("Engineer-verified resolution (prioritized due to domain alignment)")
    elif is_verified:
        weight += 0.3
        factors.append("Engineer-verified resolution (weak alignment to current incident)")
    else:
        weight -= 0.5
        factors.append("Unverified historical record (deprioritized vs verified fixes)")

    if feedback_accurate is True:
        weight += 1.2
        factors.append("Confirmed accurate in prior engineer feedback")
    elif feedback_accurate is False:
        weight -= 1.0
        factors.append("Marked inaccurate in prior engineer feedback (downranked)")

    tier = "primary" if weight >= 5.5 else ("secondary" if weight >= 2.5 else "reference")

    return {
        "sort_weight": round(weight, 4),
        "ranking_tier": tier,
        "ranking_factors": factors,
        "hindsight_score_provided": hindsight_score is not None,
        "signals_matched": {
            "service": same_service,
            "severity": same_severity,
            "environment": same_environment,
            "category": same_category,
            "error_signatures": matched_errors,
            "symptom_terms": matched_symptoms,
            "verified_resolution": is_verified,
            "feedback_accurate": feedback_accurate,
        },
    }


def correlate_incident_evidence(
    *,
    incident_data: dict,
    structured_contexts: list[dict],
    enriched_memories: list[dict],
    analysis: dict,
    hindsight_status: str,
) -> dict:
    """Correlate current logs, symptoms, service metadata, and historical context into observed vs inferred signals."""
    observed_facts: list[str] = [
        (
            f"Observed telemetry scope: service={incident_data['service_name']}, "
            f"environment={incident_data['environment']}, severity={incident_data['severity']}, "
            f"category={incident_data['category']}"
        ),
        f"Observed symptoms: {incident_data['symptoms'][:220]}",
    ]
    raw_logs = (incident_data.get("error_logs") or "").strip()
    if raw_logs:
        for line in raw_logs.splitlines()[:3]:
            cleaned_line = line.strip()
            if cleaned_line:
                observed_facts.append(f"Observed log line: {cleaned_line[:200]}")

    supporting_correlations: list[str] = []
    contradictory_signals: list[str] = []
    inferred_relationships: list[str] = []

    for ctx in structured_contexts:
        key = ctx.get("historical_incident_key") or "Historical record"
        rel = ctx.get("resolution_relevance") or {}
        signals = rel.get("signals") or {}
        verified = ctx.get("engineer_verification_status") == "engineer_verified"

        if verified and rel.get("is_applicable"):
            matched_bits: list[str] = []
            if signals.get("same_service"):
                matched_bits.append("same service")
            if signals.get("matching_error_signatures"):
                matched_bits.append(
                    f"shared error terms ({', '.join(signals['matching_error_signatures'][:3])})"
                )
            if signals.get("same_category"):
                matched_bits.append("same category")
            supporting_correlations.append(
                f"Historical verified precedent {key} correlates on {', '.join(matched_bits) or 'semantic signature'}."
            )
        elif not verified:
            contradictory_signals.append(
                f"{key} lacks engineer verification and cannot validate root-cause causality."
            )

        for diff in ctx.get("differences_from_current") or []:
            if diff.startswith("Different "):
                contradictory_signals.append(f"{key}: {diff}")

    for rc in analysis.get("root_causes") or []:
        title = rc.get("title") or rc.get("cause") or "Hypothesis"
        conf_pct = round(float(rc.get("confidence", 0.0)) * 100)
        inferred_relationships.append(
            f"Inferred hypothesis ({conf_pct}%): {title}"
        )
        for cur in rc.get("supporting_current_evidence") or []:
            observed_facts.append(f"Current signal cited: {cur}")
        for hist in rc.get("supporting_historical_evidence") or []:
            supporting_correlations.append(f"Historical correlation cited: {hist}")
        for against in rc.get("evidence_against") or []:
            contradictory_signals.append(f"Counter-evidence ({title}): {against}")

    missing_evidence: list[str] = list(analysis.get("missing_evidence") or [])
    if not raw_logs:
        missing_evidence.append(
            "No error logs or stack traces supplied in incident telemetry."
        )
    if hindsight_status == "skipped":
        missing_evidence.append("Historical memory recall was disabled (Memory: OFF).")
    elif hindsight_status == "unavailable":
        missing_evidence.append("Hindsight Cloud was unavailable during investigation.")
    elif not enriched_memories:
        missing_evidence.append("No matching historical incidents found in Hindsight Cloud.")
    elif not any(
        (m.get("explainability") or {}).get("verification_status") == "engineer_verified"
        and ((m.get("explainability") or {}).get("resolution_relevance") or {}).get("is_applicable")
        for m in enriched_memories
    ):
        missing_evidence.append(
            "No engineer-verified historical precedent strongly matches this service and signature."
        )

    return {
        "observed_facts": _dedupe(observed_facts, limit=8),
        "supporting_correlations": _dedupe(supporting_correlations, limit=8),
        "contradictory_signals": _dedupe(contradictory_signals, limit=8),
        "inferred_relationships": _dedupe(inferred_relationships, limit=6),
        "missing_evidence": _dedupe(missing_evidence, limit=8),
    }


def assess_adaptive_confidence(
    *,
    analysis: dict,
    incident_data: dict,
    correlation_report: dict,
    structured_contexts: list[dict],
) -> dict:
    """Evaluate confidence calibration quality using evidence strength, contradictions, and missing signals."""
    root_causes = analysis.get("root_causes") or []
    top_rc = root_causes[0] if root_causes else {}
    reported_conf = float(top_rc.get("confidence", 0.0))

    has_logs = bool((incident_data.get("error_logs") or "").strip())
    verified_applicable = sum(
        1
        for ctx in structured_contexts
        if ctx.get("engineer_verification_status") == "engineer_verified"
        and (ctx.get("resolution_relevance") or {}).get("is_applicable")
    )
    contradictions = correlation_report.get("contradictory_signals") or []
    missing_items = correlation_report.get("missing_evidence") or []
    independent_obs = len(
        _dedupe(
            (top_rc.get("supporting_current_evidence") or [])
            + (top_rc.get("supporting_historical_evidence") or [])
            + (top_rc.get("evidence") or [])
            + (correlation_report.get("observed_facts") or []),
            limit=16,
        )
    )

    factor_breakdown: list[str] = []
    if has_logs:
        factor_breakdown.append("Current error logs/stack trace supplied (+evidence quality)")
    else:
        factor_breakdown.append("No error logs supplied (-reduces causal certainty)")

    if verified_applicable > 0:
        factor_breakdown.append(
            f"{verified_applicable} applicable engineer-verified historical precedent(s) corroborate pattern (+)"
        )
    else:
        factor_breakdown.append(
            "No applicable engineer-verified historical precedent (+requires fresh verification)"
        )

    factor_breakdown.append(
        f"{independent_obs} distinct observation/correlation signal(s) evaluated"
    )

    if contradictions:
        factor_breakdown.append(
            f"{len(contradictions)} contradictory/difference signal(s) temper confidence (-)"
        )
    if missing_items:
        factor_breakdown.append(
            f"{len(missing_items)} missing telemetry/context gap(s) identified (-)"
        )

    if has_logs and verified_applicable > 0 and not contradictions:
        evidence_strength = "strong"
    elif has_logs or verified_applicable > 0:
        evidence_strength = "moderate"
    else:
        evidence_strength = "limited"

    if contradictions and not has_logs:
        calibration_status = "tempered_by_contradictions"
    elif missing_items and not has_logs and verified_applicable == 0:
        calibration_status = "cautioned_missing_telemetry"
    elif contradictions:
        calibration_status = "tempered_by_contradictions"
    else:
        calibration_status = "calibrated"

    # Compute an objective ceiling check — flag overconfidence when telemetry/history are thin
    if not has_logs and verified_applicable == 0 and reported_conf > 0.65:
        factor_breakdown.append(
            f"Caution: model reported {round(reported_conf * 100)}% despite missing logs and verified history"
        )

    top_reasoning = (
        str(top_rc.get("confidence_reasoning") or "").strip()
        or (
            f"Assessment is {evidence_strength} ({calibration_status}): "
            f"{independent_obs} observation(s), {verified_applicable} verified precedent(s), "
            f"{len(contradictions)} contradiction(s), and {len(missing_items)} missing signal(s)."
        )
    )

    return {
        "evidence_strength": evidence_strength,
        "calibration_status": calibration_status,
        "has_error_logs": has_logs,
        "independent_observations_count": independent_obs,
        "relevant_verified_precedents": verified_applicable,
        "contradictory_signals_count": len(contradictions),
        "insufficient_evidence_flags": missing_items,
        "factor_breakdown": factor_breakdown,
        "top_confidence_reasoning": top_reasoning,
    }
