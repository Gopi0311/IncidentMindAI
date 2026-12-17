"""Phase 6.4 tests for persistent AgentActivityEvent tracking and execution observability."""

from unittest.mock import patch

from app.models import AgentActivityEvent, Investigation
from app.services import activity_service
from app.utils.errors import ProviderUnavailableError


def _create_sample_incident(auth_client, *, title: str = "Checkout API DB pool exhaustion") -> dict:
    resp = auth_client.post(
        "/api/incidents",
        json={
            "title": title,
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "critical",
            "category": "database",
            "symptoms": "SQLAlchemy QueuePool exhausted with 30s connection timeouts.",
            "error_logs": (
                "ERROR Pool timeout after 30.00s\n"
                "token=supersecret_token_should_not_leak\n"
                "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
            ),
        },
    )
    assert resp.status_code == 201
    return resp.get_json()


def _mock_groq_success(*args, **kwargs):
    return (
        {
            "summary": "Connection pool exhaustion caused by unclosed sessions.",
            "root_causes": [
                {
                    "cause": "Long-running transactions holding SQLAlchemy QueuePool slots",
                    "confidence": 0.84,
                    "evidence": ["QueuePool timeout after 30.00s in checkout-api"],
                }
            ],
            "recommended_actions": [
                {
                    "action": "Inspect slow queries in pg_stat_activity",
                    "reason": "Identify queries holding connections open",
                    "risk": "low",
                    "requires_approval": True,
                }
            ],
            "warnings": ["Hypotheses require SRE confirmation before remediation."],
        },
        "llama-3.3-70b-versatile",
    )


def test_full_lifecycle_activity_events_chronological_and_scoped(auth_client):
    """Incident creation, investigation, feedback, and resolution record real chronological events."""
    incident = _create_sample_incident(auth_client)
    inc_id = incident["id"]

    # Immediately after creation, incident_received is persisted
    r_initial = auth_client.get(f"/api/incidents/{inc_id}/activity")
    assert r_initial.status_code == 200
    initial_body = r_initial.get_json()
    assert initial_body["incident_id"] == inc_id
    assert [e["event_type"] for e in initial_body["items"]] == ["incident_received"]

    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={
            "status": "used",
            "bank_id": "incidentmind-incidents",
            "memories": [
                {
                    "text": "INC-0001 checkout-api pool exhausted fixed by closing idle transactions.",
                    "score": 0.91,
                    "metadata": {
                        "incident_key": "INC-0001",
                        "service_name": "checkout-api",
                        "environment": "production",
                        "verified": "true",
                    },
                }
            ],
            "error": None,
        },
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_success,
    ), patch(
        "app.services.hindsight_service.retain_verified_resolution",
        return_value={
            "stored": True,
            "bank_id": "incidentmind-incidents",
            "document_id": "doc-64-1",
            "operation_id": "op-64-1",
            "error": None,
        },
    ):
        r_inv = auth_client.post(f"/api/incidents/{inc_id}/investigate", json={"use_memory": True})
        assert r_inv.status_code == 200
        inv_id = r_inv.get_json()["investigation"]["id"]

        # Polling incremental endpoint for this investigation returns all stage events in order
        r_inv_act = auth_client.get(
            f"/api/incidents/{inc_id}/investigations/{inv_id}/activity"
        )
        assert r_inv_act.status_code == 200
        inv_events = r_inv_act.get_json()["items"]
        assert [e["event_type"] for e in inv_events] == [
            "input_sanitized",
            "memory_recall_started",
            "memory_recall_completed",
            "memory_ranking_completed",
            "groq_analysis_started",
            "groq_analysis_completed",
            "evidence_correlation_completed",
            "recommendation_generated",
        ]
        # Started events transition cleanly out of running state upon completion
        assert all(e["status"] != "running" for e in inv_events)
        assert all(e["investigation_id"] == inv_id for e in inv_events)

        # Submit engineer feedback
        r_fb = auth_client.post(
            f"/api/incidents/{inc_id}/investigations/{inv_id}/feedback",
            json={"hypothesis_feedback": {"0": "useful"}},
        )
        assert r_fb.status_code == 200

        # Verify & retain resolution
        r_res = auth_client.post(
            f"/api/incidents/{inc_id}/resolve",
            json={
                "confirmed_root_cause": "Unclosed read sessions pinned checkout-api DB pool",
                "fix_applied": "Added context-manager cleanup and idle_in_transaction_session_timeout",
                "prevention_notes": "Enforce pool checkout limit alert at 80%.",
                "verified_by": "sre@incidentmind.test",
            },
        )
        assert r_res.status_code == 200

        # Retry duplicate resolve to verify skipped retention event
        r_res_dup = auth_client.post(
            f"/api/incidents/{inc_id}/resolve",
            json={
                "confirmed_root_cause": "Unclosed read sessions pinned checkout-api DB pool",
                "fix_applied": "Added context-manager cleanup and idle_in_transaction_session_timeout",
                "prevention_notes": "Enforce pool checkout limit alert at 80%.",
                "verified_by": "sre@incidentmind.test",
            },
        )
        assert r_res_dup.status_code == 200

    r_all = auth_client.get(f"/api/incidents/{inc_id}/activity?per_page=100")
    assert r_all.status_code == 200
    all_events = r_all.get_json()["items"]
    assert [e["event_type"] for e in all_events] == [
        "incident_received",
        "input_sanitized",
        "memory_recall_started",
        "memory_recall_completed",
        "memory_ranking_completed",
        "groq_analysis_started",
        "groq_analysis_completed",
        "evidence_correlation_completed",
        "recommendation_generated",
        "engineer_feedback_received",
        "resolution_verified",
        "memory_retained",
        "memory_retained",
    ]
    assert all_events[-2]["status"] == "success"
    assert all_events[-1]["status"] == "skipped"


def test_memory_off_baseline_records_skipped_stages(auth_client):
    """Running with use_memory=False records skipped memory recall and ranking stages."""
    incident = _create_sample_incident(auth_client, title="Baseline memory off incident")
    inc_id = incident["id"]

    with patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_success,
    ):
        r_inv = auth_client.post(
            f"/api/incidents/{inc_id}/investigate", json={"use_memory": False}
        )
        assert r_inv.status_code == 200
        inv_id = r_inv.get_json()["investigation"]["id"]

    r_act = auth_client.get(f"/api/incidents/{inc_id}/investigations/{inv_id}/activity")
    assert r_act.status_code == 200
    by_type = {item["event_type"]: item for item in r_act.get_json()["items"]}
    assert by_type["memory_recall_completed"]["status"] == "skipped"
    assert by_type["memory_ranking_completed"]["status"] == "skipped"


def test_failed_groq_investigation_persists_failure_event_without_fake_investigation(
    auth_client, app
):
    """When Groq fails, investigation_failed is recorded cleanly and no Investigation is saved."""
    incident = _create_sample_incident(auth_client, title="Groq failure observability test")
    inc_id = incident["id"]

    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={
            "status": "unavailable",
            "bank_id": "incidentmind-incidents",
            "memories": [],
            "error": "Hindsight API key missing (gsk_should_never_leak).",
        },
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=ProviderUnavailableError("Groq provider unavailable: key gsk_testsecretkey12345 invalid."),
    ):
        r_fail = auth_client.post(f"/api/incidents/{inc_id}/investigate")
        assert r_fail.status_code == 503

    with app.app_context():
        assert Investigation.query.filter_by(incident_id=inc_id).count() == 0

    r_act = auth_client.get(f"/api/incidents/{inc_id}/activity")
    assert r_act.status_code == 200
    items = r_act.get_json()["items"]
    event_types = [e["event_type"] for e in items]
    assert "memory_recall_completed" in event_types
    assert "investigation_failed" in event_types

    failed_event = [e for e in items if e["event_type"] == "investigation_failed"][0]
    assert failed_event["status"] == "failed"
    assert failed_event["duration_ms"] is not None
    assert "gsk_testsecretkey12345" not in failed_event["description"]
    assert "gsk_testsecretkey12345" not in str(failed_event["metadata"])


def test_activity_ownership_validation_and_pagination(auth_client):
    """Verify 404 on mismatched investigation-incident ownership and clean pagination."""
    inc1 = _create_sample_incident(auth_client, title="Ownership test incident 1")
    inc2 = _create_sample_incident(auth_client, title="Ownership test incident 2")

    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={"status": "used", "bank_id": "b", "memories": [], "error": None},
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_success,
    ):
        r_inv = auth_client.post(f"/api/incidents/{inc1['id']}/investigate")
        assert r_inv.status_code == 200
        inv1_id = r_inv.get_json()["investigation"]["id"]

    # Mismatched ownership -> 404
    r_mismatch = auth_client.get(
        f"/api/incidents/{inc2['id']}/investigations/{inv1_id}/activity"
    )
    assert r_mismatch.status_code == 404

    # Missing incident -> 404
    r_missing = auth_client.get("/api/incidents/999999/activity")
    assert r_missing.status_code == 404

    # Pagination: page 1 with per_page=2
    r_p1 = auth_client.get(f"/api/incidents/{inc1['id']}/activity?page=1&per_page=2")
    assert r_p1.status_code == 200
    p1 = r_p1.get_json()
    assert len(p1["items"]) == 2
    assert p1["pagination"]["has_next"] is True
    assert p1["pagination"]["page"] == 1

    # Invalid pagination -> 400
    assert auth_client.get(f"/api/incidents/{inc1['id']}/activity?page=0").status_code == 400
    assert (
        auth_client.get(f"/api/incidents/{inc1['id']}/activity?per_page=101").status_code
        == 400
    )


def test_sensitive_metadata_sanitization_strips_secrets(auth_client, app):
    """Sensitive keys (api_key, token, password, jwt) and secret values must always be redacted."""
    incident = _create_sample_incident(auth_client, title="Metadata sanitization check")

    with app.app_context():
        ev = activity_service.record_activity_event(
            incident_id=incident["id"],
            event_type="input_sanitized",
            event_title="Checked Bearer eyJhbGciOiJIUzI1NiJ9.aaa.bbb",
            description="Password password=my-raw-password must not persist",
            status="success",
            metadata={
                "api_key": "gsk_super_secret_key",
                "jwt_token": "eyJhbGciOiJIUzI1NiJ9.xxx.yyy",
                "nested": {
                    "database_password": "pg_secret_password",
                    "safe_flag": True,
                    "safe_log": "Connected with token=abc123secretvalue",
                },
            },
        )
        assert isinstance(ev, AgentActivityEvent)

    r_act = auth_client.get(f"/api/incidents/{incident['id']}/activity")
    assert r_act.status_code == 200
    serialized = str(r_act.get_json())
    assert "gsk_super_secret_key" not in serialized
    assert "pg_secret_password" not in serialized
    assert "my-raw-password" not in serialized
    assert "abc123secretvalue" not in serialized
    assert "eyJhbGciOiJIUzI1NiJ9.xxx.yyy" not in serialized
    last_meta = r_act.get_json()["items"][-1]["metadata"]
    assert last_meta["api_key"] == "[REDACTED]"
    assert last_meta["jwt_token"] == "[REDACTED]"
    assert last_meta["nested"]["database_password"] == "[REDACTED]"
    assert last_meta["nested"]["safe_flag"] is True


def test_observability_metrics_endpoint_computes_real_rates(auth_client):
    """GET /api/dashboard/observability computes success rates and averages from persisted events."""
    # Empty state returns clean zeros / None (never fabricated percentages)
    r_empty = auth_client.get("/api/dashboard/observability")
    assert r_empty.status_code == 200
    empty = r_empty.get_json()
    assert empty["total_investigations"] == 0
    assert empty["memory_recall_success_rate_pct"] is None
    assert empty["groq_success_rate_pct"] is None

    inc1 = _create_sample_incident(auth_client, title="Obs run 1 success")
    inc2 = _create_sample_incident(auth_client, title="Obs run 2 failure")

    # Run 1: Hindsight + Groq both succeed
    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={"status": "used", "bank_id": "b", "memories": [], "error": None},
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_success,
    ):
        assert (
            auth_client.post(f"/api/incidents/{inc1['id']}/investigate").status_code
            == 200
        )

    # Run 2: Hindsight unavailable, Groq fails
    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={
            "status": "unavailable",
            "bank_id": "b",
            "memories": [],
            "error": "Timeout",
        },
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=ProviderUnavailableError("Groq timeout"),
    ):
        assert (
            auth_client.post(f"/api/incidents/{inc2['id']}/investigate").status_code
            == 503
        )

    r_obs = auth_client.get("/api/dashboard/observability")
    assert r_obs.status_code == 200
    obs = r_obs.get_json()
    assert obs["total_investigations"] == 2
    assert obs["successful_investigations"] == 1
    assert obs["failed_investigations"] == 1
    assert obs["memory_recall_attempts"] == 2
    assert obs["memory_recall_success_count"] == 1
    assert obs["memory_recall_success_rate_pct"] == 50.0
    assert obs["groq_analysis_attempts"] == 2
    assert obs["groq_analysis_success_count"] == 1
    assert obs["groq_success_rate_pct"] == 50.0
    assert obs["average_investigation_duration_ms"] is not None
