"""Tests for the Memory Intelligence Engine (recall, explainability, clustering, verified-only retention)."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.extensions import db, limiter
from app.models.investigation import Investigation
from app.services import groq_service, hindsight_service


def _create_incident(
    auth_client,
    *,
    title: str,
    service_name: str = "payment-service",
    environment: str = "staging",
    severity: str = "high",
    category: str = "database",
    symptoms: str = "Database connection pool exhausted during traffic spike.",
) -> dict:
    resp = auth_client.post(
        "/api/incidents",
        json={
            "title": title,
            "service_name": service_name,
            "environment": environment,
            "severity": severity,
            "category": category,
            "symptoms": symptoms,
        },
    )
    assert resp.status_code == 201
    return resp.get_json()


def test_memory_endpoints_require_authentication(client):
    """Both memory recall and intelligence endpoints require a valid Bearer JWT."""
    recall_resp = client.post("/api/memory/recall", json={"query": "connection pool"})
    intel_resp = client.get("/api/memory/intelligence")
    assert recall_resp.status_code == 401
    assert intel_resp.status_code == 401


def test_recall_validates_query_and_sanitizes_secrets(app, auth_client, monkeypatch):
    """Reject too-short queries and redact secrets before sending to Hindsight."""
    bad_resp = auth_client.post("/api/memory/recall", json={"query": "ab"})
    assert bad_resp.status_code == 400
    assert bad_resp.get_json()["error"]["code"] == "validation_error"

    captured_queries: list[str] = []

    class FakeRecallClient:
        def get_bank_config(self, bank_id):
            return {"bank_id": bank_id}

        def recall(self, **kwargs):
            captured_queries.append(kwargs["query"])
            return SimpleNamespace(results=[])

        def close(self):
            return None

    app.config["HINDSIGHT_API_KEY"] = "hsk_test_mock_key_value"
    monkeypatch.setattr(hindsight_service, "create_hindsight_client", lambda: FakeRecallClient())

    resp = auth_client.post(
        "/api/memory/recall",
        json={
            "query": "payment-service timeout with key gsk_1234567890abcdefghij",
            "service_name": "payment-service",
            "environment": "staging",
        },
    )
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["hindsight_status"] == "used"
    assert data["memories"] == []
    assert captured_queries
    assert "gsk_1234567890" not in captured_queries[0]
    assert "[REDACTED" in captured_queries[0]


def test_recall_returns_memories_with_explainability_and_relevance(
    app, auth_client, monkeypatch
):
    """Mocked Hindsight recall enriches returned memories with source incident & match explainability."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "document_id": "doc-1", "error": None},
    )
    inc = _create_incident(auth_client, title="PostgreSQL QueuePool exhaustion")
    inc_key = inc["incident_key"]
    assert (
        auth_client.post(
            f"/api/incidents/{inc['id']}/resolve",
            json={
                "confirmed_root_cause": "Unclosed SQLAlchemy session inside payment retry loop.",
                "fix_applied": "Wrap session usage in context manager and tune pool_size.",
                "prevention_notes": "Alert at 80% pool utilization.",
                "verified_by": "gopi.sre",
            },
        ).status_code
        == 200
    )

    fake_result = SimpleNamespace(
        id="mem-101",
        text=(
            "[ENGINEER-VERIFIED INCIDENT RESOLUTION]\n"
            f"Incident Key: {inc_key}\n"
            "Service: payment-service\n"
            "Environment: staging\n"
            "Confirmed Root Cause: Unclosed SQLAlchemy session inside payment retry loop.\n"
            "Fix Applied: Wrap session usage in context manager and tune pool_size.\n"
        ),
        type="world",
        context="engineer_verified_incident_resolution",
        document_id=f"incidentmind-{inc_key.lower()}-resolution-1",
        metadata={
            "incident_key": inc_key,
            "service_name": "payment-service",
            "environment": "staging",
            "verified_by": "gopi.sre",
        },
        tags=["verified-resolution", "service:payment-service", "env:staging"],
        scores=SimpleNamespace(overall=0.91, semantic=0.89),
        occurred_start=None,
        mentioned_at=None,
    )

    class FakeRecallClient:
        def get_bank_config(self, bank_id):
            return {"bank_id": bank_id}

        def recall(self, **kwargs):
            return SimpleNamespace(results=[fake_result])

        def close(self):
            return None

    app.config["HINDSIGHT_API_KEY"] = "hsk_test_mock_key_value"
    monkeypatch.setattr(hindsight_service, "create_hindsight_client", lambda: FakeRecallClient())

    resp = auth_client.post(
        "/api/memory/recall",
        json={
            "query": "payment-service database pool exhausted timeout",
            "service_name": "payment-service",
            "environment": "staging",
        },
    )
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["hindsight_status"] == "used"
    assert body["count"] == 1

    mem = body["memories"][0]
    exp = mem["explainability"]
    assert exp["source_incident_id"] == inc["id"]
    assert exp["source_incident_key"] == inc_key
    assert exp["verification_status"] == "engineer_verified"
    assert "SQLAlchemy session" in exp["historical_root_cause"]
    assert "context manager" in exp["verified_resolution"]
    assert exp["relevance_score"] == 0.91
    assert any("Exact service match: payment-service" in r for r in exp["match_reasons"])


def test_recall_when_hindsight_unavailable_never_fakes_memories(auth_client, app, monkeypatch):
    """When Hindsight is unconfigured or unreachable, return status=unavailable and empty memories."""
    # Case 1: unconfigured (empty HINDSIGHT_API_KEY in TestConfig)
    resp_unconfigured = auth_client.post(
        "/api/memory/recall",
        json={"query": "redis timeout outage"},
    )
    assert resp_unconfigured.status_code == 200
    body_1 = resp_unconfigured.get_json()
    assert body_1["hindsight_status"] == "unavailable"
    assert body_1["memories"] == []
    assert body_1["count"] == 0
    assert body_1["error"]

    # Case 2: configured, but Hindsight SDK raises network error
    class BrokenClient:
        def get_bank_profile(self, bank_id):
            raise ConnectionError("Hindsight Cloud unreachable")

        def close(self):
            return None

    app.config["HINDSIGHT_API_KEY"] = "hsk_test_mock_key_value"
    monkeypatch.setattr(hindsight_service, "create_hindsight_client", lambda: BrokenClient())
    resp_broken = auth_client.post(
        "/api/memory/recall",
        json={"query": "redis timeout outage"},
    )
    assert resp_broken.status_code == 200
    body_2 = resp_broken.get_json()
    assert body_2["hindsight_status"] == "unavailable"
    assert body_2["memories"] == []
    assert "unreachable" in body_2["error"].lower()


def test_memory_recall_rate_limiting(app, auth_client):
    """POST /api/memory/recall enforces configured rate limits and returns 429."""
    app.config["RATELIMIT_MEMORY_RECALL"] = "2 per minute"
    with app.app_context():
        limiter.enabled = True
        limiter.reset()

    assert auth_client.post("/api/memory/recall", json={"query": "pool timeout 1"}).status_code == 200
    assert auth_client.post("/api/memory/recall", json={"query": "pool timeout 2"}).status_code == 200
    limited = auth_client.post("/api/memory/recall", json={"query": "pool timeout 3"})
    assert limited.status_code == 429
    assert limited.get_json()["error"]["code"] == "rate_limit_exceeded"


def test_intelligence_groups_verified_root_causes_and_excludes_ai_guesses(
    app, auth_client, monkeypatch
):
    """Recurring root causes & runbooks only include verified resolutions, never AI hypotheses."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "error": None},
    )

    inc1 = _create_incident(auth_client, title="Payment DB Pool Exhaustion #1")
    inc2 = _create_incident(auth_client, title="Payment DB Pool Exhaustion #2")
    inc3 = _create_incident(auth_client, title="Unresolved Redis Spike", service_name="cache-api")

    # Resolve inc1 & inc2 with closely related verified root causes
    assert (
        auth_client.post(
            f"/api/incidents/{inc1['id']}/resolve",
            json={
                "confirmed_root_cause": "Database connection pool exhausted due to leaked SQLAlchemy sessions.",
                "fix_applied": "Close sessions via context manager and enable pool_pre_ping.",
                "prevention_notes": "Monitor pool exhaustion metrics.",
                "verified_by": "sre.one",
            },
        ).status_code
        == 200
    )
    assert (
        auth_client.post(
            f"/api/incidents/{inc2['id']}/resolve",
            json={
                "confirmed_root_cause": "Database connection pool exhaustion caused by leaked sessions.",
                "fix_applied": "Increase pool_timeout and wrap retry sessions cleanly.",
                "prevention_notes": "Add connection leak integration check.",
                "verified_by": "sre.two",
            },
        ).status_code
        == 200
    )

    # Insert an unverified AI investigation on inc3 with an unconfirmed AI hypothesis
    with app.app_context():
        inv = Investigation(
            organization_id=inc3["organization_id"],
            incident_id=inc3["id"],
            model_used="openai/gpt-oss-120b",
            summary="Possible Redis eviction storm",
            root_causes_json=json.dumps(
                [
                    {
                        "cause": "UNVERIFIED_AI_HYPOTHESIS_ONLY_NEVER_FACT",
                        "confidence": 0.65,
                        "evidence": ["Latency spike"],
                    }
                ]
            ),
            recommended_actions_json=json.dumps([]),
            recalled_memories_json=json.dumps([]),
            hindsight_status="unavailable",
        )
        db.session.add(inv)
        db.session.commit()

    resp = auth_client.get("/api/memory/intelligence")
    assert resp.status_code == 200
    data = resp.get_json()

    assert data["metrics"]["total_verified_resolutions"] == 2
    assert data["metrics"]["synced_to_hindsight"] == 2
    assert data["metrics"]["unverified_ai_hypotheses_count"] == 1

    # Verify the 2 DB pool resolutions clustered into 1 group with recurrence_count == 2
    assert len(data["root_cause_groups"]) == 1
    group = data["root_cause_groups"][0]
    assert group["recurrence_count"] == 2
    assert group["fact_source"] == "engineer_verified"
    assert len(group["source_incidents"]) == 2

    # Ensure unverified AI guess NEVER leaks into root causes, verified resolutions, or runbooks
    serialized = json.dumps(
        {
            "root_cause_groups": data["root_cause_groups"],
            "verified_resolutions": data["verified_resolutions"],
            "runbook_intelligence": data["runbook_intelligence"],
        }
    )
    assert "UNVERIFIED_AI_HYPOTHESIS_ONLY_NEVER_FACT" not in serialized

    # Verify Runbook Intelligence metadata & source incident linkage
    assert len(data["runbook_intelligence"]) == 1
    rb = data["runbook_intelligence"][0]
    assert rb["advisory_only"] is True
    assert rb["guaranteed"] is False
    assert rb["requires_human_approval"] is True
    assert rb["verified_occurrences"] == 2
    assert len(rb["source_incidents"]) == 2


def test_investigation_attaches_explainability_and_never_retains_unverified_memory(
    auth_client, monkeypatch
):
    """AI investigations explain recalled memory influence and never call Hindsight retain."""
    inc = _create_incident(auth_client, title="Recurring payment DB pool saturation")
    retain_mock = MagicMock()
    monkeypatch.setattr(hindsight_service, "retain_verified_resolution", retain_mock)

    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {
            "status": "used",
            "bank_id": "test-bank",
            "error": None,
            "memories": [
                {
                    "id": "mem-prev",
                    "text": (
                        "[ENGINEER-VERIFIED INCIDENT RESOLUTION]\n"
                        "Incident Key: INC-0001\n"
                        "Service: payment-service\n"
                        "Environment: staging\n"
                        "Confirmed Root Cause: Connection pool leak in payment handler.\n"
                        "Fix Applied: Wrap SQLAlchemy session in context manager.\n"
                    ),
                    "type": "world",
                    "context": "engineer_verified_incident_resolution",
                    "document_id": "incidentmind-inc-0001-resolution-1",
                    "metadata": {
                        "incident_key": "INC-0001",
                        "service_name": "payment-service",
                        "environment": "staging",
                    },
                    "tags": ["verified-resolution", "service:payment-service"],
                    "scores": {"overall": 0.88},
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
                            "summary": "Matches historical pattern seen in INC-0001 for payment-service.",
                            "root_causes": [
                                {
                                    "cause": "Possible connection pool leak in payment handler.",
                                    "confidence": 0.78,
                                    "evidence": ["Similar to INC-0001 context"],
                                }
                            ],
                            "recommended_actions": [
                                {
                                    "action": "Inspect session lifecycle as fixed in INC-0001",
                                    "reason": "Previously resolved pool leak",
                                    "risk": "low",
                                    "requires_approval": True,
                                }
                            ],
                            "warnings": ["Hypothesis requires engineer confirmation."],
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

    # Investigations MUST NEVER retain unverified AI findings into Hindsight
    retain_mock.assert_not_called()

    exp = body["recalled_memories"][0]["explainability"]
    assert exp["source_incident_key"] == "INC-0001"
    assert exp["influenced_investigation"] is True
    assert "INC-0001" in exp["influence_details"]
    assert exp["relevance_score"] == 0.88


def test_investigate_with_use_memory_false_skips_hindsight_recall(auth_client, monkeypatch):
    """Passing use_memory=false skips Hindsight recall and persists memory_enabled=False."""
    inc = _create_incident(auth_client, title="Baseline memory-off comparison test")
    recall_mock = MagicMock()
    monkeypatch.setattr(hindsight_service, "recall_similar_incidents", recall_mock)

    mock_groq = MagicMock()
    mock_groq.chat.completions.create.return_value = SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "summary": "Stateless investigation without recalled history.",
                            "root_causes": [
                                {
                                    "cause": "Possible pool exhaustion",
                                    "confidence": 0.55,
                                    "evidence": ["Symptoms mention saturation"],
                                }
                            ],
                            "recommended_actions": [
                                {
                                    "action": "Inspect active DB connections",
                                    "reason": "Verify saturation",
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

    # Non-boolean use_memory is rejected
    bad = auth_client.post(f"/api/incidents/{inc['id']}/investigate", json={"use_memory": "yes"})
    assert bad.status_code == 400

    resp = auth_client.post(f"/api/incidents/{inc['id']}/investigate", json={"use_memory": False})
    assert resp.status_code == 200
    body = resp.get_json()

    recall_mock.assert_not_called()
    assert body["memory_enabled"] is False
    assert body["investigation"]["memory_enabled"] is False
    assert body["investigation"]["hindsight_status"] == "skipped"
    assert isinstance(body["investigation"]["latency_ms"], int)
    assert body["recalled_memories"] == []
    assert body["providers"]["hindsight"]["status"] == "skipped"


def test_learning_curve_computes_real_chronological_progression(app, auth_client):
    """Learning curve computes real chronological metrics and replay stages without fake data."""
    from datetime import datetime, timedelta, timezone
    from app.models import Incident, Resolution

    now = datetime.now(timezone.utc)
    org_id = int(auth_client._headers["X-Organization-Id"])
    with app.app_context():
        for idx, dur in enumerate((60, 35, 18), start=1):
            created = now - timedelta(days=4 - idx)
            inc = Incident(
                organization_id=org_id,
                incident_key=f"INC-900{idx}",
                title=f"Pool exhaustion #{idx}",
                service_name="checkout-api",
                environment="production",
                severity="high",
                category="database",
                symptoms="QueuePool exhaustion",
                status="resolved",
                created_at=created,
                resolved_at=created + timedelta(minutes=dur),
            )
            db.session.add(inc)
            db.session.flush()
            db.session.add(
                Resolution(
                    organization_id=org_id,
                    incident_id=inc.id,
                    confirmed_root_cause="Database connection pool exhausted due to leaked sessions.",
                    fix_applied=f"Context-managed sessions step {idx}.",
                    verified_by="sre",
                    stored_in_hindsight=True,
                    created_at=created + timedelta(minutes=dur),
                )
            )
        db.session.commit()

    resp = auth_client.get("/api/dashboard/learning-curve")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["summary"]["total_resolved_incidents"] == 3
    assert body["summary"]["recurring_root_cause_patterns"] == 1
    assert len(body["timeline"]) == 3
    assert len(body["replay_stages"]) == 3
    assert body["replay_stages"][0]["prior_verified_memories"] == 0
    assert body["replay_stages"][1]["referenced_incident_keys"] == ["INC-9001"]
    assert body["replay_stages"][2]["time_saved_vs_stage1_minutes"] == 42.0


def test_proactive_pattern_detection_triggers_on_two_plus_matches(app, auth_client, monkeypatch):
    """GET /api/incidents/<id> surfaces proactive_pattern when >=2 prior verified matches exist."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "error": None},
    )

    inc1 = _create_incident(
        auth_client,
        title="Checkout pool exhausted on flash sale #1",
        service_name="checkout-api",
        symptoms="QueuePool limit reached; DB connection pool exhausted.",
    )
    assert (
        auth_client.post(
            f"/api/incidents/{inc1['id']}/resolve",
            json={
                "confirmed_root_cause": "Database connection pool exhausted by leaked sessions.",
                "fix_applied": "Close SQLAlchemy sessions using context managers.",
                "verified_by": "arjun.sre",
            },
        ).status_code
        == 200
    )

    # With only 1 historical match, proactive_pattern must be None
    inc_new = _create_incident(
        auth_client,
        title="New checkout connection pool timeout alert",
        service_name="checkout-api",
        symptoms="Database connection pool exhausted and waiting requests stalled.",
    )
    detail_before = auth_client.get(f"/api/incidents/{inc_new['id']}").get_json()
    assert detail_before["proactive_pattern"] is None

    # Add a 2nd verified resolution with the same root cause pattern
    inc2 = _create_incident(
        auth_client,
        title="Checkout pool exhausted on cart merge #2",
        service_name="checkout-api",
        symptoms="QueuePool saturation and connection pool exhaustion.",
    )
    assert (
        auth_client.post(
            f"/api/incidents/{inc2['id']}/resolve",
            json={
                "confirmed_root_cause": "Database connection pool exhaustion caused by unclosed retry sessions.",
                "fix_applied": "Enable pool_pre_ping=True and context-managed sessions.",
                "verified_by": "priya.sre",
            },
        ).status_code
        == 200
    )

    detail_after = auth_client.get(f"/api/incidents/{inc_new['id']}").get_json()
    pattern = detail_after["proactive_pattern"]
    assert pattern is not None
    assert pattern["detected"] is True
    assert pattern["recurrence_count"] == 2
    assert pattern["advisory_only"] is True
    assert pattern["requires_approval"] is True
    assert len(pattern["matching_incidents"]) == 2
    assert len(pattern["historical_fixes"]) == 2


def test_feedback_loop_accuracy_metrics_and_recall_ranking(app, auth_client, monkeypatch):
    """Engineer feedback updates dashboard accuracy metrics and ranks accurate fixes higher."""
    retain_calls: list[dict] = []

    def fake_retain(**kwargs):
        retain_calls.append(kwargs)
        return {"stored": True, "bank_id": "test", "document_id": "doc-fb", "error": None}

    monkeypatch.setattr(hindsight_service, "retain_verified_resolution", fake_retain)
    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {"status": "used", "bank_id": "test", "memories": [], "error": None},
    )
    mock_groq = MagicMock()
    mock_groq.chat.completions.create.return_value = SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(
                    content=json.dumps(
                        {
                            "summary": "Connection pool exhaustion.",
                            "root_causes": [
                                {"cause": "Session leak", "confidence": 0.8, "evidence": ["QueuePool"]}
                            ],
                            "recommended_actions": [
                                {
                                    "action": "Use context manager",
                                    "reason": "Close session",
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

    # Create and investigate two incidents with memory ON
    inc_a = _create_incident(auth_client, title="Pool exhaustion feedback A", service_name="checkout-api")
    inc_b = _create_incident(auth_client, title="Pool exhaustion feedback B", service_name="checkout-api")
    assert auth_client.post(f"/api/incidents/{inc_a['id']}/investigate").status_code == 200
    assert auth_client.post(f"/api/incidents/{inc_b['id']}/investigate").status_code == 200

    res_a = auth_client.post(
        f"/api/incidents/{inc_a['id']}/resolve",
        json={
            "confirmed_root_cause": "Leaked DB sessions in retry loop.",
            "fix_applied": "Close sessions via context manager.",
            "verified_by": "arjun.sre",
            "top_hypothesis_correct": True,
        },
    )
    assert res_a.status_code == 200
    assert res_a.get_json()["resolution"]["hypothesis_accurate"] is True
    assert retain_calls[0]["hypothesis_accurate"] is True

    res_b = auth_client.post(
        f"/api/incidents/{inc_b['id']}/resolve",
        json={
            "confirmed_root_cause": "PgBouncer DNS mismatch.",
            "fix_applied": "Updated DNS target.",
            "verified_by": "priya.sre",
            "top_hypothesis_correct": False,
        },
    )
    assert res_b.status_code == 200
    assert res_b.get_json()["resolution"]["hypothesis_accurate"] is False

    stats = auth_client.get("/api/dashboard/stats").get_json()
    acc = stats["ai_accuracy_metrics"]
    assert acc["evaluated_resolutions"] == 2
    assert acc["accurate_count"] == 1
    assert acc["with_memory_evaluated"] == 2
    assert acc["ai_accuracy_with_memory_pct"] == 50.0

    # Recall re-ranking: inc_a (0.82 base + 0.15 feedback boost = 0.97) ranks ahead of inc_b (0.85 base - 0.10 = 0.75)
    mem_b = SimpleNamespace(
        id="m-b",
        text=f"Incident Key: {inc_b['incident_key']}",
        type="world",
        context="engineer_verified_incident_resolution",
        document_id=None,
        metadata={"incident_key": inc_b["incident_key"]},
        tags=["verified-resolution"],
        scores={"overall": 0.85},
        occurred_start=None,
        mentioned_at=None,
    )
    mem_a = SimpleNamespace(
        id="m-a",
        text=f"Incident Key: {inc_a['incident_key']}",
        type="world",
        context="engineer_verified_incident_resolution",
        document_id=None,
        metadata={"incident_key": inc_a["incident_key"]},
        tags=["verified-resolution", "feedback:confirmed-correct"],
        scores={"overall": 0.82},
        occurred_start=None,
        mentioned_at=None,
    )

    class FakeRecall:
        def get_bank_config(self, bank_id):
            return {"bank_id": bank_id}

        def recall(self, **_kw):
            return SimpleNamespace(results=[mem_b, mem_a])

        def close(self):
            return None

    app.config["HINDSIGHT_API_KEY"] = "hsk_test_mock_key_value"
    monkeypatch.setattr(hindsight_service, "create_hindsight_client", lambda: FakeRecall())

    recall_resp = auth_client.post(
        "/api/memory/recall",
        json={"query": "checkout pool exhaustion"},
    )
    assert recall_resp.status_code == 200
    memories = recall_resp.get_json()["memories"]
    assert memories[0]["id"] == "m-a"
    assert memories[0]["explainability"]["feedback_confirmed_accurate"] is True
    assert memories[1]["id"] == "m-b"


def test_demo_scenario_endpoint_seeds_and_stages_open_incident(app, auth_client, monkeypatch):
    """POST /api/demo/scenario idempotently seeds 25 history records and opens a live incident."""
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test-bank", "error": None},
    )

    resp = auth_client.post("/api/demo/scenario")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["created_live_incident"] is True
    assert body["incident"]["service_name"] == "checkout-api"
    assert body["incident"]["status"] == "open"
    assert body["seed_summary"]["inserted"] == 25

    # Re-running does not duplicate seed records or open live incidents
    resp2 = auth_client.post("/api/demo/scenario")
    assert resp2.status_code == 200
    body2 = resp2.get_json()
    assert body2["created_live_incident"] is False
    assert body2["incident"]["id"] == body["incident"]["id"]
    assert body2["seed_summary"] is None


def test_memory_search_get_and_post_endpoint_and_noise_filtering(app, auth_client, monkeypatch):
    """GET & POST /api/memory/search validate input, search Hindsight, and filter irrelevant noise."""
    # Empty / short query rejected
    assert auth_client.get("/api/memory/search?q=x").status_code == 400
    assert auth_client.post("/api/memory/search", json={"query": "  "}).status_code == 400

    inc = _create_incident(
        auth_client,
        title="Checkout API pool saturation incident",
        service_name="checkout-api",
        severity="critical",
        category="database",
    )
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "error": None},
    )
    assert (
        auth_client.post(
            f"/api/incidents/{inc['id']}/resolve",
            json={
                "confirmed_root_cause": "SQLAlchemy session leak in checkout handler.",
                "fix_applied": "Close DB session in context manager.",
                "verified_by": "arjun.sre",
            },
        ).status_code
        == 200
    )

    relevant_mem = SimpleNamespace(
        id="mem-rel",
        text=f"Incident Key: {inc['incident_key']}\nService: checkout-api\nConfirmed Root Cause: SQLAlchemy session leak",
        type="world",
        context="engineer_verified_incident_resolution",
        document_id=None,
        metadata={"incident_key": inc["incident_key"], "service_name": "checkout-api", "category": "database"},
        tags=["verified-resolution", "service:checkout-api"],
        scores={"overall": 0.87},
        occurred_start=None,
        mentioned_at=None,
    )
    irrelevant_noise = SimpleNamespace(
        id="mem-noise",
        text="Unrelated marketing blog typography spacing change.",
        type="world",
        context="other",
        document_id=None,
        metadata={"service_name": "docs-site", "category": "ui"},
        tags=["service:docs-site"],
        scores={"overall": 0.11},
        occurred_start=None,
        mentioned_at=None,
    )

    captured_recall_queries: list[str] = []

    class FakeSearchClient:
        def get_bank_config(self, bank_id):
            return {"bank_id": bank_id}

        def recall(self, **kwargs):
            captured_recall_queries.append(kwargs["query"])
            return SimpleNamespace(results=[relevant_mem, irrelevant_noise])

        def close(self):
            return None

    app.config["HINDSIGHT_API_KEY"] = "hsk_test_mock_key_value"
    monkeypatch.setattr(hindsight_service, "create_hindsight_client", lambda: FakeSearchClient())

    # 1. GET /api/memory/search works directly
    get_resp = auth_client.get(
        "/api/memory/search?q=checkout%20session%20leak&service=checkout-api"
    )
    assert get_resp.status_code == 200
    get_body = get_resp.get_json()
    assert get_body["hindsight_status"] == "used"
    assert get_body["count"] == 2  # direct search returns raw Hindsight matches with explainability

    # 2. Automatic investigation recall includes Severity and filters low-score irrelevant noise
    with app.app_context():
        recall_out = hindsight_service.recall_similar_incidents(
            {
                "service_name": "checkout-api",
                "environment": "staging",
                "severity": "critical",
                "category": "database",
                "title": "Checkout DB pool timeout",
                "symptoms": "Requests stalled on QueuePool.",
                "error_logs": "QueuePool timeout",
            },
            client=FakeSearchClient(),
        )
        assert recall_out["status"] == "used"
        assert "Severity: critical" in captured_recall_queries[-1]
        returned_ids = [m["id"] for m in recall_out["memories"]]
        assert "mem-rel" in returned_ids
        assert "mem-noise" not in returned_ids
