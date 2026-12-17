"""Tests for Phase 6.3: Memory Ranking, Evidence Correlation, Adaptive Confidence, and Feedback Loop."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.extensions import db
from app.models import Investigation
from app.services import groq_service, hindsight_service


def _create_incident(auth_client, **overrides) -> dict:
    payload = {
        "title": "Production checkout QueuePool timeout",
        "service_name": "checkout-api",
        "environment": "production",
        "severity": "critical",
        "category": "database",
        "symptoms": "Checkout requests stalling for 30s on database session acquisition.",
        "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached",
    }
    payload.update(overrides)
    resp = auth_client.post("/api/incidents", json=payload)
    assert resp.status_code == 201
    return resp.get_json()


def test_memory_ranking_engine_prioritizes_domain_aligned_verified_memories_without_inventing_scores(
    app, auth_client, monkeypatch
):
    """Multi-signal ranking prioritizes verified domain-aligned memories and leaves raw score None when absent."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "error": None},
    )
    ver_inc = _create_incident(
        auth_client,
        title="Past checkout DB QueuePool leak",
        service_name="checkout-api",
        environment="production",
        severity="critical",
        category="database",
    )
    assert (
        auth_client.post(
            f"/api/incidents/{ver_inc['id']}/resolve",
            json={
                "confirmed_root_cause": "Unclosed SQLAlchemy session inside retry handler.",
                "fix_applied": "Close session with context manager.",
                "verified_by": "arjun.sre",
            },
        ).status_code
        == 200
    )

    unverified_generic = SimpleNamespace(
        id="mem-unverified",
        text="Generic staging note mentioning QueuePool.",
        type="world",
        context="scratch",
        document_id=None,
        metadata={"service_name": "search-indexer", "environment": "staging", "category": "compute", "severity": "low"},
        tags=[],
        scores=None,  # Hindsight did not return a score; engine must NOT invent one
        occurred_start=None,
        mentioned_at=None,
    )
    verified_match = SimpleNamespace(
        id="mem-verified-aligned",
        text=f"Incident Key: {ver_inc['incident_key']}\nQueuePool limit exceeded on checkout-api retry handler.",
        type="world",
        context="engineer_verified_incident_resolution",
        document_id=None,
        metadata={
            "incident_key": ver_inc["incident_key"],
            "service_name": "checkout-api",
            "environment": "production",
            "category": "database",
            "severity": "critical",
        },
        tags=["verified-resolution", "service:checkout-api", "env:production"],
        scores=None,
        occurred_start=None,
        mentioned_at=None,
    )

    class FakeRecallClient:
        def get_bank_config(self, bank_id):
            return {"bank_id": bank_id}

        def recall(self, **_kw):
            # Return unverified first to prove ranking engine reorders based on domain alignment & verified fix
            return SimpleNamespace(results=[unverified_generic, verified_match])

        def close(self):
            return None

    app.config["HINDSIGHT_API_KEY"] = "hsk_test_fake_key"
    with app.app_context():
        recalled = hindsight_service.recall_similar_incidents(
            {
                "incident_key": "INC-0100",
                "title": "Checkout DB QueuePool exhaustion",
                "service_name": "checkout-api",
                "environment": "production",
                "severity": "critical",
                "category": "database",
                "symptoms": "Requests stalled waiting on DB connection pool.",
                "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit reached",
            },
            client=FakeRecallClient(),
        )
        enriched = hindsight_service.enrich_memory_explainability(
            recalled["memories"],
            incident_data={
                "incident_key": "INC-0100",
                "title": "Checkout DB QueuePool exhaustion",
                "service_name": "checkout-api",
                "environment": "production",
                "severity": "critical",
                "category": "database",
                "symptoms": "Requests stalled waiting on DB connection pool.",
                "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit reached",
            },
        )

    assert [m["id"] for m in enriched] == ["mem-verified-aligned", "mem-unverified"]
    top_exp = enriched[0]["explainability"]
    assert top_exp["relevance_score"] is None  # Never invented
    assert top_exp["ranking"]["hindsight_score_provided"] is False
    assert top_exp["ranking"]["rank_position"] == 1
    assert top_exp["ranking"]["ranking_tier"] == "primary"
    assert any("Exact service match" in f for f in top_exp["ranking"]["ranking_factors"])
    assert any("Engineer-verified resolution" in f for f in top_exp["ranking"]["ranking_factors"])


def test_evidence_correlation_and_adaptive_confidence_detect_contradictions_and_gaps(
    auth_client, monkeypatch
):
    """Evidence correlation separates observed facts from AI inferences and tempers confidence on contradictions."""
    inc = _create_incident(
        auth_client,
        title="Checkout latency with conflicting symptoms",
        error_logs=None,  # Missing logs
    )
    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {
            "status": "used",
            "bank_id": "test",
            "error": None,
            "memories": [
                {
                    "id": "m-cross-service",
                    "text": "Unverified note for search-indexer staging cache latency.",
                    "type": "world",
                    "context": "other",
                    "document_id": None,
                    "metadata": {
                        "service_name": "search-indexer",
                        "environment": "staging",
                        "category": "cache",
                        "severity": "low",
                    },
                    "tags": [],
                    "scores": {"overall": 0.4},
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
                            "summary": "Uncertain DB delay without log telemetry.",
                            "root_causes": [
                                {
                                    "cause": "Possible DB pool lock",
                                    "confidence": 0.72,
                                    "supporting_current_evidence": ["Checkout stalling 30s"],
                                    "evidence_against": ["No QueuePool logs present; could be downstream payment API"],
                                    "validation_steps": ["Fetch checkout application error logs"],
                                }
                            ],
                            "recommended_actions": [
                                {
                                    "action": "Inspect application logs",
                                    "reason": "Confirm root cause before changing pool settings",
                                    "risk": "low",
                                    "requires_approval": True,
                                }
                            ],
                            "missing_evidence": ["Stack trace telemetry"],
                            "warnings": ["Insufficient log evidence."],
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

    corr = inv["evidence_correlation"]
    assert any("Observed symptoms:" in item for item in corr["observed_facts"])
    assert any("Inferred hypothesis" in item for item in corr["inferred_relationships"])
    assert len(corr["contradictory_signals"]) >= 1
    assert any("No error logs" in item for item in corr["missing_evidence"])

    conf = inv["confidence_assessment"]
    assert conf["calibration_status"] == "tempered_by_contradictions"
    assert conf["evidence_strength"] == "limited"
    assert conf["contradictory_signals_count"] >= 1
    assert len(conf["factor_breakdown"]) >= 3


def test_engineer_feedback_persistence_validation_and_verified_only_learning(
    app, auth_client, monkeypatch
):
    """Feedback endpoint validates input, saves in SQL only, and carries into verified resolution learning."""
    retain_mock = MagicMock(
        return_value={"stored": True, "bank_id": "test", "document_id": "doc-63", "error": None}
    )
    monkeypatch.setattr(hindsight_service, "retain_verified_resolution", retain_mock)
    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {"status": "unavailable", "bank_id": "test", "memories": [], "error": "down"},
    )
    mock_groq = MagicMock()
    mock_groq.chat.completions.create.return_value = SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "summary": "Checkout DB pool saturation.",
                            "root_causes": [
                                {"cause": "Unclosed DB sessions", "confidence": 0.78, "evidence": ["TimeoutError"]}
                            ],
                            "recommended_actions": [
                                {
                                    "action": "Check pg_stat_activity",
                                    "reason": "Verify idle transactions",
                                    "risk": "low",
                                    "requires_approval": True,
                                }
                            ],
                            "warnings": [],
                        }
                    )
                )
            )
        ],
    )
    monkeypatch.setattr(groq_service, "create_groq_client", lambda: mock_groq)

    inc = _create_incident(auth_client, title="Feedback loop verified-only test")
    inv_resp = auth_client.post(f"/api/incidents/{inc['id']}/investigate")
    assert inv_resp.status_code == 200
    inv_id = inv_resp.get_json()["investigation"]["id"]

    # Invalid feedback inputs rejected with 400
    bad_idx = auth_client.post(
        f"/api/incidents/{inc['id']}/investigations/{inv_id}/feedback",
        json={"hypothesis_feedback": {"99": "useful"}},
    )
    assert bad_idx.status_code == 400

    bad_val = auth_client.post(
        f"/api/incidents/{inc['id']}/investigations/{inv_id}/feedback",
        json={"recommendation_feedback": {"0": "invalid_choice"}},
    )
    assert bad_val.status_code == 400

    # Valid feedback saved in SQL ONLY; NEVER triggers Hindsight retain
    fb_resp = auth_client.post(
        f"/api/incidents/{inc['id']}/investigations/{inv_id}/feedback",
        json={
            "hypothesis_feedback": {"0": "useful"},
            "recommendation_feedback": {"0": "helpful"},
            "actual_root_cause": "Retry loop leaked SQLAlchemy sessions.",
        },
    )
    assert fb_resp.status_code == 200
    fb_body = fb_resp.get_json()
    assert fb_body["retained_in_hindsight"] is False
    retain_mock.assert_not_called()
    assert fb_body["feedback"]["hypothesis_feedback"] == {"0": "useful"}
    assert fb_body["feedback"]["recommendation_feedback"] == {"0": "helpful"}
    assert "Retry loop leaked SQLAlchemy sessions." in fb_body["feedback"]["actual_root_cause"]

    # Confirming verified resolution retains in Hindsight with source incident reference and carries feedback=True
    res_resp = auth_client.post(
        f"/api/incidents/{inc['id']}/resolve",
        json={
            "confirmed_root_cause": "Retry loop leaked SQLAlchemy sessions.",
            "fix_applied": "Wrapped DB access in context manager.",
            "verified_by": "arjun.sre",
        },
    )
    assert res_resp.status_code == 200
    res_body = res_resp.get_json()
    assert res_body["resolution"]["hypothesis_accurate"] is True
    assert res_body["resolution"]["stored_in_hindsight"] is True
    retain_mock.assert_called_once()
    assert retain_mock.call_args.kwargs["incident_key"] == inc["incident_key"]
    assert retain_mock.call_args.kwargs["hypothesis_accurate"] is True

    # Reload from SQL confirms persistence
    with app.app_context():
        persisted_inv = db.session.get(Investigation, inv_id)
        assert persisted_inv is not None
        assert persisted_inv.to_dict()["feedback"]["hypothesis_feedback"] == {"0": "useful"}


def test_investigation_gracefully_fails_when_groq_errors_and_never_corrupts_db(
    app, auth_client, monkeypatch
):
    """Groq failure during Phase 6.3 workflow returns 503 safely without saving fake investigations."""
    inc = _create_incident(auth_client, title="Groq failure safeguard check")
    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {"status": "unavailable", "bank_id": "test", "memories": [], "error": "offline"},
    )
    monkeypatch.setattr(
        groq_service,
        "create_groq_client",
        lambda: (_ for _ in ()).throw(
            __import__("app.utils.errors", fromlist=["ProviderUnavailableError"]).ProviderUnavailableError(
                "Groq unavailable"
            )
        ),
    )
    resp = auth_client.post(f"/api/incidents/{inc['id']}/investigate")
    assert resp.status_code == 503
    with app.app_context():
        assert Investigation.query.filter_by(incident_id=inc["id"]).count() == 0
