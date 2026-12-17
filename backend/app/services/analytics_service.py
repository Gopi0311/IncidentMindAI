"""Analytics service computing live dashboard and learning-curve statistics from SQLite."""

from collections import defaultdict
import json
from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app.extensions import db
from app.models import (
    ALLOWED_SEVERITIES,
    AgentActivityEvent,
    Incident,
    Investigation,
    Resolution,
)
from app.services.auth_service import resolve_active_organization_id
from app.services.memory_intelligence_service import _build_root_cause_clusters


def _investigation_cited_verified_fix(inv: Investigation) -> bool:
    """Return True if an investigation recalled/cited at least one historical memory."""
    try:
        memories = json.loads(inv.recalled_memories_json or "[]")
    except json.JSONDecodeError:
        memories = []
    if not isinstance(memories, list) or not memories:
        return False
    for mem in memories:
        if not isinstance(mem, dict):
            continue
        exp = mem.get("explainability")
        if isinstance(exp, dict):
            if exp.get("influenced_investigation") is True or exp.get(
                "verification_status"
            ) == "engineer_verified":
                return True
        if mem.get("context") == "engineer_verified_incident_resolution":
            return True
    return inv.hindsight_status == "used" and len(memories) > 0


def _investigation_top_confidence(inv: Investigation) -> float | None:
    """Extract top root-cause confidence (0.0 - 1.0) from Investigation JSON."""
    try:
        causes = json.loads(inv.root_causes_json or "[]")
    except json.JSONDecodeError:
        return None
    if not isinstance(causes, list) or not causes:
        return None
    conf = causes[0].get("confidence") if isinstance(causes[0], dict) else None
    if isinstance(conf, (int, float)):
        return max(0.0, min(1.0, float(conf)))
    return None


def get_learning_curve(*, organization_id: int | None = None) -> dict:
    """Compute real chronological learning-curve metrics and factual replay stages from SQL."""
    org_id = resolve_active_organization_id(organization_id)
    inc_q = Incident.query.options(joinedload(Incident.resolutions))
    inv_q = Investigation.query
    res_q = Resolution.query.options(joinedload(Resolution.incident))
    if org_id is not None:
        inc_q = inc_q.filter(Incident.organization_id == org_id)
        inv_q = inv_q.filter(Investigation.organization_id == org_id)
        res_q = res_q.filter(Resolution.organization_id == org_id)

    incidents = inc_q.order_by(Incident.created_at.asc(), Incident.id.asc()).all()
    investigations = inv_q.order_by(
        Investigation.created_at.asc(), Investigation.id.asc()
    ).all()
    resolutions = res_q.order_by(Resolution.created_at.asc(), Resolution.id.asc()).all()

    all_dates: set[str] = set()
    res_by_date: dict[str, list[Resolution]] = defaultdict(list)
    resolved_inc_by_date: dict[str, list[Incident]] = defaultdict(list)
    inv_by_date: dict[str, list[Investigation]] = defaultdict(list)

    for res in resolutions:
        if res.created_at:
            day = res.created_at.date().isoformat()
            all_dates.add(day)
            res_by_date[day].append(res)

    for inc in incidents:
        if inc.status == "resolved" and inc.resolved_at is not None:
            day = inc.resolved_at.date().isoformat()
            all_dates.add(day)
            resolved_inc_by_date[day].append(inc)

    for inv in investigations:
        if inv.created_at:
            day = inv.created_at.date().isoformat()
            all_dates.add(day)
            inv_by_date[day].append(inv)

    sorted_dates = sorted(all_dates)
    timeline: list[dict] = []

    cum_resolutions: list[Resolution] = []
    cum_durations: list[float] = []
    cum_confidences: list[float] = []
    cum_inv_count = 0
    cum_cited_count = 0

    for day in sorted_dates:
        cum_resolutions.extend(res_by_date[day])
        for inc in resolved_inc_by_date[day]:
            dur = inc.resolution_time_minutes()
            if dur is not None:
                cum_durations.append(dur)

        for inv in inv_by_date[day]:
            cum_inv_count += 1
            if _investigation_cited_verified_fix(inv):
                cum_cited_count += 1
            top_conf = _investigation_top_confidence(inv)
            if top_conf is not None:
                cum_confidences.append(top_conf)

        clusters = _build_root_cause_clusters(cum_resolutions)
        recurring_groups = [c for c in clusters if c["recurrence_count"] >= 2]

        timeline.append(
            {
                "date": day,
                "cumulative_verified_resolutions": len(cum_resolutions),
                "recurring_root_cause_patterns": len(recurring_groups),
                "recurring_root_cause_incidents": sum(
                    c["recurrence_count"] for c in recurring_groups
                ),
                "mean_resolution_time_minutes": (
                    round(sum(cum_durations) / len(cum_durations), 2)
                    if cum_durations
                    else None
                ),
                "investigations_count": cum_inv_count,
                "avg_confidence_pct": (
                    round((sum(cum_confidences) / len(cum_confidences)) * 100, 1)
                    if cum_confidences
                    else None
                ),
                "pct_citing_verified_fix": (
                    round((cum_cited_count / cum_inv_count) * 100, 1)
                    if cum_inv_count > 0
                    else None
                ),
            }
        )

    # Overall memory vs stateless confidence comparison from real investigations
    confs_with_memory: list[float] = []
    confs_without_memory: list[float] = []
    for inv in investigations:
        conf = _investigation_top_confidence(inv)
        if conf is None:
            continue
        if bool(getattr(inv, "memory_enabled", True)) and inv.hindsight_status == "used":
            confs_with_memory.append(conf)
        elif (
            getattr(inv, "memory_enabled", True) is False
            or inv.hindsight_status == "skipped"
        ):
            confs_without_memory.append(conf)

    all_clusters = _build_root_cause_clusters(resolutions)
    recurring_clusters = [c for c in all_clusters if c["recurrence_count"] >= 2]

    # Build factual chronological Replay Demo stages from the strongest recurring pattern (or overall resolved sequence)
    replay_stages: list[dict] = []
    target_entries = []
    if recurring_clusters:
        target_entries = sorted(
            recurring_clusters[0]["_entries"],
            key=lambda e: (e["incident"].created_at, e["incident"].id),
        )
    elif len(resolutions) >= 2:
        target_entries = [
            {"incident": r.incident, "resolution": r}
            for r in resolutions
            if r.incident is not None
        ]

    if len(target_entries) >= 2:
        stage_defs = [
            (1, "Cold Start (No Prior Memory)", 0),
            (2, "Similar Incident Recalled (Memory Helps)", 1),
        ]
        if len(target_entries) >= 3:
            stage_defs.append(
                (3, "Recurring Root Cause Recognized", 2)
            )

        first_duration = target_entries[0]["incident"].resolution_time_minutes()
        prior_keys: list[str] = []

        for stage_num, stage_label, idx in stage_defs:
            inc: Incident = target_entries[idx]["incident"]
            res: Resolution = target_entries[idx]["resolution"]
            dur = inc.resolution_time_minutes()
            delta = (
                round(first_duration - dur, 2)
                if idx > 0 and first_duration is not None and dur is not None
                else None
            )
            replay_stages.append(
                {
                    "stage": stage_num,
                    "label": stage_label,
                    "incident_id": inc.id,
                    "incident_key": inc.incident_key,
                    "title": inc.title,
                    "service_name": inc.service_name,
                    "environment": inc.environment,
                    "severity": inc.severity,
                    "prior_verified_memories": idx,
                    "referenced_incident_keys": list(prior_keys),
                    "resolution_time_minutes": dur,
                    "time_saved_vs_stage1_minutes": delta,
                    "confirmed_root_cause": res.confirmed_root_cause,
                    "fix_applied": res.fix_applied,
                    "stored_in_hindsight": res.stored_in_hindsight,
                    "created_at": inc.created_at.isoformat() if inc.created_at else None,
                }
            )
            prior_keys.append(inc.incident_key)

    return {
        "summary": {
            "total_resolved_incidents": len(resolutions),
            "recurring_root_cause_patterns": len(recurring_clusters),
            "total_investigations": len(investigations),
            "pct_citing_verified_fix": (
                round((cum_cited_count / cum_inv_count) * 100, 1)
                if cum_inv_count > 0
                else None
            ),
            "avg_confidence_with_memory_pct": (
                round((sum(confs_with_memory) / len(confs_with_memory)) * 100, 1)
                if confs_with_memory
                else None
            ),
            "avg_confidence_without_memory_pct": (
                round((sum(confs_without_memory) / len(confs_without_memory)) * 100, 1)
                if confs_without_memory
                else None
            ),
            "mean_resolution_time_minutes": (
                round(sum(cum_durations) / len(cum_durations), 2)
                if cum_durations
                else None
            ),
        },
        "timeline": timeline,
        "replay_stages": replay_stages,
    }


def get_dashboard_stats(*, organization_id: int | None = None) -> dict:
    """Compute real-time incident KPIs and breakdowns directly from the database."""
    org_id = resolve_active_organization_id(organization_id)

    inc_base = Incident.query
    res_base = Resolution.query.options(joinedload(Resolution.incident))
    if org_id is not None:
        inc_base = inc_base.filter(Incident.organization_id == org_id)
        res_base = res_base.filter(Resolution.organization_id == org_id)

    total_incidents = inc_base.count()

    status_q = db.session.query(Incident.status, func.count(Incident.id))
    severity_q = db.session.query(Incident.severity, func.count(Incident.id))
    service_q = db.session.query(
        Incident.service_name, func.count(Incident.id).label("cnt")
    )
    if org_id is not None:
        status_q = status_q.filter(Incident.organization_id == org_id)
        severity_q = severity_q.filter(Incident.organization_id == org_id)
        service_q = service_q.filter(Incident.organization_id == org_id)

    status_rows = status_q.group_by(Incident.status).all()
    status_counts = {status: count for status, count in status_rows}

    severity_rows = severity_q.group_by(Incident.severity).all()
    raw_severity_counts = {severity: count for severity, count in severity_rows}
    severity_distribution = {
        sev: raw_severity_counts.get(sev, 0) for sev in ALLOWED_SEVERITIES
    }

    service_rows = (
        service_q.group_by(Incident.service_name)
        .order_by(func.count(Incident.id).desc(), Incident.service_name.asc())
        .all()
    )
    incidents_by_service = [
        {"service_name": service_name, "count": count}
        for service_name, count in service_rows
    ]

    resolved_incidents_with_time = inc_base.filter(
        Incident.status == "resolved",
        Incident.resolved_at.isnot(None),
    ).all()
    durations = [
        duration
        for inc in resolved_incidents_with_time
        if (duration := inc.resolution_time_minutes()) is not None
    ]
    average_resolution_time_minutes = (
        round(sum(durations) / len(durations), 2) if durations else None
    )

    recent_incidents = [
        inc.to_dict()
        for inc in inc_base.order_by(Incident.created_at.desc(), Incident.id.desc())
        .limit(5)
        .all()
    ]

    evaluated_resolutions = res_base.filter(
        Resolution.hypothesis_accurate.isnot(None)
    ).all()
    evaluated_count = len(evaluated_resolutions)
    accurate_count = sum(1 for r in evaluated_resolutions if r.hypothesis_accurate is True)

    with_memory_evaluated = 0
    with_memory_accurate = 0
    for res in evaluated_resolutions:
        inc = res.incident
        if inc is None:
            continue
        used_memory = any(
            bool(getattr(inv, "memory_enabled", True)) and inv.hindsight_status == "used"
            for inv in inc.investigations
        )
        if used_memory:
            with_memory_evaluated += 1
            if res.hypothesis_accurate is True:
                with_memory_accurate += 1

    ai_accuracy_metrics = {
        "evaluated_resolutions": evaluated_count,
        "accurate_count": accurate_count,
        "ai_accuracy_overall_pct": (
            round((accurate_count / evaluated_count) * 100, 1)
            if evaluated_count > 0
            else None
        ),
        "with_memory_evaluated": with_memory_evaluated,
        "with_memory_accurate": with_memory_accurate,
        "ai_accuracy_with_memory_pct": (
            round((with_memory_accurate / with_memory_evaluated) * 100, 1)
            if with_memory_evaluated > 0
            else None
        ),
    }

    return {
        "total_incidents": total_incidents,
        "open_incidents": status_counts.get("open", 0),
        "investigating_incidents": status_counts.get("investigating", 0),
        "resolved_incidents": status_counts.get("resolved", 0),
        "critical_incidents": severity_distribution["critical"],
        "high_severity_incidents": severity_distribution["high"],
        "severity_distribution": severity_distribution,
        "incidents_by_service": incidents_by_service,
        "average_resolution_time_minutes": average_resolution_time_minutes,
        "recent_incidents": recent_incidents,
        "ai_accuracy_metrics": ai_accuracy_metrics,
    }


def get_observability_metrics(*, organization_id: int | None = None) -> dict:
    """Compute real execution observability metrics from persisted AgentActivityEvent rows."""
    org_id = resolve_active_organization_id(organization_id)
    ev_q = AgentActivityEvent.query
    inv_q = Investigation.query
    if org_id is not None:
        ev_q = ev_q.filter(AgentActivityEvent.organization_id == org_id)
        inv_q = inv_q.filter(Investigation.organization_id == org_id)

    successful_events = ev_q.filter(
        AgentActivityEvent.event_type == "groq_analysis_completed",
        AgentActivityEvent.status == "success",
    ).count()
    failed_events = ev_q.filter(
        AgentActivityEvent.event_type == "investigation_failed"
    ).count()

    total_investigations = successful_events + failed_events

    duration_q = db.session.query(AgentActivityEvent.duration_ms).filter(
        AgentActivityEvent.event_type.in_(
            ["recommendation_generated", "investigation_failed"]
        ),
        AgentActivityEvent.duration_ms.isnot(None),
    )
    if org_id is not None:
        duration_q = duration_q.filter(AgentActivityEvent.organization_id == org_id)
    duration_rows = duration_q.all()
    durations = [int(row[0]) for row in duration_rows if row[0] is not None]
    average_investigation_duration_ms = (
        round(sum(durations) / len(durations), 1) if durations else None
    )

    recall_success_count = ev_q.filter(
        AgentActivityEvent.event_type == "memory_recall_completed",
        AgentActivityEvent.status == "success",
    ).count()
    recall_failed_count = ev_q.filter(
        AgentActivityEvent.event_type == "memory_recall_completed",
        AgentActivityEvent.status == "failed",
    ).count()
    recall_skipped_count = ev_q.filter(
        AgentActivityEvent.event_type == "memory_recall_completed",
        AgentActivityEvent.status == "skipped",
    ).count()
    recall_attempts = recall_success_count + recall_failed_count
    memory_recall_success_rate_pct = (
        round((recall_success_count / recall_attempts) * 100, 1)
        if recall_attempts > 0
        else None
    )

    groq_attempts = successful_events + failed_events
    groq_success_rate_pct = (
        round((successful_events / groq_attempts) * 100, 1)
        if groq_attempts > 0
        else None
    )

    total_events = ev_q.count()

    return {
        "total_investigations": total_investigations,
        "successful_investigations": successful_events,
        "failed_investigations": failed_events,
        "average_investigation_duration_ms": average_investigation_duration_ms,
        "memory_recall_attempts": recall_attempts,
        "memory_recall_success_count": recall_success_count,
        "memory_recall_skipped_count": recall_skipped_count,
        "memory_recall_success_rate_pct": memory_recall_success_rate_pct,
        "groq_analysis_attempts": groq_attempts,
        "groq_analysis_success_count": successful_events,
        "groq_success_rate_pct": groq_success_rate_pct,
        "total_activity_events": total_events,
        "persisted_investigations_count": inv_q.count(),
    }
