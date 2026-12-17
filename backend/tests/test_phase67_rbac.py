"""Phase 6.7 security tests for multi-tenant isolation, RBAC enforcement, Hindsight bank isolation, and legacy migration."""

from unittest.mock import patch

from app.extensions import db
from app.models import Incident, Resolution
from app.services import hindsight_service


def _auth_headers(token: str, org_id: int | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id is not None:
        headers["X-Organization-Id"] = str(org_id)
    return headers


def test_organization_membership_required_and_suspended_blocked(client, make_token):
    """Users with 0 orgs, invalid X-Organization-Id, or suspended status receive 403 Forbidden."""
    tok_new = make_token(sub="fresh-user-0", email="fresh@example.com")
    # /api/organizations is reachable with @require_auth -> []
    r_list = client.get("/api/organizations", headers=_auth_headers(tok_new))
    assert r_list.status_code == 200
    assert r_list.get_json()["organizations"] == []

    # Org-scoped routes reject 0-membership caller with 403
    for method, path in [
        ("GET", "/api/incidents"),
        ("POST", "/api/incidents"),
        ("GET", "/api/dashboard/stats"),
        ("GET", "/api/monitoring/overview"),
        ("GET", "/api/memory/intelligence"),
        ("GET", "/api/agents/catalog"),
    ]:
        r = client.open(path, method=method, headers=_auth_headers(tok_new))
        assert r.status_code == 403, f"{method} {path} returned {r.status_code}"

    # Create Org A as admin-a
    tok_admin = make_token(sub="admin-a", email="admin-a@org-a.test")
    r_org = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_admin),
        json={"name": "Org Alpha"},
    )
    assert r_org.status_code == 201
    org_id = r_org.get_json()["organization"]["id"]

    # Fresh user passing Org Alpha ID header must be rejected (403)
    r_intruder = client.get("/api/incidents", headers=_auth_headers(tok_new, org_id))
    assert r_intruder.status_code == 403

    # Add member then suspend -> 403
    r_add = client.post(
        f"/api/organizations/{org_id}/members",
        headers=_auth_headers(tok_admin, org_id),
        json={"user_id": "fresh-user-0", "user_email": "fresh@example.com", "role": "engineer"},
    )
    assert r_add.status_code == 201
    mem_id = r_add.get_json()["membership"]["id"]
    assert client.get("/api/incidents", headers=_auth_headers(tok_new, org_id)).status_code == 200

    assert (
        client.patch(
            f"/api/organizations/{org_id}/members/{mem_id}",
            headers=_auth_headers(tok_admin, org_id),
            json={"status": "suspended"},
        ).status_code
        == 200
    )
    assert client.get("/api/incidents", headers=_auth_headers(tok_new, org_id)).status_code == 403


def test_rbac_viewer_engineer_admin_permission_boundaries(client, make_token):
    """Enforce Viewer=read-only, Engineer=incident workflows only, Admin=full permissions."""
    tok_admin = make_token(sub="rbac-admin", email="admin@rbac.test")
    tok_eng = make_token(sub="rbac-eng", email="eng@rbac.test")
    tok_view = make_token(sub="rbac-view", email="view@rbac.test")

    org_id = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_admin),
        json={"name": "RBAC Org"},
    ).get_json()["organization"]["id"]

    assert (
        client.post(
            f"/api/organizations/{org_id}/members",
            headers=_auth_headers(tok_admin, org_id),
            json={"user_id": "rbac-eng", "role": "engineer"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/organizations/{org_id}/members",
            headers=_auth_headers(tok_admin, org_id),
            json={"user_id": "rbac-view", "role": "viewer"},
        ).status_code
        == 201
    )

    # Engineer creates incident and runs mocked investigation + orchestration
    inc_resp = client.post(
        "/api/incidents",
        headers=_auth_headers(tok_eng, org_id),
        json={
            "title": "Engineer incident DB spike",
            "service_name": "billing-api",
            "environment": "production",
            "severity": "high",
            "category": "database",
            "symptoms": "Database pool exhausted under high checkout concurrency.",
        },
    )
    assert inc_resp.status_code == 201
    inc_id = inc_resp.get_json()["id"]

    mock_groq = (
        {
            "summary": "DB pool exhaustion.",
            "root_causes": [
                {"cause": "Unclosed DB sessions", "confidence": 0.8, "evidence": ["Timeout"]}
            ],
            "recommended_actions": [
                {"action": "Inspect pool stats", "reason": "Verify usage", "risk": "low", "requires_approval": True}
            ],
            "warnings": [],
        },
        "llama-3.3-70b-versatile",
    )
    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={"status": "used", "bank_id": "isolated", "memories": [], "error": None},
    ), patch(
        "app.services.groq_service.analyze_incident",
        return_value=mock_groq,
    ), patch(
        "app.services.hindsight_service.retain_verified_resolution",
        return_value={"stored": True, "bank_id": "isolated", "error": None},
    ):
        inv_resp = client.post(
            f"/api/incidents/{inc_id}/investigate",
            headers=_auth_headers(tok_eng, org_id),
        )
        assert inv_resp.status_code == 200
        inv_id = inv_resp.get_json()["investigation"]["id"]

        assert (
            client.post(
                f"/api/incidents/{inc_id}/orchestrate",
                headers=_auth_headers(tok_eng, org_id),
                json={},
            ).status_code
            == 202
        )
        assert (
            client.post(
                f"/api/incidents/{inc_id}/investigations/{inv_id}/feedback",
                headers=_auth_headers(tok_eng, org_id),
                json={"hypothesis_feedback": {"0": "useful"}},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/incidents/{inc_id}/resolve",
                headers=_auth_headers(tok_eng, org_id),
                json={
                    "confirmed_root_cause": "Leaked read sessions in handler",
                    "fix_applied": "Close sessions cleanly in context manager",
                    "verified_by": "eng@rbac.test",
                },
            ).status_code
            == 200
        )

    # Engineer is BLOCKED from Admin-only endpoints (403)
    for method, path, body in [
        ("DELETE", f"/api/incidents/{inc_id}?force=true", None),
        ("PATCH", "/api/monitoring/config", {"error_spike_threshold": 9}),
        ("PATCH", f"/api/organizations/{org_id}", {"name": "Renamed"}),
        ("POST", f"/api/organizations/{org_id}/members", {"user_id": "x", "role": "viewer"}),
        ("GET", f"/api/organizations/{org_id}/legacy-unassigned", None),
        ("POST", f"/api/organizations/{org_id}/migrate-unassigned", None),
    ]:
        r = client.open(path, method=method, headers=_auth_headers(tok_eng, org_id), json=body)
        assert r.status_code == 403, f"Engineer allowed {method} {path}: {r.status_code}"

    # Viewer CAN read
    for path in [
        "/api/incidents",
        f"/api/incidents/{inc_id}",
        f"/api/incidents/{inc_id}/activity",
        f"/api/incidents/{inc_id}/orchestrations",
        "/api/dashboard/stats",
        "/api/monitoring/overview",
        "/api/memory/intelligence",
        f"/api/organizations/{org_id}/members",
    ]:
        assert client.get(path, headers=_auth_headers(tok_view, org_id)).status_code == 200

    # Viewer is BLOCKED from ALL write endpoints (403)
    for method, path, body in [
        ("POST", "/api/incidents", {"title": "x", "service_name": "s", "severity": "low", "symptoms": "broken"}),
        ("PATCH", f"/api/incidents/{inc_id}", {"status": "open"}),
        ("DELETE", f"/api/incidents/{inc_id}?force=true", None),
        ("POST", f"/api/incidents/{inc_id}/investigate", {}),
        ("POST", f"/api/incidents/{inc_id}/resolve", {"confirmed_root_cause": "abcdef", "fix_applied": "abcdef", "verified_by": "viewer"}),
        ("POST", f"/api/incidents/{inc_id}/investigations/{inv_id}/feedback", {"hypothesis_feedback": {"0": "useful"}}),
        ("POST", f"/api/incidents/{inc_id}/orchestrate", {}),
        ("POST", "/api/monitoring/telemetry", {"service_name": "s", "environment": "production", "log_level": "error", "source": "x", "error_message": "err"}),
        ("PATCH", "/api/monitoring/config", {"error_spike_threshold": 2}),
        ("POST", "/api/demo/scenario", None),
    ]:
        r = client.open(path, method=method, headers=_auth_headers(tok_view, org_id), json=body)
        assert r.status_code == 403, f"Viewer allowed {method} {path}: {r.status_code}"

    # Admin succeeds on DELETE and Admin config/org updates
    assert (
        client.patch(
            "/api/monitoring/config",
            headers=_auth_headers(tok_admin, org_id),
            json={"error_spike_threshold": 4},
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/incidents/{inc_id}?force=true",
            headers=_auth_headers(tok_admin, org_id),
        ).status_code
        == 200
    )


def test_cross_organization_resource_and_hindsight_isolation(client, make_token):
    """Org B cannot view or mutate Org A's incidents, investigations, orchestrations, monitoring, or Hindsight bank."""
    tok_a = make_token(sub="admin-org-a", email="a@alpha.test")
    tok_b = make_token(sub="admin-org-b", email="b@beta.test")

    org_a = client.post(
        "/api/organizations", headers=_auth_headers(tok_a), json={"name": "Alpha Corp"}
    ).get_json()["organization"]
    org_b = client.post(
        "/api/organizations", headers=_auth_headers(tok_b), json={"name": "Beta Corp"}
    ).get_json()["organization"]

    assert org_a["hindsight_bank_id"] != org_b["hindsight_bank_id"]

    # Org A ingests critical telemetry -> auto-creates anomaly + incident, runs orchestration
    tel_a = client.post(
        "/api/monitoring/telemetry",
        headers=_auth_headers(tok_a, org_a["id"]),
        json={
            "service_name": "alpha-core",
            "environment": "production",
            "log_level": "critical",
            "source": "alpha-ingress",
            "error_message": "HTTP 502 Bad Gateway in Alpha secret service",
        },
    )
    assert tel_a.status_code == 201
    tel_body = tel_a.get_json()
    inc_a_id = tel_body["incident"]["id"]
    anom_a_id = tel_body["anomalies_detected"][0]["id"]

    called_banks: list[str] = []

    class RecordingClient:
        def get_bank_config(self, bank_id):
            return {"bank_id": bank_id}

        def recall(self, *, bank_id, **kwargs):
            called_banks.append(bank_id)
            return type("Resp", (), {"results": []})()

        def close(self):
            return None

    with patch.object(
        hindsight_service, "create_hindsight_client", return_value=RecordingClient()
    ), patch(
        "app.services.groq_service.analyze_incident",
        return_value=(
            {
                "summary": "Alpha isolated check.",
                "root_causes": [
                    {"cause": "Alpha issue", "confidence": 0.8, "evidence": ["502 log"]}
                ],
                "recommended_actions": [
                    {"action": "Check alpha upstream", "reason": "Verify", "risk": "low", "requires_approval": True}
                ],
                "warnings": [],
            },
            "llama-3.3-70b-versatile",
        ),
    ):
        orch_a = client.post(
            f"/api/incidents/{inc_a_id}/orchestrate",
            headers=_auth_headers(tok_a, org_a["id"]),
            json={},
        )
        assert orch_a.status_code == 202
        run_a_id = orch_a.get_json()["orchestration"]["id"]
        inv_a_id = orch_a.get_json()["investigation"]["id"]

        # Org B searches memory -> MUST hit Org B's bank ID, NEVER Org A's
        r_mem_b = client.post(
            "/api/memory/recall",
            headers=_auth_headers(tok_b, org_b["id"]),
            json={"query": "HTTP 502 Bad Gateway"},
        )
        assert r_mem_b.status_code == 200
        assert r_mem_b.get_json()["bank_id"] == org_b["hindsight_bank_id"]

    assert called_banks[0] == org_a["hindsight_bank_id"]
    assert called_banks[-1] == org_b["hindsight_bank_id"]

    # Org B receives ZERO of Org A's records in list/overview/analytics
    assert client.get("/api/incidents", headers=_auth_headers(tok_b, org_b["id"])).get_json()["items"] == []
    assert client.get("/api/dashboard/stats", headers=_auth_headers(tok_b, org_b["id"])).get_json()["total_incidents"] == 0
    ov_b = client.get("/api/monitoring/overview", headers=_auth_headers(tok_b, org_b["id"])).get_json()
    assert ov_b["recent_telemetry"] == []
    assert ov_b["active_alerts"] == []

    # Org B receives 404/403 on every direct or nested cross-tenant ID probe
    cross_probes = [
        ("GET", f"/api/incidents/{inc_a_id}", None),
        ("PATCH", f"/api/incidents/{inc_a_id}", {"status": "open"}),
        ("DELETE", f"/api/incidents/{inc_a_id}?force=true", None),
        ("POST", f"/api/incidents/{inc_a_id}/investigate", {}),
        ("POST", f"/api/incidents/{inc_a_id}/resolve", {"confirmed_root_cause": "x" * 10, "fix_applied": "y" * 10, "verified_by": "b"}),
        ("POST", f"/api/incidents/{inc_a_id}/investigations/{inv_a_id}/feedback", {"hypothesis_feedback": {"0": "useful"}}),
        ("GET", f"/api/incidents/{inc_a_id}/activity", None),
        ("GET", f"/api/incidents/{inc_a_id}/investigations/{inv_a_id}/activity", None),
        ("GET", f"/api/incidents/{inc_a_id}/orchestrations", None),
        ("GET", f"/api/incidents/{inc_a_id}/orchestrations/{run_a_id}", None),
        ("GET", f"/api/incidents/{inc_a_id}/orchestrations/{run_a_id}/agents/triage", None),
        ("POST", f"/api/incidents/{inc_a_id}/orchestrations/{run_a_id}/agents/memory/retry", None),
        ("PATCH", f"/api/monitoring/alerts/{anom_a_id}", {"status": "resolved"}),
    ]
    for method, path, payload in cross_probes:
        r_cross = client.open(
            path, method=method, headers=_auth_headers(tok_b, org_b["id"]), json=payload
        )
        assert r_cross.status_code in (403, 404), f"Cross-org leak on {method} {path}: {r_cross.status_code}"


def test_legacy_unassigned_records_isolated_until_explicit_admin_migration(
    app, client, make_token
):
    """Pre-RBAC records (organization_id=NULL) are never silently exposed and must be explicitly assigned by an admin."""
    with app.app_context():
        legacy_inc = Incident(
            organization_id=None,
            incident_key="INC-9001",
            title="Legacy pre-tenancy outage",
            service_name="legacy-svc",
            environment="production",
            severity="high",
            category="database",
            symptoms="Legacy incident recorded before RBAC migration.",
            status="resolved",
        )
        db.session.add(legacy_inc)
        db.session.flush()
        db.session.add(
            Resolution(
                organization_id=None,
                incident_id=legacy_inc.id,
                confirmed_root_cause="Legacy root cause",
                fix_applied="Legacy fix",
                verified_by="legacy-sre",
            )
        )
        db.session.commit()
        legacy_id = legacy_inc.id

    tok_admin = make_token(sub="legacy-admin", email="admin@migrate.test")
    org_id = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_admin),
        json={"name": "Migration Target Org"},
    ).get_json()["organization"]["id"]

    # Legacy record MUST NOT be accessible or listed automatically
    assert client.get("/api/incidents", headers=_auth_headers(tok_admin, org_id)).get_json()["items"] == []
    assert client.get(f"/api/incidents/{legacy_id}", headers=_auth_headers(tok_admin, org_id)).status_code == 404

    # Admin inspects unassigned count and triggers explicit migration
    r_count = client.get(
        f"/api/organizations/{org_id}/legacy-unassigned",
        headers=_auth_headers(tok_admin, org_id),
    )
    assert r_count.status_code == 200
    assert r_count.get_json()["unassigned_counts"]["incidents"] == 1
    assert r_count.get_json()["unassigned_counts"]["resolutions"] == 1

    r_mig = client.post(
        f"/api/organizations/{org_id}/migrate-unassigned",
        headers=_auth_headers(tok_admin, org_id),
    )
    assert r_mig.status_code == 200
    assert r_mig.get_json()["total_migrated"] == 2

    # Now accessible strictly inside target org
    assert client.get(f"/api/incidents/{legacy_id}", headers=_auth_headers(tok_admin, org_id)).status_code == 200
