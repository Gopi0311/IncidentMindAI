"""Orchestrates AI incident investigation and engineer-verified memory retention."""

import json
import time
from flask import current_app, g, has_request_context

from app.extensions import db
from app.models import Investigation, Resolution
from app.models.incident import utc_now
from app.services import (
    activity_service,
    audit_service,
    collaboration_service,
    groq_service,
    hindsight_service,
)
from app.services.incident_service import get_incident_by_id
from app.services.intelligence_engines import (
    assess_adaptive_confidence,
    correlate_incident_evidence,
)
from app.utils.errors import ApiError, NotFoundError, ValidationError
from app.utils.sanitizer import redact_secrets, sanitize_log_snippet


def _require_non_empty_str(
    payload: dict, field: str, min_len: int = 1, max_len: int | None = None
) -> str:
    """Validate a required string field for resolution submission."""
    value = payload.get(field)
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


def _dedupe_str_list(items: list[str], limit: int = 8) -> list[str]:
    seen: set[str] = set()
    output: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            output.append(cleaned)
            if len(output) >= limit:
                break
    return output


def _build_investigation_meta(
    *,
    analysis: dict,
    incident_data: dict,
    structured_contexts: list[dict],
    enriched_memories: list[dict],
    hindsight_status: str,
) -> dict:
    """Assemble factual explainability, historical comparison, and confidence quality assessment."""
    ai_comp = analysis.get("historical_comparison")
    ai_comp_dict = ai_comp if isinstance(ai_comp, dict) else {}

    factual_similarities: list[str] = []
    factual_differences: list[str] = []
    for ctx in structured_contexts:
        factual_similarities.extend(ctx.get("similarity_reasons") or [])
        factual_differences.extend(ctx.get("differences_from_current") or [])

    similarities = _dedupe_str_list(
        (ai_comp_dict.get("similarities") or []) + factual_similarities
    )
    differences = _dedupe_str_list(
        (ai_comp_dict.get("differences") or []) + factual_differences
    )

    if not structured_contexts:
        comparison_notes = (
            "No historical memories were available to compare against this incident."
            if hindsight_status in {"unavailable", "skipped"}
            else "No relevant historical incidents matched this incident in Hindsight memory."
        )
    else:
        comparison_notes = (
            str(ai_comp_dict.get("notes") or "").strip()
            or f"Compared current telemetry against {len(structured_contexts)} historical incident memory record(s)."
        )

    historical_comparison = {
        "similarities": similarities,
        "differences": differences,
        "notes": comparison_notes,
    }

    current_signals = [
        f"{incident_data['service_name']} ({incident_data['environment']}) · severity={incident_data['severity']} · category={incident_data['category']}",
        f"Symptoms: {incident_data['symptoms'][:160]}",
    ]
    if incident_data.get("error_logs"):
        first_log_line = incident_data["error_logs"].splitlines()[0][:160]
        current_signals.append(f"Error telemetry: {first_log_line}")
    for rc in analysis.get("root_causes") or []:
        current_signals.extend(rc.get("supporting_current_evidence") or [])
        if not rc.get("supporting_current_evidence"):
            current_signals.extend(rc.get("evidence") or [])

    ai_why = analysis.get("why_recommended")
    ai_why_dict = ai_why if isinstance(ai_why, dict) else {}
    current_signals = _dedupe_str_list(
        (ai_why_dict.get("current_signals") or []) + current_signals,
        limit=6,
    )

    historical_incidents_considered = []
    verified_influenced = False
    relevant_verified_count = 0
    for mem in enriched_memories:
        exp = mem.get("explainability") or {}
        rel = exp.get("resolution_relevance") or {}
        is_ver = exp.get("verification_status") == "engineer_verified"
        if is_ver and rel.get("is_applicable"):
            relevant_verified_count += 1
        if is_ver and exp.get("influenced_investigation") is True:
            verified_influenced = True
        historical_incidents_considered.append(
            {
                "incident_id": exp.get("source_incident_id"),
                "incident_key": exp.get("source_incident_key") or mem.get("document_id") or "Historical snippet",
                "verification_status": exp.get("verification_status") or "unverified",
                "relevance_tier": rel.get("relevance_tier") or "low",
                "applicable": bool(rel.get("is_applicable")),
                "influenced": exp.get("influenced_investigation"),
            }
        )

    missing_evidence: list[str] = list(analysis.get("missing_evidence") or [])
    if isinstance(ai_why_dict.get("missing_evidence"), list):
        missing_evidence.extend(ai_why_dict["missing_evidence"])
    if not incident_data.get("error_logs"):
        missing_evidence.append(
            "No error logs or stack trace were supplied for this incident."
        )
    if hindsight_status == "skipped":
        missing_evidence.append(
            "Historical memory recall was turned OFF for this run."
        )
    elif hindsight_status == "unavailable":
        missing_evidence.append(
            "Hindsight Cloud recall was unavailable; historical precedent could not be checked."
        )
    elif not enriched_memories:
        missing_evidence.append(
            "No matching historical incidents or verified resolutions were found in Hindsight."
        )
    elif relevant_verified_count == 0:
        missing_evidence.append(
            "No high/moderate-relevance engineer-verified historical resolution matched this incident."
        )
    missing_evidence = _dedupe_str_list(missing_evidence, limit=8)

    # Phase 6.3 Evidence Correlation & Adaptive Confidence Engines
    evidence_correlation = correlate_incident_evidence(
        incident_data=incident_data,
        structured_contexts=structured_contexts,
        enriched_memories=enriched_memories,
        analysis=analysis,
        hindsight_status=hindsight_status,
    )
    missing_evidence = _dedupe_str_list(
        missing_evidence + (evidence_correlation.get("missing_evidence") or []),
        limit=8,
    )
    confidence_assessment = assess_adaptive_confidence(
        analysis=analysis,
        incident_data=incident_data,
        correlation_report=evidence_correlation,
        structured_contexts=structured_contexts,
    )

    if ai_why_dict.get("summary"):
        why_summary = str(ai_why_dict["summary"]).strip()
    elif verified_influenced:
        why_summary = (
            "Recommendations combine current incident signals with applicable engineer-verified historical "
            "resolutions from Hindsight Cloud, bounded by differences and missing telemetry."
        )
    elif enriched_memories:
        why_summary = (
            "Historical records were inspected alongside current signals, but no verified historical fix directly "
            "governed the recommendation without independent validation."
        )
    else:
        why_summary = (
            "Recommendations are derived strictly from the supplied symptoms and error telemetry because no useful "
            "verified historical precedent was available."
        )

    why_recommended = {
        "current_signals": current_signals,
        "historical_incidents_considered": historical_incidents_considered,
        "verified_resolution_influenced": verified_influenced,
        "missing_evidence": missing_evidence,
        "summary": why_summary,
    }

    return {
        "historical_comparison": historical_comparison,
        "why_recommended": why_recommended,
        "confidence_assessment": confidence_assessment,
        "evidence_correlation": evidence_correlation,
        "missing_evidence": missing_evidence,
    }


def investigate_incident(incident_id: int, *, use_memory: bool = True) -> dict:
    """Run the end-to-end AI investigation workflow for a stored incident.

    1. Load incident from SQLite and validate minimum diagnostic context.
    2. Sanitize symptoms and error logs (redact secrets).
    3. Recall relevant historical memories from Hindsight Cloud unless use_memory=False.
    4. Analyze incident + recalled memories with Groq (fails safely without fake saves).
    5. Persist the validated Investigation record and return structured metadata.
    """
    total_start = time.perf_counter()
    incident = get_incident_by_id(incident_id)

    if (
        not incident.title
        or len(incident.title.strip()) < 3
        or not incident.service_name
        or len(incident.service_name.strip()) < 2
        or not incident.symptoms
        or len(incident.symptoms.strip()) < 5
    ):
        raise ValidationError(
            "Incident does not have sufficient title, service, and symptom details for investigation."
        )

    sanitize_start = time.perf_counter()
    sanitized_incident = {
        "incident_key": incident.incident_key,
        "title": redact_secrets(incident.title),
        "service_name": incident.service_name,
        "environment": incident.environment,
        "severity": incident.severity,
        "category": incident.category,
        "symptoms": redact_secrets(incident.symptoms),
        "error_logs": sanitize_log_snippet(incident.error_logs),
    }
    sanitize_ms = int((time.perf_counter() - sanitize_start) * 1000)

    run_event_ids: list[int] = []
    sanitized_event = activity_service.record_activity_event(
        incident_id=incident.id,
        event_type="input_sanitized",
        event_title="Incident input sanitized",
        description=(
            f"Redacted potential credentials and normalized telemetry for {incident.incident_key}."
        ),
        status="success",
        duration_ms=sanitize_ms,
        metadata={
            "incident_key": incident.incident_key,
            "service_name": incident.service_name,
            "has_error_logs": bool(sanitized_incident["error_logs"]),
            "memory_enabled": use_memory,
        },
    )
    run_event_ids.append(sanitized_event.id)

    limitations: list[str] = []
    structured_contexts: list[dict] = []
    bank_id_cfg = (
        hindsight_service.resolve_isolated_bank_id(organization_id=incident.organization_id)[0]
        or "unconfigured"
    )
    if use_memory:
        recall_started = activity_service.record_activity_event(
            incident_id=incident.id,
            organization_id=incident.organization_id,
            event_type="memory_recall_started",
            event_title="Memory recall started",
            description="Querying Hindsight Cloud for similar verified historical incidents.",
            status="running",
            metadata={"bank_id": bank_id_cfg, "service_name": incident.service_name},
        )
        run_event_ids.append(recall_started.id)

        hs_start = time.perf_counter()
        recall_result = hindsight_service.recall_similar_incidents(
            sanitized_incident, organization_id=incident.organization_id
        )
        hindsight_ms = int((time.perf_counter() - hs_start) * 1000)

        if recall_result["status"] != "used":
            reason = recall_result.get("error") or "Hindsight Cloud unavailable."
            activity_service.update_activity_event_status(
                recall_started.id, "failed", duration_ms=hindsight_ms
            )
            recall_completed = activity_service.record_activity_event(
                incident_id=incident.id,
                event_type="memory_recall_completed",
                event_title="Memory recall unavailable",
                description=(
                    f"Hindsight recall failed ({redact_secrets(str(reason))}); continuing without historical memory."
                ),
                status="failed",
                duration_ms=hindsight_ms,
                metadata={
                    "bank_id": recall_result["bank_id"],
                    "recalled_count": 0,
                    "hindsight_status": recall_result["status"],
                    "error": reason,
                },
            )
            run_event_ids.append(recall_completed.id)

            rank_skipped = activity_service.record_activity_event(
                incident_id=incident.id,
                event_type="memory_ranking_completed",
                event_title="Memory ranking skipped",
                description="Skipped memory ranking because Hindsight recall was unavailable.",
                status="skipped",
                duration_ms=0,
                metadata={"ranked_count": 0},
            )
            run_event_ids.append(rank_skipped.id)
            limitations.append(
                f"Historical memory recall was unavailable ({reason}); analysis ran without past incident context."
            )
        else:
            activity_service.update_activity_event_status(
                recall_started.id, "success", duration_ms=hindsight_ms
            )
            recalled_count = len(recall_result["memories"])
            recall_completed = activity_service.record_activity_event(
                incident_id=incident.id,
                event_type="memory_recall_completed",
                event_title="Memory recall completed",
                description=(
                    f"Retrieved {recalled_count} relevant historical memory item(s) from Hindsight Cloud."
                ),
                status="success",
                duration_ms=hindsight_ms,
                metadata={
                    "bank_id": recall_result["bank_id"],
                    "recalled_count": recalled_count,
                    "hindsight_status": recall_result["status"],
                },
            )
            run_event_ids.append(recall_completed.id)

            if recall_result["memories"]:
                rank_start = time.perf_counter()
                structured_contexts = hindsight_service.build_structured_historical_context(
                    recall_result["memories"],
                    incident_data=sanitized_incident,
                )
                rank_ms = int((time.perf_counter() - rank_start) * 1000)
                rank_completed = activity_service.record_activity_event(
                    incident_id=incident.id,
                    event_type="memory_ranking_completed",
                    event_title="Memory ranking completed",
                    description=(
                        f"Ranked {len(structured_contexts)} historical incident context(s) by service, signature, and verification."
                    ),
                    status="success",
                    duration_ms=rank_ms,
                    metadata={"ranked_count": len(structured_contexts)},
                )
                run_event_ids.append(rank_completed.id)
            else:
                rank_skipped = activity_service.record_activity_event(
                    incident_id=incident.id,
                    event_type="memory_ranking_completed",
                    event_title="Memory ranking skipped",
                    description="No relevant historical memories were returned to rank.",
                    status="skipped",
                    duration_ms=0,
                    metadata={"ranked_count": 0},
                )
                run_event_ids.append(rank_skipped.id)
    else:
        recall_result = {
            "status": "skipped",
            "bank_id": bank_id_cfg,
            "memories": [],
            "error": None,
        }
        hindsight_ms = 0
        recall_skipped = activity_service.record_activity_event(
            incident_id=incident.id,
            event_type="memory_recall_completed",
            event_title="Memory recall skipped",
            description="Skipped Hindsight recall because Memory: OFF baseline mode was requested.",
            status="skipped",
            duration_ms=0,
            metadata={"memory_enabled": False, "recalled_count": 0},
        )
        run_event_ids.append(recall_skipped.id)
        rank_skipped = activity_service.record_activity_event(
            incident_id=incident.id,
            event_type="memory_ranking_completed",
            event_title="Memory ranking skipped",
            description="Skipped memory ranking in Memory: OFF baseline mode.",
            status="skipped",
            duration_ms=0,
            metadata={"memory_enabled": False, "ranked_count": 0},
        )
        run_event_ids.append(rank_skipped.id)
        limitations.append(
            "Memory recall was disabled for this baseline run (Memory: OFF)."
        )

    groq_started = activity_service.record_activity_event(
        incident_id=incident.id,
        event_type="groq_analysis_started",
        event_title="Groq AI analysis started",
        description="Analyzing sanitized incident telemetry and ranked historical context.",
        status="running",
        metadata={
            "configured_model": current_app.config.get(
                "GROQ_MODEL", "llama-3.3-70b-versatile"
            ),
            "memory_enabled": use_memory,
            "historical_contexts_count": len(structured_contexts),
        },
    )
    run_event_ids.append(groq_started.id)

    groq_start = time.perf_counter()
    try:
        analysis, model_used = groq_service.analyze_incident(
            incident_data=sanitized_incident,
            recalled_memories=structured_contexts or recall_result["memories"],
            hindsight_status=recall_result["status"],
        )
    except Exception as exc:
        groq_ms = int((time.perf_counter() - groq_start) * 1000)
        total_ms = int((time.perf_counter() - total_start) * 1000)
        safe_error = (
            exc.message
            if isinstance(exc, ApiError)
            else "Groq AI investigation failed due to an unexpected error."
        )
        activity_service.update_activity_event_status(
            groq_started.id, "failed", duration_ms=groq_ms
        )
        activity_service.record_activity_event(
            incident_id=incident.id,
            event_type="investigation_failed",
            event_title="Investigation failed",
            description=f"AI investigation failed: {redact_secrets(safe_error)}",
            status="failed",
            duration_ms=total_ms,
            metadata={
                "failed_stage": "groq_analysis",
                "groq_duration_ms": groq_ms,
                "error": redact_secrets(safe_error),
            },
        )
        raise

    groq_ms = int((time.perf_counter() - groq_start) * 1000)
    activity_service.update_activity_event_status(
        groq_started.id, "success", duration_ms=groq_ms
    )

    corr_start = time.perf_counter()
    enriched_memories = hindsight_service.enrich_memory_explainability(
        recall_result["memories"],
        incident_data=sanitized_incident,
        ai_result=analysis,
    )

    explainability_meta = _build_investigation_meta(
        analysis=analysis,
        incident_data=sanitized_incident,
        structured_contexts=structured_contexts,
        enriched_memories=enriched_memories,
        hindsight_status=recall_result["status"],
    )
    corr_ms = int((time.perf_counter() - corr_start) * 1000)

    total_ms = int((time.perf_counter() - total_start) * 1000)

    investigation = Investigation(
        organization_id=incident.organization_id,
        incident_id=incident.id,
        model_used=model_used,
        summary=analysis["summary"],
        root_causes_json=json.dumps(analysis["root_causes"]),
        recommended_actions_json=json.dumps(analysis["recommended_actions"]),
        recalled_memories_json=json.dumps(enriched_memories),
        analysis_meta_json=json.dumps(explainability_meta),
        hindsight_status=recall_result["status"],
        memory_enabled=use_memory,
        latency_ms=total_ms,
    )
    if incident.status == "open":
        incident.status = "investigating"

    db.session.add(investigation)
    db.session.commit()

    activity_service.attach_investigation_to_events(run_event_ids, investigation.id)

    activity_service.record_activity_event(
        incident_id=incident.id,
        investigation_id=investigation.id,
        event_type="groq_analysis_completed",
        event_title="Groq AI analysis completed",
        description=(
            f"Generated {len(analysis['root_causes'])} root-cause hypothesis(es) using {model_used}."
        ),
        status="success",
        duration_ms=groq_ms,
        metadata={
            "model_used": model_used,
            "hypotheses_count": len(analysis["root_causes"]),
        },
    )
    evidence_corr = explainability_meta.get("evidence_correlation") or {}
    conf_assess = explainability_meta.get("confidence_assessment") or {}
    activity_service.record_activity_event(
        incident_id=incident.id,
        investigation_id=investigation.id,
        event_type="evidence_correlation_completed",
        event_title="Evidence correlation completed",
        description=(
            "Evaluated supporting/contradictory evidence signals and adaptive confidence reasoning."
        ),
        status="success",
        duration_ms=corr_ms,
        metadata={
            "supporting_signals_count": len(evidence_corr.get("supporting_signals") or []),
            "contradictory_signals_count": len(
                evidence_corr.get("contradictory_signals") or []
            ),
            "confidence_level": conf_assess.get("overall_level"),
        },
    )
    activity_service.record_activity_event(
        incident_id=incident.id,
        investigation_id=investigation.id,
        event_type="recommendation_generated",
        event_title="Advisory recommendations generated",
        description=(
            f"Produced {len(analysis['recommended_actions'])} advisory remediation action(s) requiring engineer approval."
        ),
        status="success",
        duration_ms=total_ms,
        metadata={
            "recommended_actions_count": len(analysis["recommended_actions"]),
            "requires_approval": True,
        },
    )

    return {
        "investigation": investigation.to_dict(),
        "incident": incident.to_dict(),
        "recalled_memories": enriched_memories,
        "memory_enabled": use_memory,
        "warnings": analysis.get("warnings", []),
        "providers": {
            "groq": {
                "status": "ok",
                "model": model_used,
            },
            "hindsight": {
                "status": recall_result["status"],
                "bank_id": recall_result["bank_id"],
                "recalled_count": len(enriched_memories),
                "error": recall_result["error"],
            },
        },
        "latency_ms": {
            "hindsight": hindsight_ms,
            "groq": groq_ms,
            "total": total_ms,
        },
        "limitations": limitations,
    }


def resolve_incident(incident_id: int, payload: dict) -> dict:
    """Verify and persist an engineer-confirmed resolution, then retain in Hindsight.

    - Saves the Resolution and marks the Incident resolved in SQLite before calling Hindsight,
      ensuring the database record is never lost if Hindsight sync fails.
    - Prevents duplicate Hindsight retention on retried identical resolution submissions.
    """
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    incident = get_incident_by_id(incident_id)

    confirmed_root_cause = _require_non_empty_str(
        payload, "confirmed_root_cause", min_len=5
    )
    fix_applied = _require_non_empty_str(payload, "fix_applied", min_len=5)
    verified_by = _require_non_empty_str(
        payload, "verified_by", min_len=2, max_len=100
    )

    raw_notes = payload.get("prevention_notes")
    if raw_notes is not None and not isinstance(raw_notes, str):
        raise ValidationError("Field 'prevention_notes' must be a string.")
    prevention_notes = raw_notes.strip() if isinstance(raw_notes, str) and raw_notes.strip() else None

    if "top_hypothesis_correct" in payload:
        raw_accuracy = payload.get("top_hypothesis_correct")
    else:
        raw_accuracy = payload.get("hypothesis_accurate")
    if raw_accuracy is not None and not isinstance(raw_accuracy, bool):
        raise ValidationError("Field 'top_hypothesis_correct' must be a boolean or null.")
    hypothesis_accurate: bool | None = raw_accuracy
    if hypothesis_accurate is None:
        latest_inv = (
            Investigation.query.filter_by(incident_id=incident.id)
            .order_by(Investigation.id.desc())
            .first()
        )
        if latest_inv and latest_inv.feedback_json:
            try:
                fb = json.loads(latest_inv.feedback_json)
                top_rating = (fb.get("hypothesis_feedback") or {}).get("0")
                if top_rating == "useful":
                    hypothesis_accurate = True
                elif top_rating == "incorrect":
                    hypothesis_accurate = False
            except json.JSONDecodeError:
                pass

    # Idempotency check against existing resolutions for this incident
    existing_match = (
        Resolution.query.filter_by(
            incident_id=incident.id,
            confirmed_root_cause=confirmed_root_cause,
            fix_applied=fix_applied,
        )
        .order_by(Resolution.id.desc())
        .first()
    )

    if existing_match is not None and existing_match.stored_in_hindsight:
        if incident.status != "resolved":
            incident.status = "resolved"
            incident.resolved_at = incident.resolved_at or utc_now()
            db.session.commit()
        activity_service.record_activity_event(
            incident_id=incident.id,
            event_type="memory_retained",
            event_title="Duplicate memory retention prevented",
            description=(
                "Skipped Hindsight retention because this verified resolution was already synchronized."
            ),
            status="skipped",
            metadata={
                "resolution_id": existing_match.id,
                "duplicate_prevented": True,
                "stored_in_hindsight": True,
            },
        )
        return {
            "incident": incident.to_dict(),
            "resolution": existing_match.to_dict(),
            "memory_sync": {
                "status": "already_synced",
                "stored_in_hindsight": True,
                "duplicate_prevented": True,
                "error": None,
            },
        }

    if existing_match is not None:
        resolution = existing_match
        resolution.prevention_notes = prevention_notes
        resolution.verified_by = verified_by
        if hypothesis_accurate is not None:
            resolution.hypothesis_accurate = hypothesis_accurate
    else:
        resolution = Resolution(
            organization_id=incident.organization_id,
            incident_id=incident.id,
            confirmed_root_cause=confirmed_root_cause,
            fix_applied=fix_applied,
            prevention_notes=prevention_notes,
            verified_by=verified_by,
            stored_in_hindsight=False,
            hypothesis_accurate=hypothesis_accurate,
        )
        db.session.add(resolution)

    incident.status = "resolved"
    if incident.resolved_at is None:
        incident.resolved_at = utc_now()

    # Commit SQLite state before external memory sync so DB resolution is never lost
    db.session.commit()

    activity_service.record_activity_event(
        incident_id=incident.id,
        event_type="resolution_verified",
        event_title="Engineer resolution verified",
        description=f"Resolution confirmed by {resolution.verified_by} and committed to database.",
        status="success",
        metadata={
            "resolution_id": resolution.id,
            "verified_by": resolution.verified_by,
            "hypothesis_accurate": resolution.hypothesis_accurate,
        },
    )

    if incident.organization_id is not None:
        actor_uid = (
            str(getattr(g, "current_user_id", None) or resolution.verified_by)
            if has_request_context()
            else str(resolution.verified_by)
        )
        actor_email = (
            getattr(g, "current_user_email", None)
            if has_request_context()
            else resolution.verified_by
        )
        audit_service.record_audit_event(
            organization_id=incident.organization_id,
            incident_id=incident.id,
            actor_user_id=actor_uid,
            actor_email=actor_email,
            action_type="resolution_submitted",
            resource_type="resolution",
            resource_id=resolution.id,
            summary=f"Resolution submitted for {incident.incident_key} by {resolution.verified_by}.",
            metadata={"resolution_id": resolution.id},
        )
        recipients = collaboration_service._active_org_member_ids(
            incident.organization_id, exclude_user_id=actor_uid
        )
        if not recipients and actor_uid != resolution.verified_by:
            recipients = [actor_uid]
        elif not recipients and has_request_context() and getattr(g, "current_user_id", None):
            recipients = [str(g.current_user_id)]
        collaboration_service.emit_notifications(
            organization_id=incident.organization_id,
            notification_type="resolution_submitted",
            title=f"Resolution submitted for {incident.incident_key}",
            message=f"{resolution.verified_by} confirmed resolution: {resolution.confirmed_root_cause[:120]}",
            recipient_user_ids=recipients,
            incident_id=incident.id,
        )

    retain_start = time.perf_counter()
    retain_result = hindsight_service.retain_verified_resolution(
        incident_key=incident.incident_key,
        service_name=incident.service_name,
        environment=incident.environment,
        category=incident.category,
        severity=incident.severity,
        confirmed_root_cause=resolution.confirmed_root_cause,
        fix_applied=resolution.fix_applied,
        prevention_notes=resolution.prevention_notes,
        verified_by=resolution.verified_by,
        resolution_id=resolution.id,
        hypothesis_accurate=resolution.hypothesis_accurate,
        organization_id=incident.organization_id,
    )
    retain_ms = int((time.perf_counter() - retain_start) * 1000)

    if retain_result["stored"]:
        resolution.stored_in_hindsight = True
        db.session.commit()
        memory_sync = {
            "status": "synced",
            "stored_in_hindsight": True,
            "duplicate_prevented": False,
            "bank_id": retain_result["bank_id"],
            "document_id": retain_result.get("document_id"),
            "operation_id": retain_result.get("operation_id"),
            "error": None,
        }
        activity_service.record_activity_event(
            incident_id=incident.id,
            event_type="memory_retained",
            event_title="Verified resolution stored in memory",
            description="Retained engineer-verified resolution in Hindsight Cloud memory bank.",
            status="success",
            duration_ms=retain_ms,
            metadata={
                "resolution_id": resolution.id,
                "bank_id": retain_result["bank_id"],
                "document_id": retain_result.get("document_id"),
                "stored_in_hindsight": True,
            },
        )
    else:
        memory_sync = {
            "status": "failed",
            "stored_in_hindsight": False,
            "duplicate_prevented": False,
            "bank_id": retain_result["bank_id"],
            "error": retain_result.get("error") or "Hindsight retention failed.",
        }
        activity_service.record_activity_event(
            incident_id=incident.id,
            event_type="memory_retained",
            event_title="Memory retention failed",
            description=(
                f"Verified resolution saved locally, but Hindsight retention failed: {redact_secrets(str(memory_sync['error']))}"
            ),
            status="failed",
            duration_ms=retain_ms,
            metadata={
                "resolution_id": resolution.id,
                "bank_id": retain_result["bank_id"],
                "stored_in_hindsight": False,
                "error": memory_sync["error"],
            },
        )

    return {
        "incident": incident.to_dict(),
        "resolution": resolution.to_dict(),
        "memory_sync": memory_sync,
    }


def submit_investigation_feedback(
    *,
    incident_id: int,
    investigation_id: int,
    payload: dict,
    user_email: str = "engineer",
) -> dict:
    """Persist engineer feedback on hypotheses, recommendations, and actual root cause in SQL only.

    Never stores unverified AI guesses into Hindsight Cloud memory.
    """
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a JSON object.")

    incident = get_incident_by_id(incident_id)
    investigation = Investigation.query.filter_by(
        id=investigation_id, incident_id=incident.id
    ).first()
    if investigation is None:
        raise NotFoundError(
            f"Investigation {investigation_id} for incident {incident_id} was not found."
        )

    inv_dict = investigation.to_dict()
    num_hypotheses = len(inv_dict["root_causes"])
    num_actions = len(inv_dict["recommended_actions"])

    existing_fb: dict = inv_dict.get("feedback") or {}
    hyp_fb: dict[str, str] = dict(existing_fb.get("hypothesis_feedback") or {})
    rec_fb: dict[str, str] = dict(existing_fb.get("recommendation_feedback") or {})
    actual_root_cause: str | None = existing_fb.get("actual_root_cause")

    has_update = False

    if "hypothesis_feedback" in payload:
        raw_hyp = payload.get("hypothesis_feedback")
        if not isinstance(raw_hyp, dict):
            raise ValidationError("Field 'hypothesis_feedback' must be an object.")
        for k, v in raw_hyp.items():
            try:
                idx = int(k)
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"Invalid hypothesis index '{k}'.") from exc
            if idx < 0 or idx >= num_hypotheses:
                raise ValidationError(f"Hypothesis index '{idx}' is out of range.")
            if v not in {"useful", "incorrect"}:
                raise ValidationError(
                    "Hypothesis feedback value must be 'useful' or 'incorrect'."
                )
            hyp_fb[str(idx)] = v
        has_update = True

    if "recommendation_feedback" in payload:
        raw_rec = payload.get("recommendation_feedback")
        if not isinstance(raw_rec, dict):
            raise ValidationError("Field 'recommendation_feedback' must be an object.")
        for k, v in raw_rec.items():
            try:
                idx = int(k)
            except (TypeError, ValueError) as exc:
                raise ValidationError(f"Invalid recommendation index '{k}'.") from exc
            if idx < 0 or idx >= num_actions:
                raise ValidationError(f"Recommendation index '{idx}' is out of range.")
            if v not in {"helpful", "not_helpful"}:
                raise ValidationError(
                    "Recommendation feedback value must be 'helpful' or 'not_helpful'."
                )
            rec_fb[str(idx)] = v
        has_update = True

    if "actual_root_cause" in payload:
        raw_rc = payload.get("actual_root_cause")
        if raw_rc is None:
            actual_root_cause = None
        elif not isinstance(raw_rc, str):
            raise ValidationError("Field 'actual_root_cause' must be a string.")
        else:
            cleaned_rc = redact_secrets(raw_rc).strip()
            if cleaned_rc and len(cleaned_rc) < 5:
                raise ValidationError(
                    "Field 'actual_root_cause' must be at least 5 characters when provided."
                )
            actual_root_cause = cleaned_rc or None
        has_update = True

    if not has_update:
        raise ValidationError(
            "Provide 'hypothesis_feedback', 'recommendation_feedback', or 'actual_root_cause'."
        )

    merged_fb = {
        "hypothesis_feedback": hyp_fb,
        "recommendation_feedback": rec_fb,
        "actual_root_cause": actual_root_cause,
        "updated_by": redact_secrets(user_email).strip() or "engineer",
        "updated_at": utc_now().isoformat(),
    }
    investigation.feedback_json = json.dumps(merged_fb)
    db.session.commit()

    activity_service.record_activity_event(
        incident_id=incident.id,
        investigation_id=investigation.id,
        event_type="engineer_feedback_received",
        event_title="Engineer feedback recorded",
        description=(
            f"Recorded feedback from {merged_fb['updated_by']} "
            f"({len(hyp_fb)} hypothesis rating(s), {len(rec_fb)} recommendation rating(s))."
        ),
        status="success",
        metadata={
            "hypothesis_ratings_count": len(hyp_fb),
            "recommendation_ratings_count": len(rec_fb),
            "has_actual_root_cause": bool(actual_root_cause),
        },
    )

    return {
        "investigation": investigation.to_dict(),
        "feedback": merged_fb,
        "retained_in_hindsight": False,
    }
