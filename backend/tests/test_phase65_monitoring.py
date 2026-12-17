"""Phase 6.5 tests for telemetry ingestion, deterministic detection rules, deduplication, and guarded auto-AI."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from app.extensions import limiter
from app.models import (
    AgentActivityEvent,
    DetectedAnomaly,
    Incident,
    Investigation,
    Resolution,
    TelemetryEvent,
)
from app.utils.errors import ProviderUnavailableError


def _mock_groq_analysis(*args, **kwargs):
    return (
        {
            "summary": "Upstream payment gateway failing health checks.",
            "root_causes": [
                {
                    "cause": "Upstream gateway socket exhaustion during traffic burst",
                    "confidence": 0.81,
                    "evidence": ["HTTP 502 Bad Gateway reported in checkout-api telemetry"],
                }
            ],
            "recommended_actions": [
                {
                    "action": "Inspect upstream gateway pool utilization and circuit breaker state",
                    "reason": "Verify upstream saturation before restarting pods",
                    "risk": "low",
                    "requires_approval": True,
                }
            ],
            "warnings": ["Requires SRE review prior to production changes."],
        },
        "llama-3.3-70b-versatile",
    )


def test_telemetry_validation_and_secret_sanitization(auth_client):
    """Invalid telemetry payloads return 400; secrets in message/metadata are stripped before persistence."""
    assert auth_client.post("/api/monitoring/telemetry", json={}).status_code == 400
    assert (
        auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "checkout-api",
                "environment": "production",
                "log_level": "not_a_level",
                "error_message": "Something broke",
                "source": "k8s",
            },
        ).status_code
        == 400
    )
    assert (
        auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "checkout-api",
                "environment": "production",
                "log_level": "error",
                "error_message": "Something broke",
                "source": "k8s",
                "timestamp": "invalid-timestamp",
            },
        ).status_code
        == 400
    )
    assert (
        auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "checkout-api",
                "environment": "production",
                "log_level": "error",
                "error_message": "Something broke",
                "source": "k8s",
                "metadata": "must-be-object",
            },
        ).status_code
        == 400
    )

    resp = auth_client.post(
        "/api/monitoring/telemetry",
        json={
            "service_name": "billing-api",
            "environment": "staging",
            "log_level": "info",
            "source": "app-logger",
            "error_message": (
                "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig "
                "password=super-raw-secret-password api_key=gsk_leaked_key_1234567890"
            ),
            "metadata": {
                "api_key": "secret-token-value",
                "jwt": "eyJhbGciOiJIUzI1NiJ9.aaa.bbb",
                "database_password": "pg_password_secret",
                "host": "billing-pod-1",
            },
        },
    )
    assert resp.status_code == 201
    tel = resp.get_json()["telemetry"]
    assert "super-raw-secret-password" not in tel["error_message"]
    assert "gsk_leaked_key_1234567890" not in tel["error_message"]
    assert "eyJhbGciOiJIUzI1NiJ9" not in tel["error_message"]
    assert tel["metadata"]["api_key"] == "[REDACTED]"
    assert tel["metadata"]["jwt"] == "[REDACTED]"
    assert tel["metadata"]["database_password"] == "[REDACTED]"
    assert tel["metadata"]["host"] == "billing-pod-1"


def test_deterministic_detection_rules_thresholds_windows_and_deduplication(auth_client, app):
    """Verify threshold enforcement, detection window scoping, deduplication, and alert lifecycle."""
    # Configure deterministic thresholds
    r_cfg = auth_client.patch(
        "/api/monitoring/config",
        json={
            "monitored_services": ["checkout-api", "auth-service"],
            "monitored_environments": ["production"],
            "error_spike_threshold": 3,
            "critical_repeat_threshold": 2,
            "frequency_threshold": 4,
            "detection_window_minutes": 10,
            "auto_create_incident": True,
            "auto_investigate": False,
        },
    )
    assert r_cfg.status_code == 200
    assert r_cfg.get_json()["error_spike_threshold"] == 3

    # Out-of-scope service / environment does not trigger alerts or incidents
    r_out = auth_client.post(
        "/api/monitoring/telemetry",
        json={
            "service_name": "unmonitored-worker",
            "environment": "production",
            "log_level": "critical",
            "source": "worker-agent",
            "error_message": "HTTP 502 Bad Gateway downstream error",
        },
    )
    assert r_out.status_code == 201
    assert r_out.get_json()["monitoring_scope"] == "out_of_scope"
    assert r_out.get_json()["anomalies_detected"] == []
    assert r_out.get_json()["incident"] is None

    now = datetime.now(timezone.utc)
    # Event outside 10m window should not count toward current spike threshold
    old_ts = (now - timedelta(minutes=25)).isoformat()
    r_old = auth_client.post(
        "/api/monitoring/telemetry",
        json={
            "service_name": "auth-service",
            "environment": "production",
            "log_level": "error",
            "source": "auth-pod",
            "timestamp": old_ts,
            "error_message": "Unhandled NullPointerException during token parsing",
        },
    )
    assert r_old.status_code == 201
    assert r_old.get_json()["anomalies_detected"] == []

    # Send 2 errors inside window (below error_spike_threshold=3) -> no spike anomaly yet
    for idx in range(2):
        r_err = auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "auth-service",
                "environment": "production",
                "log_level": "error",
                "source": "auth-pod",
                "timestamp": (now - timedelta(minutes=2 - idx)).isoformat(),
                "error_message": "Unhandled NullPointerException during token parsing",
            },
        )
        assert r_err.status_code == 201
        assert r_err.get_json()["anomalies_detected"] == []

    # 3rd error inside window hits sudden_error_spike=3 -> creates incident INC-0001
    r_trigger = auth_client.post(
        "/api/monitoring/telemetry",
        json={
            "service_name": "auth-service",
            "environment": "production",
            "log_level": "error",
            "source": "auth-pod",
            "timestamp": now.isoformat(),
            "error_message": "Unhandled NullPointerException during token parsing",
        },
    )
    assert r_trigger.status_code == 201
    trig_body = r_trigger.get_json()
    assert trig_body["incident_created"] is True
    assert trig_body["incident_deduplicated"] is False
    assert any(a["rule_name"] == "sudden_error_spike" for a in trig_body["anomalies_detected"])
    inc_id = trig_body["incident"]["id"]

    # 4th matching error hits both spike and frequency_threshold=4 -> deduplicated onto same active Incident
    r_dup = auth_client.post(
        "/api/monitoring/telemetry",
        json={
            "service_name": "auth-service",
            "environment": "production",
            "log_level": "error",
            "source": "auth-pod",
            "timestamp": (now + timedelta(seconds=5)).isoformat(),
            "error_message": "Unhandled NullPointerException during token parsing",
        },
    )
    assert r_dup.status_code == 201
    dup_body = r_dup.get_json()
    assert dup_body["incident_created"] is False
    assert dup_body["incident_deduplicated"] is True
    assert dup_body["incident"]["id"] == inc_id

    with app.app_context():
        assert Incident.query.filter_by(service_name="auth-service").count() == 1
        assert TelemetryEvent.query.filter_by(incident_id=inc_id).count() >= 4
        # Auto-incident recorded timeline events and zero verified resolutions
        event_types = [
            e.event_type
            for e in AgentActivityEvent.query.filter_by(incident_id=inc_id).all()
        ]
        assert "incident_received" in event_types
        assert "input_sanitized" in event_types
        assert Resolution.query.filter_by(incident_id=inc_id).count() == 0

    # Manual alert acknowledge / resolve works without marking incident resolved automatically
    anom_id = dup_body["anomalies_detected"][0]["id"]
    r_ack = auth_client.patch(
        f"/api/monitoring/alerts/{anom_id}", json={"status": "acknowledged"}
    )
    assert r_ack.status_code == 200
    assert r_ack.get_json()["status"] == "acknowledged"


def test_auto_investigation_activation_dedup_hindsight_nonblocking_and_never_verifies(
    auth_client, app
):
    """Verify eligible critical availability failures trigger AI once, survive Hindsight outage, and never auto-verify."""
    auth_client.patch(
        "/api/monitoring/config",
        json={
            "monitored_services": [],
            "monitored_environments": ["production"],
            "auto_create_incident": True,
            "auto_investigate": True,
        },
    )

    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={
            "status": "unavailable",
            "bank_id": "incidentmind-incidents",
            "memories": [],
            "error": "Hindsight Cloud unreachable",
        },
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_analysis,
    ) as groq_mock:
        # 1st critical availability failure -> creates incident & triggers AI once
        r1 = auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "checkout-api",
                "environment": "production",
                "log_level": "critical",
                "source": "ingress-gateway",
                "error_message": "HTTP 502 Bad Gateway from upstream payment node",
            },
        )
        assert r1.status_code == 201
        b1 = r1.get_json()
        assert b1["incident_created"] is True
        assert b1["auto_investigation"]["status"] == "triggered"
        assert b1["auto_investigation"]["investigation"] is not None
        assert groq_mock.call_count == 1
        inc_id = b1["incident"]["id"]

        # 2nd identical failure while incident is still open -> deduplicated + duplicate AI call prevented
        r2 = auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "checkout-api",
                "environment": "production",
                "log_level": "critical",
                "source": "ingress-gateway",
                "error_message": "HTTP 502 Bad Gateway from upstream payment node",
            },
        )
        assert r2.status_code == 201
        b2 = r2.get_json()
        assert b2["incident_deduplicated"] is True
        assert b2["auto_investigation"]["status"] == "skipped_duplicate"
        assert groq_mock.call_count == 1

    with app.app_context():
        assert Investigation.query.filter_by(incident_id=inc_id).count() == 1
        assert Resolution.query.filter_by(incident_id=inc_id).count() == 0

    r_overview = auth_client.get("/api/monitoring/overview")
    assert r_overview.status_code == 200
    ov = r_overview.get_json()
    assert ov["summary"]["active_alerts_count"] >= 1
    assert ov["summary"]["auto_created_incidents_count"] == 1
    assert ov["service_health"][0]["service_name"] == "checkout-api"
    assert ov["service_health"][0]["status"] == "critical"


def test_auto_investigation_failure_and_groq_rate_limit_protection(auth_client, app):
    """Groq failure does not abort telemetry ingestion; Groq per-min burst limit defers excess auto-investigations."""
    auth_client.patch(
        "/api/monitoring/config",
        json={"auto_create_incident": True, "auto_investigate": True},
    )

    # Case 1: Groq provider failure stays non-fatal to telemetry ingestion & keeps incident
    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={"status": "used", "bank_id": "b", "memories": [], "error": None},
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=ProviderUnavailableError("Groq provider unavailable: key gsk_secret_12345"),
    ):
        r_fail = auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "orders-api",
                "environment": "production",
                "log_level": "critical",
                "source": "api-gateway",
                "error_message": "HTTP 503 Service Unavailable",
            },
        )
        assert r_fail.status_code == 201
        body = r_fail.get_json()
        assert body["incident_created"] is True
        assert body["auto_investigation"]["status"] == "failed"
        assert "gsk_secret_12345" not in (body["auto_investigation"]["detail"] or "")

    # Case 2: Groq burst rate limit reached -> subsequent service auto-incident is rate_limited
    app.config["RATELIMIT_INVESTIGATE"] = "1 per minute"
    with patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_analysis,
    ) as groq_mock:
        r_rl = auth_client.post(
            "/api/monitoring/telemetry",
            json={
                "service_name": "search-indexer",
                "environment": "production",
                "log_level": "critical",
                "source": "k8s-probe",
                "error_message": "HTTP 502 Bad Gateway on readiness probe",
            },
        )
        assert r_rl.status_code == 201
        rl_body = r_rl.get_json()
        assert rl_body["incident_created"] is True
        assert rl_body["auto_investigation"]["status"] == "rate_limited"
        assert groq_mock.call_count == 0


def test_telemetry_endpoint_rate_limiting(app, auth_client, make_token):
    """Verify Flask-Limiter enforces RATELIMIT_TELEMETRY on POST /api/monitoring/telemetry."""
    app.config["RATELIMIT_ENABLED"] = True
    app.config["RATELIMIT_TELEMETRY"] = "2 per minute"
    limiter.enabled = True
    limiter.reset()

    token = make_token()
    headers = {
        "Authorization": f"Bearer {token}",
        "X-Organization-Id": auth_client._headers["X-Organization-Id"],
    }
    with app.test_client() as c:
        payload = {
            "service_name": "ratelimit-svc",
            "environment": "staging",
            "log_level": "info",
            "source": "unit-test",
            "error_message": "Heartbeat nominal check",
        }
        assert c.post("/api/monitoring/telemetry", headers=headers, json=payload).status_code == 201
        assert c.post("/api/monitoring/telemetry", headers=headers, json=payload).status_code == 201
        r3 = c.post("/api/monitoring/telemetry", headers=headers, json=payload)
        assert r3.status_code == 429
        assert r3.get_json()["error"]["code"] == "rate_limit_exceeded"
