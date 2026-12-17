"""Tests for Phase 6.2 context-aware AI reasoning, historical relevance, and explainability."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.models import Investigation
from app.services import groq_service, hindsight_service


def _create_incident(
    auth_client,
    *,
    title: str,
    service_name: str = "checkout-api",
    environment: str = "production",
    severity: str = "critical",
    category: str = "database",
    symptoms: str = "Checkout 500s on order submit due to connection pool saturation.",
    error_logs: str | None = "sqlalchemy.exc.TimeoutError: QueuePool limit reached",
) -> dict:
    payload = {
        "title": title,
        "service_name": service_name,
        "environment": environment,
        "severity": severity,
        "category": category,
        "symptoms": symptoms,
    }
    if error_logs is not None:
        payload["error_logs"] = error_logs
    resp = auth_client.post("/api/incidents", json=payload)
    assert resp.status_code == 201
    return resp.get_json()


def test_structured_historical_context_and_verified_vs_unverified_relevance(
    app, auth_client, monkeypatch
):
    """Builds structured historical contexts without fabricating data and blocks unverified proven fixes."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "error": None},
    )
    past = _create_incident(
        auth_client,
        title="Past QueuePool timeout on checkout",
        service_name="checkout-api",
        environment="production",
        severity="critical",
        category="database",
        symptoms="QueuePool exhausted on checkout",
    )
    assert (
        auth_client.post(
            f"/api/incidents/{past['id']}/resolve",
            json={
                "confirmed_root_cause": "Leaked SQLAlchemy sessions in retry loop.",
                "fix_applied": "Close sessions via context manager and enable pool_pre_ping.",
                "prevention_notes": "Alert at 80% pool usage.",
                "verified_by": "arjun.sre",
            },
        ).status_code
        == 200
    )

    verified_mem = {
        "id": "m-ver",
        "text": (
            f"Incident Key: {past['incident_key']}\n"
            "Service: checkout-api\n"
            "Confirmed Root Cause: Leaked SQLAlchemy sessions in retry loop.\n"
            "Fix Applied: Close sessions via context manager."
        ),
        "context": "engineer_verified_incident_resolution",
        "document_id": None,
        "metadata": {
            "incident_key": past["incident_key"],
            "service_name": "checkout-api",
            "environment": "production",
            "category": "database",
            "severity": "critical",
        },
        "tags": ["verified-resolution", "service:checkout-api"],
        "scores": {"overall": 0.89},
    }
    unverified_cross_env_mem = {
        "id": "m-unver",
        "text": "Unverified note: maybe restart staging search pod due to QueuePool spike.",
        "context": "scratch_note",
        "document_id": None,
        "metadata": {
            "service_name": "search-indexer",
            "environment": "staging",
            "category": "compute",
            "severity": "low",
        },
        "tags": [],
        "scores": {"overall": 0.60},
    }

    current_incident = {
        "incident_key": "INC-0099",
        "service_name": "checkout-api",
        "environment": "production",
        "severity": "critical",
        "category": "database",
        "title": "Checkout 500 timeout",
        "symptoms": "QueuePool timeout on checkout orders",
        "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit reached",
    }

    with app.app_context():
        contexts = hindsight_service.build_structured_historical_context(
            [verified_mem, unverified_cross_env_mem],
            incident_data=current_incident,
        )

    ver_ctx, unver_ctx = contexts
    assert ver_ctx["historical_incident_id"] == past["id"]
    assert ver_ctx["historical_incident_key"] == past["incident_key"]
    assert ver_ctx["historical_incident_summary"] == "QueuePool exhausted on checkout"
    assert ver_ctx["engineer_verification_status"] == "engineer_verified"
    assert ver_ctx["resolution_relevance"]["relevance_tier"] == "high"
    assert ver_ctx["resolution_relevance"]["is_applicable"] is True
    assert ver_ctx["resolution_relevance"]["proven_fix_allowed"] is True
    assert any("Exact service match: checkout-api" in r for r in ver_ctx["similarity_reasons"])

    # Unverified cross-service record must NEVER be marked proven or applicable
    assert unver_ctx["historical_incident_id"] is None
    assert unver_ctx["engineer_verification_status"] == "unverified"
    assert unver_ctx["resolution_relevance"]["is_applicable"] is False
    assert unver_ctx["resolution_relevance"]["proven_fix_allowed"] is False
    assert unver_ctx["resolution_relevance"]["advisory_status"] == "unverified_context_only"
    assert any("Different service:" in d for d in unver_ctx["differences_from_current"])
    assert any("lacks engineer confirmation" in d for d in unver_ctx["differences_from_current"])


def test_context_aware_investigation_persists_explainability_contradictions_and_validation(
    app, auth_client, monkeypatch
):
    """Context-aware Groq reasoning outputs similarities, differences, counter-evidence, and explainability."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "error": None},
    )
    past = _create_incident(
        auth_client,
        title="Previous checkout DB timeout",
        service_name="checkout-api",
        environment="staging",
        severity="high",
    )
    assert (
        auth_client.post(
            f"/api/incidents/{past['id']}/resolve",
            json={
                "confirmed_root_cause": "SQLAlchemy session leak in checkout retry.",
                "fix_applied": "Close sessions via context manager.",
                "verified_by": "arjun.sre",
            },
        ).status_code
        == 200
    )

    inc = _create_incident(
        auth_client,
        title="Production checkout latency and timeouts",
        service_name="checkout-api",
        environment="production",
        severity="critical",
        error_logs="sqlalchemy.exc.TimeoutError: QueuePool limit reached",
    )

    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {
            "status": "used",
            "bank_id": "test-bank",
            "error": None,
            "memories": [
                {
                    "id": "m-past",
                    "text": (
                        f"Incident Key: {past['incident_key']}\n"
                        "Service: checkout-api\n"
                        "Confirmed Root Cause: SQLAlchemy session leak in checkout retry.\n"
                        "Fix Applied: Close sessions via context manager."
                    ),
                    "type": "world",
                    "context": "engineer_verified_incident_resolution",
                    "document_id": None,
                    "metadata": {
                        "incident_key": past["incident_key"],
                        "service_name": "checkout-api",
                        "environment": "staging",
                        "severity": "high",
                        "category": "database",
                    },
                    "tags": ["verified-resolution", "service:checkout-api"],
                    "scores": {"overall": 0.86},
                    "occurred_start": None,
                    "mentioned_at": None,
                }
            ],
        },
    )

    mock_groq = MagicMock()
    mock_groq.chat.completions.create.return_value = SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "summary": "Likely DB pool saturation resembling past incident in staging.",
                            "root_causes": [
                                {
                                    "cause": "Unclosed SQLAlchemy retry sessions exhausting QueuePool",
                                    "title": "Unclosed SQLAlchemy retry sessions",
                                    "explanation": "Matches staging signature while differing in production scale.",
                                    "confidence": 0.76,
                                    "confidence_reasoning": "Supported by QueuePool log and verified staging precedent, tempered by environment mismatch.",
                                    "supporting_current_evidence": ["QueuePool limit reached log line"],
                                    "supporting_historical_evidence": [f"{past['incident_key']} fixed session leak"],
                                    "evidence_against": ["Staging had lower traffic; production traffic spike could be primary"],
                                    "validation_steps": ["Inspect pg_stat_activity idle_in_transaction count"],
                                }
                            ],
                            "historical_comparison": {
                                "similarities": ["Same checkout-api QueuePool timeout error"],
                                "differences": ["Staging vs production traffic profile"],
                                "notes": "Staging fix informs validation but does not guarantee root cause.",
                            },
                            "why_recommended": {
                                "current_signals": ["QueuePool limit reached on checkout-api"],
                                "historical_incidents_considered": [past["incident_key"]],
                                "verified_resolution_influenced": True,
                                "missing_evidence": ["Live pg_stat_activity snapshot"],
                                "summary": f"Ranked based on QueuePool logs plus verified precedent {past['incident_key']}.",
                            },
                            "recommended_actions": [
                                {
                                    "action": "Check pg_stat_activity before altering pool limits",
                                    "reason": "Confirms leak vs legitimate traffic growth",
                                    "risk": "low",
                                    "requires_approval": True,
                                }
                            ],
                            "missing_evidence": ["PgBouncer active waiter metrics"],
                            "warnings": ["Staging resolution requires production validation."],
                        }
                    )
                )
            )
        ],
    )
    monkeypatch.setattr(groq_service, "create_groq_client", lambda: mock_groq)

    resp = auth_client.post(f"/api/incidents/{inc['id']}/investigate")
    assert resp.status_code == 200
    body = resp.get_json()
    inv = body["investigation"]

    rc = inv["root_causes"][0]
    assert rc["title"] == "Unclosed SQLAlchemy retry sessions"
    assert "QueuePool" in rc["confidence_reasoning"]
    assert len(rc["evidence_against"]) == 1
    assert len(rc["validation_steps"]) == 1

    assert inv["why_recommended"]["verified_resolution_influenced"] is True
    assert inv["why_recommended"]["historical_incidents_considered"][0]["incident_key"] == past["incident_key"]
    assert "Different environment: current 'production' vs historical 'staging'" in inv["historical_comparison"]["differences"]
    assert inv["confidence_assessment"]["contradictory_signals_count"] >= 1
    assert inv["confidence_assessment"]["relevant_verified_precedents"] == 1


def test_investigation_handles_missing_memories_and_missing_logs_explicitly(
    app, auth_client, monkeypatch
):
    """When Hindsight is unavailable and error logs are absent, missing evidence is flagged transparently."""
    inc = _create_incident(
        auth_client,
        title="Intermittent API slowness",
        service_name="checkout-api",
        error_logs=None,
    )

    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {
            "status": "unavailable",
            "bank_id": "test-bank",
            "memories": [],
            "error": "Hindsight timed out.",
        },
    )
    mock_groq = MagicMock()
    mock_groq.chat.completions.create.return_value = SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "summary": "Insufficient telemetry; latency cause cannot be confirmed without logs.",
                            "root_causes": [
                                {
                                    "cause": "Upstream dependency latency or DB contention",
                                    "confidence": 0.35,
                                    "evidence": ["Symptoms report intermittent API slowness"],
                                }
                            ],
                            "recommended_actions": [
                                {
                                    "action": "Collect p99 traces and application error logs",
                                    "reason": "Needed to narrow down root cause",
                                    "risk": "low",
                                    "requires_approval": True,
                                }
                            ],
                            "warnings": ["No error logs and no historical memories were available."],
                        }
                    )
                )
            )
        ],
    )
    monkeypatch.setattr(groq_service, "create_groq_client", lambda: mock_groq)

    resp = auth_client.post(f"/api/incidents/{inc['id']}/investigate")
    assert resp.status_code == 200
    inv = resp.get_json()["investigation"]

    assert inv["hindsight_status"] == "unavailable"
    assert inv["why_recommended"]["verified_resolution_influenced"] is False
    assert inv["confidence_assessment"]["evidence_strength"] == "limited"
    assert inv["confidence_assessment"]["has_error_logs"] is False
    assert any("No error logs" in item for item in inv["missing_evidence"])
    assert any("unavailable" in item.lower() for item in inv["missing_evidence"])

    with app.app_context():
        assert Investigation.query.count() == 1
