"""Tests for Supabase JWT authentication, unauthorized access, and rate limiting."""

from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
from unittest.mock import MagicMock
from cryptography.hazmat.primitives.asymmetric import ec, rsa
import jwt

from app.extensions import limiter
from app.services import groq_service, hindsight_service


def _create_incident(auth_client) -> dict:
    resp = auth_client.post(
        "/api/incidents",
        json={
            "title": "Auth & rate-limit test incident",
            "service_name": "auth-gateway",
            "environment": "staging",
            "severity": "high",
            "category": "application",
            "symptoms": "Testing authentication and rate limiting safeguards.",
        },
    )
    assert resp.status_code == 201
    return resp.get_json()


def test_protected_endpoints_reject_missing_token_with_401(client):
    """Verify all protected endpoints return 401 when Authorization header is absent."""
    protected_calls = [
        ("GET", "/api/auth/me"),
        ("GET", "/api/dashboard/stats"),
        ("GET", "/api/dashboard/learning-curve"),
        ("GET", "/api/dashboard/observability"),
        ("GET", "/api/incidents"),
        ("POST", "/api/incidents"),
        ("GET", "/api/incidents/1"),
        ("PATCH", "/api/incidents/1"),
        ("DELETE", "/api/incidents/1"),
        ("GET", "/api/incidents/1/activity"),
        ("GET", "/api/incidents/1/investigations/1/activity"),
        ("POST", "/api/incidents/1/investigate"),
        ("POST", "/api/incidents/1/investigations/1/feedback"),
        ("POST", "/api/incidents/1/resolve"),
        ("POST", "/api/memory/recall"),
        ("GET", "/api/memory/search?q=timeout"),
        ("POST", "/api/memory/search"),
        ("GET", "/api/memory/intelligence"),
        ("POST", "/api/monitoring/telemetry"),
        ("GET", "/api/monitoring/overview"),
        ("GET", "/api/monitoring/config"),
        ("PATCH", "/api/monitoring/config"),
        ("PATCH", "/api/monitoring/alerts/1"),
        ("GET", "/api/agents/catalog"),
        ("POST", "/api/incidents/1/orchestrate"),
        ("GET", "/api/incidents/1/orchestrations"),
        ("GET", "/api/incidents/1/orchestrations/1"),
        ("GET", "/api/incidents/1/orchestrations/1/agents/triage"),
        ("POST", "/api/incidents/1/orchestrations/1/agents/memory/retry"),
        ("POST", "/api/incidents/1/orchestrations/1/cancel"),
        ("GET", "/api/approvals"),
        ("GET", "/api/incidents/1/approvals"),
        ("POST", "/api/incidents/1/approvals"),
        ("POST", "/api/approvals/1/decision"),
        ("GET", "/api/incidents/1/comments"),
        ("POST", "/api/incidents/1/comments"),
        ("PATCH", "/api/incidents/1/comments/1"),
        ("DELETE", "/api/incidents/1/comments/1"),
        ("GET", "/api/incidents/1/assignee"),
        ("PATCH", "/api/incidents/1/assignee"),
        ("GET", "/api/notifications"),
        ("POST", "/api/notifications/1/read"),
        ("POST", "/api/notifications/read-all"),
        ("GET", "/api/audit-logs"),
        ("GET", "/api/organizations"),
        ("POST", "/api/organizations"),
        ("GET", "/api/organizations/1"),
        ("PATCH", "/api/organizations/1"),
        ("GET", "/api/organizations/1/members"),
        ("POST", "/api/organizations/1/members"),
        ("PATCH", "/api/organizations/1/members/1"),
        ("DELETE", "/api/organizations/1/members/1"),
        ("GET", "/api/organizations/1/legacy-unassigned"),
        ("POST", "/api/organizations/1/migrate-unassigned"),
        ("POST", "/api/demo/scenario"),
        ("GET", "/api/health?probe=true"),
    ]
    for method, path in protected_calls:
        resp = client.open(path, method=method)
        assert resp.status_code == 401, f"{method} {path} returned {resp.status_code}"
        assert resp.get_json()["error"]["code"] == "unauthorized"


def test_public_health_check_works_without_token(client):
    """Verify basic /api/health remains accessible for platform health checks."""
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.get_json()
    assert body["status"] == "ok"
    assert body["auth"]["provider"] == "supabase"
    assert body["auth"]["configured"] is True


def test_invalid_malformed_and_expired_tokens_return_401(client, make_token):
    """Verify malformed, wrong-secret, wrong-aud/iss, alg=none, and expired tokens return 401."""
    # Malformed header
    r_bad_hdr = client.get("/api/auth/me", headers={"Authorization": "Token abc"})
    assert r_bad_hdr.status_code == 401

    r_garbage = client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r_garbage.status_code == 401

    # Expired token
    expired = make_token(exp_delta_seconds=-60)
    r_exp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r_exp.status_code == 401
    assert "expired" in r_exp.get_json()["error"]["message"].lower()

    # Wrong signing secret
    wrong_sig = make_token(secret="wrong-secret-000000000000000000000000")
    r_sig = client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_sig}"})
    assert r_sig.status_code == 401

    # Wrong audience
    wrong_aud = make_token(aud="anon")
    r_aud = client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_aud}"})
    assert r_aud.status_code == 401

    # Wrong issuer
    wrong_iss = make_token(iss="https://evil.example.com/auth/v1")
    r_iss = client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_iss}"})
    assert r_iss.status_code == 401

    # alg=none token rejected
    none_token = jwt.encode(
        {
            "sub": "attacker",
            "aud": "authenticated",
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp()),
        },
        key=None,
        algorithm="none",
    )
    r_none = client.get("/api/auth/me", headers={"Authorization": f"Bearer {none_token}"})
    assert r_none.status_code == 401


def test_valid_hs256_token_authenticates_user(client, make_token):
    """Verify valid Supabase JWT grants access and exposes verified claims on /api/auth/me."""
    token = make_token(sub="uid-42", email="alice@example.com")
    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.get_json() == {
        "id": "uid-42",
        "email": "alice@example.com",
        "role": "authenticated",
    }


def test_valid_rs256_jwks_token_authenticates_user(app, client, monkeypatch):
    """Verify asymmetric RS256 Supabase tokens are verified via JWKS."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "jwks-user-1",
            "email": "jwks@example.com",
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{app.config['SUPABASE_URL']}/auth/v1",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-kid-1"},
    )

    mock_jwk_client = MagicMock()
    mock_jwk_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=public_key)
    monkeypatch.setattr(
        "app.services.auth_service._get_jwk_client",
        lambda _url: mock_jwk_client,
    )

    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.get_json()["id"] == "jwks-user-1"
    mock_jwk_client.get_signing_key_from_jwt.assert_called_once()


def test_valid_es256_jwks_token_authenticates_user(app, client, monkeypatch):
    """Verify asymmetric ES256 (EC P-256) Supabase tokens are verified via JWKS."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    public_key = private_key.public_key()

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "sub": "es256-user-1",
            "email": "es256@example.com",
            "role": "authenticated",
            "aud": "authenticated",
            "iss": f"{app.config['SUPABASE_URL']}/auth/v1",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
        },
        private_key,
        algorithm="ES256",
        headers={"kid": "test-ec-kid-1"},
    )

    mock_jwk_client = MagicMock()
    mock_jwk_client.get_signing_key_from_jwt.return_value = SimpleNamespace(key=public_key)
    monkeypatch.setattr(
        "app.services.auth_service._get_jwk_client",
        lambda _url: mock_jwk_client,
    )

    resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.get_json() == {
        "id": "es256-user-1",
        "email": "es256@example.com",
        "role": "authenticated",
    }
    mock_jwk_client.get_signing_key_from_jwt.assert_called_once()


def test_unconfigured_auth_still_rejects_requests_with_401(app, client, make_token):
    """Verify missing Supabase server configuration never bypasses authentication."""
    token = make_token()
    app.config["SUPABASE_URL"] = ""
    app.config["SUPABASE_JWKS_URL"] = ""
    app.config["SUPABASE_JWT_SECRET"] = ""

    resp = client.get("/api/incidents", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 401


def test_rate_limiting_enforced_on_investigate_resolve_and_health_probe(
    app, auth_client, client, monkeypatch
):
    """Verify configurable rate limits return HTTP 429 on expensive endpoints."""
    app.config["RATELIMIT_ENABLED"] = True
    app.config["RATELIMIT_INVESTIGATE"] = "2 per minute"
    app.config["RATELIMIT_RESOLVE"] = "2 per minute"
    app.config["RATELIMIT_HEALTH_PROBE"] = "2 per minute"
    app.config["GROQ_API_KEY"] = "gsk_test_fake_key_1234567890"
    app.config["HINDSIGHT_API_KEY"] = "hs_test_fake_key"

    with app.app_context():
        limiter.enabled = True
        limiter.reset()

    monkeypatch.setattr(
        hindsight_service,
        "recall_similar_incidents",
        lambda *_a, **_kw: {
            "status": "unavailable",
            "bank_id": "test",
            "memories": [],
            "error": "Unavailable",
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
                            "summary": "Connection pool exhaustion",
                            "root_causes": [
                                {
                                    "cause": "Session leak",
                                    "confidence": 0.7,
                                    "evidence": ["Timeout log"],
                                }
                            ],
                            "recommended_actions": [
                                {
                                    "action": "Check active connections",
                                    "reason": "Confirm leak",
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

    inc = _create_incident(auth_client)
    inc_id = inc["id"]

    # 1. Investigate rate limit (2 per minute -> 3rd returns 429)
    assert auth_client.post(f"/api/incidents/{inc_id}/investigate").status_code == 200
    assert auth_client.post(f"/api/incidents/{inc_id}/investigate").status_code == 200
    limited_inv = auth_client.post(f"/api/incidents/{inc_id}/investigate")
    assert limited_inv.status_code == 429
    assert limited_inv.get_json()["error"]["code"] == "rate_limit_exceeded"

    # 2. Health probe rate limit (2 per minute -> 3rd probe returns 429, normal /health stays 200)
    monkeypatch.setattr("app.routes.health._probe_groq_connectivity", lambda _k: "reachable")
    monkeypatch.setattr("app.routes.health.probe_hindsight_connectivity", lambda: "reachable")
    assert auth_client.get("/api/health?probe=true").status_code == 200
    assert auth_client.get("/api/health?probe=true").status_code == 200
    limited_probe = auth_client.get("/api/health?probe=true")
    assert limited_probe.status_code == 429
    assert client.get("/api/health").status_code == 200

    # 3. Resolve rate limit (2 per minute -> 3rd returns 429)
    monkeypatch.setattr(
        hindsight_service,
        "retain_verified_resolution",
        lambda **_kw: {"stored": True, "bank_id": "test", "error": None},
    )
    res_payload = {
        "confirmed_root_cause": "Unclosed DB session in handler.",
        "fix_applied": "Wrapped session in context manager.",
        "verified_by": "sre@incidentmind.test",
    }
    assert auth_client.post(f"/api/incidents/{inc_id}/resolve", json=res_payload).status_code == 200
    assert auth_client.post(f"/api/incidents/{inc_id}/resolve", json=res_payload).status_code == 200
    limited_res = auth_client.post(f"/api/incidents/{inc_id}/resolve", json=res_payload)
    assert limited_res.status_code == 429
