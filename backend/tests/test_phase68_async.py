"""Phase 6.8 tests for asynchronous Celery orchestration, status tracking, recovery, cancellation, and isolation."""

from types import SimpleNamespace
from unittest.mock import patch

from celery.exceptions import SoftTimeLimitExceeded

from app.celery_app import celery_app
from app.extensions import db
from app.models import AgentOrchestrationRun, Investigation
from app.services import hindsight_service
from app.tasks.orchestration_tasks import retry_agent_task, run_orchestration_task
from app.utils.errors import ProviderUnavailableError


def _auth_headers(token: str, org_id: int | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id is not None:
        headers["X-Organization-Id"] = str(org_id)
    return headers


def _create_incident(client, token: str, org_id: int, title: str = "Async queue saturation"):
    resp = client.post(
        "/api/incidents",
        headers=_auth_headers(token, org_id),
        json={
            "title": title,
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "high",
            "category": "application",
            "symptoms": "Workers blocked waiting on connection pool checkout.",
            "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached",
        },
    )
    assert resp.status_code == 201
    return resp.get_json()


def _mock_groq_ok(*_args, **_kwargs):
    return (
        {
            "summary": "Database connection pool exhausted due to slow downstream commits.",
            "root_causes": [
                {
                    "cause": "Unclosed SQLAlchemy sessions during checkout burst",
                    "confidence": 0.82,
                    "evidence": ["QueuePool limit of size 20 overflow 10 reached"],
                }
            ],
            "recommended_actions": [
                {
                    "action": "Inspect active database sessions via pg_stat_activity (read-only)",
                    "reason": "Confirms idle-in-transaction session leaks before tuning pool size.",
                    "risk": "low",
                    "requires_approval": True,
                }
            ],
            "warnings": ["Hypotheses require verification against live DB telemetry."],
        },
        "llama-3.3-70b-versatile",
    )


def test_async_orchestrate_returns_202_immediately_and_worker_completes(
    app, client, make_token
):
    """Verify non-eager mode enqueues task, returns immediate 202 queued payload, prevents duplicates, and completes in worker."""
    tok_eng = make_token(sub="async-eng-1", email="eng1@async.test")
    org = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_eng),
        json={"name": "Async Corp"},
    ).get_json()["organization"]
    org_id = org["id"]
    inc = _create_incident(client, tok_eng, org_id)

    app.config["CELERY_TASK_ALWAYS_EAGER"] = False
    celery_app.conf.task_always_eager = False

    enqueued_calls: list[dict] = []

    def _fake_apply_async(*, kwargs=None, **_extra):
        enqueued_calls.append(dict(kwargs or {}))
        return SimpleNamespace(id="celery-task-uuid-001")

    with patch("app.agents.orchestrator.verify_redis_broker_available") as mock_redis, patch(
        "app.tasks.orchestration_tasks.run_orchestration_task.apply_async",
        side_effect=_fake_apply_async,
    ):
        resp = client.post(
            f"/api/incidents/{inc['id']}/orchestrate",
            headers=_auth_headers(tok_eng, org_id),
            json={"use_memory": True},
        )
        assert resp.status_code == 202
        body = resp.get_json()
        assert body["status"] == "queued"
        assert body["orchestration_run_id"] == body["orchestration"]["id"]
        assert body["queued_at"] is not None
        assert body["task_id"] == "celery-task-uuid-001"
        assert body["orchestration"]["current_stage"] == "queued"
        mock_redis.assert_called_once()
        assert len(enqueued_calls) == 1
        assert enqueued_calls[0]["organization_id"] == org_id

        # Duplicate active run (queued/running) must be rejected with 409 even if force=True
        dup_resp = client.post(
            f"/api/incidents/{inc['id']}/orchestrate",
            headers=_auth_headers(tok_eng, org_id),
            json={"use_memory": True, "force": True},
        )
        assert dup_resp.status_code == 409

    # Poll run while queued -> still queued
    run_id = body["orchestration_run_id"]
    poll_queued = client.get(
        f"/api/incidents/{inc['id']}/orchestrations/{run_id}",
        headers=_auth_headers(tok_eng, org_id),
    )
    assert poll_queued.status_code == 200
    assert poll_queued.get_json()["orchestration"]["status"] == "queued"

    # Worker executes task asynchronously with organization-isolated Hindsight bank
    seen_banks: list[str] = []

    class FakeHindsightClient:
        def get_bank_config(self, bank_id):
            return {"bank_id": bank_id}

        def recall(self, *, bank_id, **_kwargs):
            seen_banks.append(bank_id)
            return SimpleNamespace(results=[])

        def close(self):
            return None

    with app.app_context(), patch.object(
        hindsight_service, "create_hindsight_client", return_value=FakeHindsightClient()
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_ok,
    ):
        app.config["HINDSIGHT_API_KEY"] = "hs_test_async"
        result = run_orchestration_task(
            run_id=run_id,
            incident_id=inc["id"],
            organization_id=org_id,
            use_memory=True,
            triggered_by="eng1@async.test",
        )
        assert result["status"] == "completed"
        assert seen_banks == [org["hindsight_bank_id"]]

    # Poll run after worker completes
    poll_done = client.get(
        f"/api/incidents/{inc['id']}/orchestrations/{run_id}",
        headers=_auth_headers(tok_eng, org_id),
    )
    assert poll_done.status_code == 200
    done_run = poll_done.get_json()["orchestration"]
    assert done_run["status"] == "completed"
    assert done_run["started_at"] is not None
    assert done_run["completed_at"] is not None
    assert done_run["total_duration_ms"] is not None
    assert len(done_run["agents"]) == 5


def test_redis_unavailable_returns_503_and_does_not_leave_stuck_queued_run(
    app, client, make_token
):
    """Verify Redis outage raises clear 503 and marks run failed rather than sticking in queued."""
    tok_eng = make_token(sub="redis-down-eng", email="eng@redisdown.test")
    org = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_eng),
        json={"name": "Redis Outage Org"},
    ).get_json()["organization"]
    org_id = org["id"]
    inc = _create_incident(client, tok_eng, org_id)

    app.config["CELERY_TASK_ALWAYS_EAGER"] = False
    celery_app.conf.task_always_eager = False

    with patch(
        "app.agents.orchestrator.verify_redis_broker_available",
        side_effect=ProviderUnavailableError("Background worker queue (Redis) is unavailable."),
    ):
        resp = client.post(
            f"/api/incidents/{inc['id']}/orchestrate",
            headers=_auth_headers(tok_eng, org_id),
            json={},
        )
        assert resp.status_code == 503
        assert "Redis" in resp.get_json()["error"]["message"]

    with app.app_context():
        run = AgentOrchestrationRun.query.filter_by(incident_id=inc["id"]).first()
        assert run is not None
        assert run.status == "failed"
        assert "Redis" in (run.error_summary or "")


def test_partial_complete_failure_retry_and_timeout_handling(app, client, make_token):
    """Verify partial_completed, failed, async retry dispatch, and SoftTimeLimitExceeded timeout."""
    tok_eng = make_token(sub="worker-eng", email="eng@worker.test")
    org = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_eng),
        json={"name": "Worker Resilience Org"},
    ).get_json()["organization"]
    org_id = org["id"]
    inc1 = _create_incident(client, tok_eng, org_id, title="Timeout test incident")
    inc2 = _create_incident(client, tok_eng, org_id, title="Partial & retry incident")

    # 1. SoftTimeLimitExceeded inside worker marks run failed with safe timeout error_summary
    app.config["CELERY_TASK_ALWAYS_EAGER"] = False
    celery_app.conf.task_always_eager = False

    with patch("app.agents.orchestrator.verify_redis_broker_available"), patch(
        "app.tasks.orchestration_tasks.run_orchestration_task.apply_async",
        return_value=SimpleNamespace(id="timeout-task-1"),
    ):
        q1 = client.post(
            f"/api/incidents/{inc1['id']}/orchestrate",
            headers=_auth_headers(tok_eng, org_id),
            json={},
        )
        assert q1.status_code == 202
        run1_id = q1.get_json()["orchestration_run_id"]

    with app.app_context(), patch(
        "app.agents.orchestrator.OrchestratorAgent.execute_queued_run",
        side_effect=SoftTimeLimitExceeded(),
    ):
        res1 = run_orchestration_task(
            run_id=run1_id,
            incident_id=inc1["id"],
            organization_id=org_id,
        )
        assert res1["status"] == "failed"
        assert res1["reason"] == "soft_time_limit_exceeded"
        timed_out_run = db.session.get(AgentOrchestrationRun, run1_id)
        assert timed_out_run is not None
        assert timed_out_run.status == "failed"
        assert "time limit" in (timed_out_run.error_summary or "").lower()

    # 2. Complete failure (Groq down + Memory down) -> Retry Investigation -> partially_completed
    with patch("app.agents.orchestrator.verify_redis_broker_available"), patch(
        "app.tasks.orchestration_tasks.run_orchestration_task.apply_async",
        return_value=SimpleNamespace(id="fail-task-2"),
    ):
        q2 = client.post(
            f"/api/incidents/{inc2['id']}/orchestrate",
            headers=_auth_headers(tok_eng, org_id),
            json={},
        )
        assert q2.status_code == 202
        run2_id = q2.get_json()["orchestration_run_id"]

    with app.app_context(), patch(
        "app.services.hindsight_service.recall_similar_incidents",
        return_value={
            "status": "unavailable",
            "bank_id": org["hindsight_bank_id"],
            "memories": [],
            "error": "Hindsight timeout",
        },
    ), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=ProviderUnavailableError("Groq unavailable"),
    ):
        fail_res = run_orchestration_task(
            run_id=run2_id,
            incident_id=inc2["id"],
            organization_id=org_id,
            use_memory=True,
        )
        assert fail_res["status"] == "failed"

    # Dispatch async retry for investigation
    retry_calls: list[dict] = []
    with patch("app.agents.orchestrator.verify_redis_broker_available"), patch(
        "app.tasks.orchestration_tasks.retry_agent_task.apply_async",
        side_effect=lambda *, kwargs=None, **_kw: (
            retry_calls.append(dict(kwargs or {})),
            SimpleNamespace(id="retry-task-2"),
        )[1],
    ):
        r_retry = client.post(
            f"/api/incidents/{inc2['id']}/orchestrations/{run2_id}/agents/investigation/retry",
            headers=_auth_headers(tok_eng, org_id),
        )
        assert r_retry.status_code == 202
        assert r_retry.get_json()["status"] == "queued"
        assert len(retry_calls) == 1
        assert retry_calls[0]["agent_key"] == "investigation"

    with app.app_context(), patch(
        "app.services.groq_service.analyze_incident",
        side_effect=_mock_groq_ok,
    ):
        retry_res = retry_agent_task(
            run_id=run2_id,
            incident_id=inc2["id"],
            organization_id=org_id,
            agent_key="investigation",
        )
        assert retry_res["status"] == "partially_completed"
        retried_run = db.session.get(AgentOrchestrationRun, run2_id)
        assert retried_run is not None
        assert retried_run.status == "partially_completed"
        assert Investigation.query.filter_by(incident_id=inc2["id"]).count() == 1


def test_crash_recovery_and_idempotent_redelivery(app, client, make_token):
    """Verify worker resumes from already-completed stages on crash recovery and skips completed runs."""
    tok_eng = make_token(sub="recovery-eng", email="eng@recovery.test")
    org = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_eng),
        json={"name": "Crash Recovery Org"},
    ).get_json()["organization"]
    org_id = org["id"]
    inc = _create_incident(client, tok_eng, org_id, title="Crash recovery incident")

    app.config["CELERY_TASK_ALWAYS_EAGER"] = False
    celery_app.conf.task_always_eager = False

    with patch("app.agents.orchestrator.verify_redis_broker_available"), patch(
        "app.tasks.orchestration_tasks.run_orchestration_task.apply_async",
        return_value=SimpleNamespace(id="crash-task-1"),
    ):
        q = client.post(
            f"/api/incidents/{inc['id']}/orchestrate",
            headers=_auth_headers(tok_eng, org_id),
            json={"use_memory": False},
        )
        assert q.status_code == 202
        run_id = q.get_json()["orchestration_run_id"]

    # Simulate pre-crash checkpoint where triage already completed while run stayed running
    with app.app_context():
        run = db.session.get(AgentOrchestrationRun, run_id)
        assert run is not None
        run.status = "running"
        run.current_stage = "memory"
        run.agent_results_json = (
            '[{"agent_key": "triage", "agent_name": "triage-agent", '
            '"role": "Triage Agent", "status": "completed", "duration_ms": 5, '
            '"summary": "Checkpoint triage", "output": {"assigned_severity": "high"}, '
            '"error": null, "retryable": false}]'
        )
        run.context_snapshot_json = '{"triage_output": {"assigned_severity": "high"}}'
        db.session.commit()

        with patch("app.agents.triage_agent.TriageAgent.run") as mock_triage, patch(
            "app.services.groq_service.analyze_incident",
            side_effect=_mock_groq_ok,
        ):
            res = run_orchestration_task(
                run_id=run_id,
                incident_id=inc["id"],
                organization_id=org_id,
                use_memory=False,
            )
            # Triage was already checkpointed as completed, so crash recovery skipped re-running it
            mock_triage.assert_not_called()
            assert res["status"] == "completed"

        # Re-delivering the exact task after completion is idempotent
        again = run_orchestration_task(
            run_id=run_id,
            incident_id=inc["id"],
            organization_id=org_id,
            use_memory=False,
        )
        assert again["idempotent_skip"] is True


def test_cancellation_rbac_and_cross_org_isolation(app, client, make_token):
    """Verify safe cancellation, RBAC enforcement (viewer 403), and cross-org isolation (404)."""
    tok_admin = make_token(sub="cancel-admin", email="admin@cancel.test")
    tok_viewer = make_token(sub="cancel-viewer", email="viewer@cancel.test")
    tok_other = make_token(sub="other-org-admin", email="other@cancel.test")

    org_a = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_admin),
        json={"name": "Org Alpha Async"},
    ).get_json()["organization"]
    org_b = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_other),
        json={"name": "Org Beta Async"},
    ).get_json()["organization"]

    add_v = client.post(
        f"/api/organizations/{org_a['id']}/members",
        headers=_auth_headers(tok_admin, org_a["id"]),
        json={"user_id": "cancel-viewer", "email": "viewer@cancel.test", "role": "viewer"},
    )
    assert add_v.status_code == 201

    inc_a = _create_incident(client, tok_admin, org_a["id"], title="Cancelable async run")

    app.config["CELERY_TASK_ALWAYS_EAGER"] = False
    celery_app.conf.task_always_eager = False

    with patch("app.agents.orchestrator.verify_redis_broker_available"), patch(
        "app.tasks.orchestration_tasks.run_orchestration_task.apply_async",
        return_value=SimpleNamespace(id="cancel-task-1"),
    ):
        # Viewer cannot start orchestration
        v_start = client.post(
            f"/api/incidents/{inc_a['id']}/orchestrate",
            headers=_auth_headers(tok_viewer, org_a["id"]),
            json={},
        )
        assert v_start.status_code == 403

        q = client.post(
            f"/api/incidents/{inc_a['id']}/orchestrate",
            headers=_auth_headers(tok_admin, org_a["id"]),
            json={},
        )
        assert q.status_code == 202
        run_id = q.get_json()["orchestration_run_id"]

    # Viewer cannot cancel orchestration
    v_cancel = client.post(
        f"/api/incidents/{inc_a['id']}/orchestrations/{run_id}/cancel",
        headers=_auth_headers(tok_viewer, org_a["id"]),
    )
    assert v_cancel.status_code == 403

    # Cross-org user cannot view or cancel Org A's run
    assert (
        client.get(
            f"/api/incidents/{inc_a['id']}/orchestrations/{run_id}",
            headers=_auth_headers(tok_other, org_b["id"]),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/incidents/{inc_a['id']}/orchestrations/{run_id}/cancel",
            headers=_auth_headers(tok_other, org_b["id"]),
        ).status_code
        == 404
    )

    # Admin cancels queued run safely
    c_ok = client.post(
        f"/api/incidents/{inc_a['id']}/orchestrations/{run_id}/cancel",
        headers=_auth_headers(tok_admin, org_a["id"]),
    )
    assert c_ok.status_code == 200
    assert c_ok.get_json()["status"] == "cancelled"

    # Cancelling again (terminal state) returns 409 Conflict
    c_again = client.post(
        f"/api/incidents/{inc_a['id']}/orchestrations/{run_id}/cancel",
        headers=_auth_headers(tok_admin, org_a["id"]),
    )
    assert c_again.status_code == 409

    # Worker starting on cancelled run exits cleanly without running Groq
    with app.app_context(), patch("app.services.groq_service.analyze_incident") as mock_groq:
        worker_res = run_orchestration_task(
            run_id=run_id,
            incident_id=inc_a["id"],
            organization_id=org_a["id"],
        )
        assert worker_res["status"] == "cancelled"
        assert worker_res["idempotent_skip"] is True
        mock_groq.assert_not_called()
