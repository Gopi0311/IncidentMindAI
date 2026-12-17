"""Phase 6.6 tests for specialized agents, scoped context handoffs, orchestration, recovery, and safety."""

from unittest.mock import patch

from app.agents.base_agent import SharedAgentContext, build_sanitized_incident_payload
from app.agents.investigation_agent import InvestigationAgent
from app.agents.memory_agent import MemoryAgent
from app.agents.remediation_agent import RemediationAgent
from app.agents.triage_agent import TriageAgent
from app.agents.verification_agent import VerificationAgent
from app.extensions import db, limiter
from app.models import AgentActivityEvent, AgentOrchestrationRun, Incident, Investigation, Resolution
from app.utils.errors import ProviderUnavailableError


def _create_incident(auth_client, *, title: str = "Checkout DB pool exhaustion") -> dict:
    resp = auth_client.post(
        "/api/incidents",
        json={
            "title": title,
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "medium",
            "category": "application",
            "symptoms": "HTTP 502 Bad Gateway and Postgres QueuePool timeout after 30s.",
            "error_logs": (
                "ERROR QueuePool limit reached\n"
                "Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig\n"
                "api_key=gsk_super_secret_leaked_key"
            ),
        },
    )
    assert resp.status_code == 201
    return resp.get_json()


def _mock_groq_ok(*args, **kwargs):
    return (
        {
            "summary": "Database connection pool saturation in checkout-api.",
            "root_causes": [
                {
                    "cause": "Unclosed DB transactions exhausting QueuePool slots",
                    "confidence": 0.85,
                    "confidence_reasoning": "Supported by current pool timeout logs and precedent.",
                    "evidence": ["QueuePool limit reached in checkout-api"],
                    "validation_steps": ["Query pg_stat_activity for idle-in-transaction sessions"],
                }
            ],
            "recommended_actions": [
                {
                    "action": "Inspect idle database connections in pg_stat_activity",
                    "reason": "Safe read-only diagnostic step",
                    "risk": "low",
                    "requires_approval": True,
                },
                {
                    "action": "Rolling restart of checkout-api workers",
                    "reason": "Release stale worker connections after draining traffic",
                    "risk": "high",
                    "requires_approval": True,
                },
            ],
            "warnings": ["Hypotheses require human SRE verification."],
        },
        "llama-3.3-70b-versatile",
    )


def test_individual_agents_and_scoped_context_passing(auth_client, app):
    """Test each of the 5 specialized agents independently and verify scoped context filtering."""
    inc_dict = _create_incident(auth_client, title="Independent agent unit check")

    with app.app_context():
        incident = db.session.get(Incident, inc_dict["id"])
        ctx = SharedAgentContext(
            incident_id=incident.id,
            incident_key=incident.incident_key,
            incident_details=build_sanitized_incident_payload(incident),
            service_name=incident.service_name,
            environment=incident.environment,
            severity=incident.severity,
            use_memory=True,
        )

        # Verify scoped_for omits unrelated fields
        triage_scope = ctx.scoped_for("triage")
        assert "incident_details" in triage_scope
        assert "historical_memory" not in triage_scope
        assert "remediation_recommendations" not in triage_scope

        # 1. Triage Agent (detects DB keyword + 502 availability impact in prod -> escalates medium->high)
        triage_res = TriageAgent().run(ctx)
        assert triage_res.status == "completed"
        assert triage_res.output["recommended_category"] == "database"
        assert triage_res.output["assessed_severity"] == "high"
        assert ctx.triage_output["assessed_severity"] == "high"

        # 2. Memory Agent (separates verified vs unverified)
        with patch(
            "app.services.hindsight_service.recall_similar_incidents",
            return_value={
                "status": "used",
                "bank_id": "incidentmind-incidents",
                "memories": [
                    {
                        "text": "INC-0001 verified QueuePool fix",
                        "context": "engineer_verified_incident_resolution",
                        "tags": ["verified-resolution"],
                        "score": 0.92,
                        "metadata": {
                            "incident_key": "INC-0001",
                            "service_name": "checkout-api",
                            "verified_by": "sre@incidentmind.test",
                        },
                    },
                    {
                        "text": "Unverified scratch note on memory tuning",
                        "score": 0.65,
                        "metadata": {"service_name": "checkout-api", "verified": "false"},
                    },
                ],
                "error": None,
            },
        ):
            mem_res = MemoryAgent().run(ctx)
            assert mem_res.status == "completed"
            assert mem_res.output["verified_fixes_count"] == 1
            assert mem_res.output["unverified_suggestions_count"] == 1

        # 3. Investigation Agent
        with patch(
            "app.services.groq_service.analyze_incident",
            side_effect=_mock_groq_ok,
        ):
            inv_res = InvestigationAgent().run(ctx)
            assert inv_res.status == "completed"
            assert inv_res.output["investigation_id"] is not None

        # 4. Remediation Agent (prioritizes low risk before high risk; never auto-executable)
        rem_res = RemediationAgent().run(ctx)
        assert rem_res.status == "completed"
        actions = rem_res.output["prioritized_actions"]
        assert len(actions) == 2
        assert actions[0]["risk"] == "low"
        assert actions[0]["auto_executable"] is False
        assert actions[0]["requires_approval"] is True

        # 5. Verification Agent (never auto-verifies when human resolution is absent)
        ver_res = VerificationAgent().run(ctx)
        assert ver_res.status == "completed"
        assert ver_res.output["auto_verified"] is False
        assert ver_res.output["human_verification_required"] is True
        assert ver_res.output["ready_for_human_approval"] is False
        assert incident.status != "resolved"
        assert Resolution.query.filter_by(incident_id=incident.id).count() == 0


def test_orchestration_sequence_handoffs_sanitization_and_duplicate_prevention(
    auth_client, app
):
    """Verify full sequence, handoff tracking, secret stripping, catalog, ownership, and dedup."""
    r_cat = auth_client.get("/api/agents/catalog")
    assert r_cat.status_code == 200
    keys = [a["agent_key"] for a in r_cat.get_json()["agents"]]
    assert keys == ["orchestrator", "triage", "memory", "investigation", "remediation", "verification"]

    inc1 = _create_incident(auth_client, title="Orchestration sequence test")
    inc2 = _create_incident(auth_client, title="Other incident for ownership check")

    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={"status": "used", "bank_id": "b", "memories": [], "error": None},
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_ok,
    ):
        r_orch = auth_client.post(
            f"/api/incidents/{inc1['id']}/orchestrate",
            json={"use_memory": True},
        )
        assert r_orch.status_code == 202
        body = r_orch.get_json()
        run = body["orchestration"]
        assert body["orchestration_run_id"] == run["id"]
        assert run["status"] == "completed"
        assert [a["agent_key"] for a in run["agents"]] == [
            "triage",
            "memory",
            "investigation",
            "remediation",
            "verification",
        ]
        assert all(a["status"] == "completed" for a in run["agents"])
        assert [
            (h["from_agent"], h["to_agent"]) for h in run["handoffs"]
        ] == [
            ("incident", "triage"),
            ("triage", "memory"),
            ("memory", "investigation"),
            ("investigation", "remediation"),
            ("remediation", "verification"),
        ]

        # Secret redaction check across serialized orchestration + activity logs
        orch_text = str(run)
        assert "gsk_super_secret_leaked_key" not in orch_text
        assert "eyJhbGciOiJIUzI1NiJ9.secret.sig" not in orch_text

        # Duplicate execution blocked with 409 unless force=True
        r_dup = auth_client.post(
            f"/api/incidents/{inc1['id']}/orchestrate",
            json={"use_memory": True},
        )
        assert r_dup.status_code == 409

        # Force re-run works
        r_force = auth_client.post(
            f"/api/incidents/{inc1['id']}/orchestrate",
            json={"use_memory": False, "force": True},
        )
        assert r_force.status_code == 202
        forced_agents = {a["agent_key"]: a for a in r_force.get_json()["orchestration"]["agents"]}
        assert forced_agents["memory"]["status"] == "skipped"

    run_id = run["id"]
    # Ownership validation: wrong incident ID returns 404
    assert (
        auth_client.get(f"/api/incidents/{inc2['id']}/orchestrations/{run_id}").status_code
        == 404
    )
    assert (
        auth_client.get(
            f"/api/incidents/{inc1['id']}/orchestrations/{run_id}/agents/remediation"
        ).status_code
        == 200
    )

    with app.app_context():
        ev_types = {
            e.event_type
            for e in AgentActivityEvent.query.filter_by(incident_id=inc1["id"]).all()
        }
        assert {
            "agent_started",
            "agent_completed",
            "agent_skipped",
            "agent_handoff",
        }.issubset(ev_types)


def test_agent_failures_nonblocking_memory_and_retry_recovery(auth_client, app):
    """Memory failure degrades run without stopping Investigation; failed Investigation is safely retried."""
    inc = _create_incident(auth_client, title="Failure and recovery test")
    inc_id = inc["id"]

    # Case A: Memory unavailable + Groq fails -> Memory & Investigation fail, Remediation skipped cleanly
    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={
            "status": "unavailable",
            "bank_id": "incidentmind-incidents",
            "memories": [],
            "error": "Hindsight timeout",
        },
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=ProviderUnavailableError("Groq temporary outage"),
    ):
        r_fail = auth_client.post(f"/api/incidents/{inc_id}/orchestrate", json={})
        assert r_fail.status_code == 202
        run = r_fail.get_json()["orchestration"]
        assert run["status"] == "failed"
        by_key = {a["agent_key"]: a for a in run["agents"]}
        assert by_key["triage"]["status"] == "completed"
        assert by_key["memory"]["status"] == "failed"
        assert by_key["investigation"]["status"] == "failed"
        assert by_key["remediation"]["status"] == "skipped"
        assert by_key["verification"]["status"] == "completed"

    run_id = run["id"]

    # Retrying a non-failed agent (triage) must be rejected (409 Conflict)
    r_bad_retry = auth_client.post(
        f"/api/incidents/{inc_id}/orchestrations/{run_id}/agents/triage/retry"
    )
    assert r_bad_retry.status_code == 409

    # Case B: Retry failed Investigation Agent when Groq recovers -> cascades cleanly to Remediation + Verification
    with patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_ok,
    ):
        r_retry_inv = auth_client.post(
            f"/api/incidents/{inc_id}/orchestrations/{run_id}/agents/investigation/retry"
        )
        assert r_retry_inv.status_code == 202
        retried_run = r_retry_inv.get_json()["orchestration"]
        # Still partially_completed because memory agent remains failed
        assert retried_run["status"] == "partially_completed"
        by_key_after = {a["agent_key"]: a for a in retried_run["agents"]}
        assert by_key_after["investigation"]["status"] == "completed"
        assert by_key_after["remediation"]["status"] == "completed"

    # Case C: Retry failed Memory Agent when Hindsight recovers -> whole run transitions to completed
    with patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={"status": "used", "bank_id": "incidentmind-incidents", "memories": [], "error": None},
    ):
        r_retry_mem = auth_client.post(
            f"/api/incidents/{inc_id}/orchestrations/{run_id}/agents/memory/retry"
        )
        assert r_retry_mem.status_code == 202
        assert r_retry_mem.get_json()["orchestration"]["status"] == "completed"

    with app.app_context():
        assert Investigation.query.filter_by(incident_id=inc_id).count() == 1
        assert AgentOrchestrationRun.query.filter_by(incident_id=inc_id).count() == 1


def test_orchestrate_endpoint_rate_limiting(app, auth_client, make_token):
    """Verify Flask-Limiter enforces RATELIMIT_INVESTIGATE on POST /api/incidents/<id>/orchestrate."""
    inc = _create_incident(auth_client, title="Orchestrate rate limit incident")

    app.config["RATELIMIT_ENABLED"] = True
    app.config["RATELIMIT_INVESTIGATE"] = "1 per minute"
    limiter.enabled = True
    limiter.reset()

    token = make_token()
    headers = {"Authorization": f"Bearer {token}"}
    with app.test_client() as c, patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={"status": "used", "bank_id": "b", "memories": [], "error": None},
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_ok,
    ):
        r1 = c.post(
            f"/api/incidents/{inc['id']}/orchestrate",
            headers=headers,
            json={"force": True},
        )
        assert r1.status_code == 202
        r2 = c.post(
            f"/api/incidents/{inc['id']}/orchestrate",
            headers=headers,
            json={"force": True},
        )
        assert r2.status_code == 429
        assert r2.get_json()["error"]["code"] == "rate_limit_exceeded"
