"""Comprehensive pytest suite for IncidentMind AI Milestone 2."""

from datetime import datetime, timedelta, timezone
from sqlalchemy import inspect

from app.extensions import db
from app.models import Incident
from seed import seed_sample_incidents


def _create_sample_payload(**overrides) -> dict:
    """Return a valid incident creation payload with optional overrides."""
    payload = {
        "title": "PostgreSQL connection pool saturated",
        "service_name": "payments-api",
        "environment": "production",
        "severity": "critical",
        "category": "database",
        "symptoms": "Checkout requests timing out waiting for DB connections.",
        "error_logs": "QueuePool limit of size 20 overflow 10 reached",
    }
    payload.update(overrides)
    return payload


def test_database_initialization_and_health(app, client):
    """Verify SQLite tables are initialized and /api/health reports healthy status."""
    with app.app_context():
        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        assert {"incidents", "investigations", "resolutions"}.issubset(tables)

    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    assert body["database"] == {"engine": "sqlite", "status": "ok"}


def test_create_incident(auth_client):
    """Verify POST /api/incidents validates, generates incident_key, and persists."""
    resp = auth_client.post("/api/incidents", json=_create_sample_payload())
    assert resp.status_code == 201
    data = resp.get_json()
    assert data["id"] == 1
    assert data["incident_key"] == "INC-0001"
    assert data["status"] == "open"
    assert data["severity"] == "critical"
    assert data["resolved_at"] is None

    second = auth_client.post(
        "/api/incidents",
        json=_create_sample_payload(title="Second incident", severity="medium"),
    )
    assert second.status_code == 201
    assert second.get_json()["incident_key"] == "INC-0002"


def test_list_incidents_and_pagination(auth_client):
    """Verify GET /api/incidents returns paginated items ordered newest first."""
    for idx in range(1, 6):
        resp = auth_client.post(
            "/api/incidents",
            json=_create_sample_payload(title=f"Incident number {idx}"),
        )
        assert resp.status_code == 201

    page_1 = auth_client.get("/api/incidents?page=1&per_page=2")
    assert page_1.status_code == 200
    body_1 = page_1.get_json()
    assert len(body_1["items"]) == 2
    assert body_1["items"][0]["incident_key"] == "INC-0005"
    assert body_1["pagination"] == {
        "page": 1,
        "per_page": 2,
        "total": 5,
        "pages": 3,
        "has_next": True,
        "has_prev": False,
    }

    page_3 = auth_client.get("/api/incidents?page=3&per_page=2")
    assert page_3.status_code == 200
    body_3 = page_3.get_json()
    assert len(body_3["items"]) == 1
    assert body_3["items"][0]["incident_key"] == "INC-0001"
    assert body_3["pagination"]["has_next"] is False
    assert body_3["pagination"]["has_prev"] is True


def test_get_incident_detail_and_not_found(auth_client):
    """Verify GET /api/incidents/<id> includes relations and returns 404 when missing."""
    created = auth_client.post("/api/incidents", json=_create_sample_payload()).get_json()
    inc_id = created["id"]

    detail = auth_client.get(f"/api/incidents/{inc_id}")
    assert detail.status_code == 200
    body = detail.get_json()
    assert body["incident_key"] == created["incident_key"]
    assert body["investigations"] == []
    assert body["resolutions"] == []

    missing = auth_client.get("/api/incidents/9999")
    assert missing.status_code == 404
    assert missing.get_json()["error"]["code"] == "not_found"


def test_update_incident_and_status_transitions(auth_client):
    """Verify PATCH /api/incidents/<id> updates fields and manages resolved_at."""
    created = auth_client.post("/api/incidents", json=_create_sample_payload()).get_json()
    inc_id = created["id"]

    to_investigating = auth_client.patch(
        f"/api/incidents/{inc_id}",
        json={"status": "investigating", "severity": "high"},
    )
    assert to_investigating.status_code == 200
    inv_data = to_investigating.get_json()
    assert inv_data["status"] == "investigating"
    assert inv_data["severity"] == "high"
    assert inv_data["resolved_at"] is None

    to_resolved = auth_client.patch(
        f"/api/incidents/{inc_id}",
        json={"status": "resolved"},
    )
    assert to_resolved.status_code == 200
    res_data = to_resolved.get_json()
    assert res_data["status"] == "resolved"
    assert res_data["resolved_at"] is not None

    reopened = auth_client.patch(
        f"/api/incidents/{inc_id}",
        json={"status": "open"},
    )
    assert reopened.status_code == 200
    assert reopened.get_json()["resolved_at"] is None

    missing = auth_client.patch("/api/incidents/9999", json={"status": "open"})
    assert missing.status_code == 404


def test_delete_incident_protects_resolved(auth_client):
    """Verify DELETE deletes open incidents and protects resolved incidents."""
    open_inc = auth_client.post("/api/incidents", json=_create_sample_payload()).get_json()
    del_open = auth_client.delete(f"/api/incidents/{open_inc['id']}")
    assert del_open.status_code == 200
    assert del_open.get_json()["deleted"] is True
    assert auth_client.get(f"/api/incidents/{open_inc['id']}").status_code == 404

    resolved_inc = auth_client.post(
        "/api/incidents",
        json=_create_sample_payload(status="resolved"),
    ).get_json()

    blocked = auth_client.delete(f"/api/incidents/{resolved_inc['id']}")
    assert blocked.status_code == 409
    assert blocked.get_json()["error"]["code"] == "conflict"
    assert auth_client.get(f"/api/incidents/{resolved_inc['id']}").status_code == 200

    forced = auth_client.delete(f"/api/incidents/{resolved_inc['id']}?force=true")
    assert forced.status_code == 200
    assert forced.get_json()["deleted"] is True


def test_invalid_inputs_return_400(auth_client):
    """Verify invalid JSON, missing fields, bad enums, and bad query params return 400."""
    missing_fields = auth_client.post("/api/incidents", json={"title": "Only title"})
    assert missing_fields.status_code == 400
    assert missing_fields.get_json()["error"]["code"] == "validation_error"

    bad_severity = auth_client.post(
        "/api/incidents",
        json=_create_sample_payload(severity="urgent"),
    )
    assert bad_severity.status_code == 400

    bad_env = auth_client.post(
        "/api/incidents",
        json=_create_sample_payload(environment="mars"),
    )
    assert bad_env.status_code == 400

    non_json = auth_client.post("/api/incidents", data="not json", content_type="text/plain")
    assert non_json.status_code == 400

    created = auth_client.post("/api/incidents", json=_create_sample_payload()).get_json()
    empty_patch = auth_client.patch(f"/api/incidents/{created['id']}", json={})
    assert empty_patch.status_code == 400

    bad_page = auth_client.get("/api/incidents?page=abc")
    assert bad_page.status_code == 400

    bad_filter = auth_client.get("/api/incidents?status=unknown")
    assert bad_filter.status_code == 400


def test_filtering_incidents(auth_client):
    """Verify filtering by status, severity, service, and keyword search."""
    auth_client.post(
        "/api/incidents",
        json=_create_sample_payload(
            title="Redis timeout in cache",
            service_name="session-cache",
            severity="high",
            status="open",
            error_logs="Timeout reading from socket 6379",
        ),
    )
    auth_client.post(
        "/api/incidents",
        json=_create_sample_payload(
            title="Nginx 502 Bad Gateway",
            service_name="api-gateway",
            severity="critical",
            status="investigating",
            error_logs="upstream prematurely closed connection",
        ),
    )
    auth_client.post(
        "/api/incidents",
        json=_create_sample_payload(
            title="Canary rollout failed",
            service_name="checkout-service",
            severity="medium",
            status="resolved",
            error_logs="CrashLoopBackOff",
        ),
    )

    by_status = auth_client.get("/api/incidents?status=investigating").get_json()
    assert by_status["pagination"]["total"] == 1
    assert by_status["items"][0]["service_name"] == "api-gateway"

    by_severity = auth_client.get("/api/incidents?severity=high").get_json()
    assert by_severity["pagination"]["total"] == 1
    assert by_severity["items"][0]["service_name"] == "session-cache"

    by_service = auth_client.get("/api/incidents?service=checkout").get_json()
    assert by_service["pagination"]["total"] == 1
    assert by_service["items"][0]["status"] == "resolved"

    by_keyword = auth_client.get("/api/incidents?q=6379").get_json()
    assert by_keyword["pagination"]["total"] == 1
    assert by_keyword["items"][0]["title"] == "Redis timeout in cache"


def test_dashboard_statistics(app, auth_client):
    """Verify GET /api/dashboard/stats computes real DB aggregations dynamically."""
    empty_stats = auth_client.get("/api/dashboard/stats").get_json()
    assert empty_stats["total_incidents"] == 0
    assert empty_stats["average_resolution_time_minutes"] is None
    assert empty_stats["recent_incidents"] == []

    now = datetime.now(timezone.utc)
    org_id = int(auth_client._headers["X-Organization-Id"])
    with app.app_context():
        rows = [
            Incident(
                organization_id=org_id,
                incident_key="INC-0001",
                title="DB Pool Exhaustion",
                service_name="payments-api",
                environment="production",
                severity="critical",
                category="database",
                symptoms="Pool exhausted",
                status="open",
                created_at=now - timedelta(minutes=60),
            ),
            Incident(
                organization_id=org_id,
                incident_key="INC-0002",
                title="CPU Spike",
                service_name="auth-service",
                environment="production",
                severity="high",
                category="compute",
                symptoms="CPU at 99%",
                status="investigating",
                created_at=now - timedelta(minutes=50),
            ),
            Incident(
                organization_id=org_id,
                incident_key="INC-0003",
                title="Redis Timeout",
                service_name="payments-api",
                environment="production",
                severity="critical",
                category="cache",
                symptoms="Socket timeout",
                status="resolved",
                created_at=now - timedelta(minutes=40),
                resolved_at=now - timedelta(minutes=10),  # 30.0 minutes
            ),
            Incident(
                organization_id=org_id,
                incident_key="INC-0004",
                title="Minor UI Glitch",
                service_name="web-portal",
                environment="staging",
                severity="low",
                category="application",
                symptoms="Button misalignment",
                status="resolved",
                created_at=now - timedelta(minutes=20),
                resolved_at=now - timedelta(minutes=10),  # 10.0 minutes
            ),
        ]
        db.session.add_all(rows)
        db.session.commit()

    stats = auth_client.get("/api/dashboard/stats").get_json()
    assert stats["total_incidents"] == 4
    assert stats["open_incidents"] == 1
    assert stats["investigating_incidents"] == 1
    assert stats["resolved_incidents"] == 2
    assert stats["critical_incidents"] == 2
    assert stats["high_severity_incidents"] == 1
    assert stats["severity_distribution"] == {
        "critical": 2,
        "high": 1,
        "medium": 0,
        "low": 1,
    }
    assert stats["incidents_by_service"] == [
        {"service_name": "payments-api", "count": 2},
        {"service_name": "auth-service", "count": 1},
        {"service_name": "web-portal", "count": 1},
    ]
    assert stats["average_resolution_time_minutes"] == 20.0
    assert len(stats["recent_incidents"]) == 4
    assert stats["recent_incidents"][0]["incident_key"] == "INC-0004"


def test_seed_script_inserts_six_once(app):
    """Verify seed_sample_incidents inserts 6 synthetic incidents without duplication."""
    with app.app_context():
        first = seed_sample_incidents()
        assert first == {"inserted": 6, "skipped": 0}
        assert Incident.query.count() == 6

        second = seed_sample_incidents()
        assert second == {"inserted": 0, "skipped": 6}
        assert Incident.query.count() == 6
