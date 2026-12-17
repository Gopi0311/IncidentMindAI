"""Phase 6.9 tests for human approvals, self-approval policy, comments, assignment, notifications, audit logs, and RBAC."""

from unittest.mock import patch

from app.agents.verification_agent import VerificationAgent
from app.agents.base_agent import SharedAgentContext


def _auth_headers(token: str, org_id: int | None = None) -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token}"}
    if org_id is not None:
        headers["X-Organization-Id"] = str(org_id)
    return headers


def _setup_org_team(client, make_token):
    tok_admin = make_token(sub="u-admin", email="admin@team.test")
    tok_eng1 = make_token(sub="u-eng1", email="eng1@team.test")
    tok_eng2 = make_token(sub="u-eng2", email="eng2@team.test")
    tok_viewer = make_token(sub="u-viewer", email="viewer@team.test")
    tok_other = make_token(sub="u-other", email="other@outside.test")

    org_a = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_admin),
        json={"name": "Team Alpha"},
    ).get_json()["organization"]
    org_id = org_a["id"]

    org_b = client.post(
        "/api/organizations",
        headers=_auth_headers(tok_other),
        json={"name": "Outside Org"},
    ).get_json()["organization"]

    for uid, email, role in [
        ("u-eng1", "eng1@team.test", "engineer"),
        ("u-eng2", "eng2@team.test", "engineer"),
        ("u-viewer", "viewer@team.test", "viewer"),
    ]:
        r = client.post(
            f"/api/organizations/{org_id}/members",
            headers=_auth_headers(tok_admin, org_id),
            json={"user_id": uid, "user_email": email, "role": role},
        )
        assert r.status_code == 201

    inc_resp = client.post(
        "/api/incidents",
        headers=_auth_headers(tok_eng1, org_id),
        json={
            "title": "Checkout DB pool lock",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "critical",
            "category": "database",
            "symptoms": "Connections timing out under peak burst.",
        },
    )
    assert inc_resp.status_code == 201
    inc = inc_resp.get_json()

    return {
        "org_a": org_a,
        "org_b": org_b,
        "inc": inc,
        "tok_admin": tok_admin,
        "tok_eng1": tok_eng1,
        "tok_eng2": tok_eng2,
        "tok_viewer": tok_viewer,
        "tok_other": tok_other,
    }


def test_approval_workflow_self_approval_policy_and_security(client, make_token):
    """Verify approval creation, decisions, self-approval restriction, viewer block, and cross-org isolation."""
    ctx = _setup_org_team(client, make_token)
    org_id = ctx["org_a"]["id"]
    org_b_id = ctx["org_b"]["id"]
    inc_id = ctx["inc"]["id"]

    # Enable prevent_self_approval policy as Admin
    r_policy = client.patch(
        f"/api/organizations/{org_id}",
        headers=_auth_headers(ctx["tok_admin"], org_id),
        json={"prevent_self_approval": True},
    )
    assert r_policy.status_code == 200
    assert r_policy.get_json()["organization"]["prevent_self_approval"] is True

    # Viewer cannot request or decide approvals
    assert (
        client.post(
            f"/api/incidents/{inc_id}/approvals",
            headers=_auth_headers(ctx["tok_viewer"], org_id),
            json={"recommendation_text": "Viewer should be forbidden from requesting"},
        ).status_code
        == 403
    )

    # Engineer 1 submits pending approval
    r_req = client.post(
        f"/api/incidents/{inc_id}/approvals",
        headers=_auth_headers(ctx["tok_eng1"], org_id),
        json={
            "recommendation_text": "Terminate idle-in-transaction Postgres sessions safely.",
            "recommendation_ref": "rem-1",
            "priority": "P1 - Safe Validation First",
            "expected_impact": "Frees blocked pool slots within 5 seconds.",
            "potential_risks": "Active transaction aborted cleanly with client retry.",
        },
    )
    assert r_req.status_code == 201
    approval = r_req.get_json()["approval"]
    assert approval["status"] == "pending"
    assert approval["auto_executable"] is False
    app_id = approval["id"]

    # Eng 2 received approval_requested notification; Eng 1 cannot self-approve
    r_self = client.post(
        f"/api/approvals/{app_id}/decision",
        headers=_auth_headers(ctx["tok_eng1"], org_id),
        json={"decision": "approved", "approval_comments": "Approving my own action"},
    )
    assert r_self.status_code == 403

    # Viewer cannot approve/reject
    assert (
        client.post(
            f"/api/approvals/{app_id}/decision",
            headers=_auth_headers(ctx["tok_viewer"], org_id),
            json={"decision": "approved"},
        ).status_code
        == 403
    )

    # Cross-org user gets 404 on approval inspection & decision
    assert (
        client.get(
            f"/api/incidents/{inc_id}/approvals",
            headers=_auth_headers(ctx["tok_other"], org_b_id),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/approvals/{app_id}/decision",
            headers=_auth_headers(ctx["tok_other"], org_b_id),
            json={"decision": "approved"},
        ).status_code
        == 404
    )
    assert (
        client.get(
            "/api/approvals",
            headers=_auth_headers(ctx["tok_other"], org_b_id),
        ).get_json()["items"]
        == []
    )

    # Reject/Changes Requested requires approval_comments
    assert (
        client.post(
            f"/api/approvals/{app_id}/decision",
            headers=_auth_headers(ctx["tok_eng2"], org_id),
            json={"decision": "changes_requested"},
        ).status_code
        == 400
    )

    # Engineer 2 requests changes, then approves
    r_chg = client.post(
        f"/api/approvals/{app_id}/decision",
        headers=_auth_headers(ctx["tok_eng2"], org_id),
        json={
            "decision": "changes_requested",
            "approval_comments": "Confirm connection count first via read-only query.",
        },
    )
    assert r_chg.status_code == 200
    assert r_chg.get_json()["approval"]["status"] == "changes_requested"

    r_app = client.post(
        f"/api/approvals/{app_id}/decision",
        headers=_auth_headers(ctx["tok_admin"], org_id),
        json={
            "decision": "approved",
            "approval_comments": "Verified read-only count; approved for manual execution.",
        },
    )
    assert r_app.status_code == 200
    assert r_app.get_json()["approval"]["status"] == "approved"

    # Terminal decision cannot be overridden (409)
    assert (
        client.post(
            f"/api/approvals/{app_id}/decision",
            headers=_auth_headers(ctx["tok_eng2"], org_id),
            json={"decision": "rejected", "approval_comments": "Late reject"},
        ).status_code
        == 409
    )

    # Requester CAN cancel their own pending request even with self-approval blocked
    r_req2 = client.post(
        f"/api/incidents/{inc_id}/approvals",
        headers=_auth_headers(ctx["tok_eng1"], org_id),
        json={"recommendation_text": "Secondary mitigation candidate step."},
    )
    app2_id = r_req2.get_json()["approval"]["id"]
    r_cancel = client.post(
        f"/api/approvals/{app2_id}/decision",
        headers=_auth_headers(ctx["tok_eng1"], org_id),
        json={"decision": "cancelled"},
    )
    assert r_cancel.status_code == 200
    assert r_cancel.get_json()["approval"]["status"] == "cancelled"


def test_comment_crud_sanitization_and_moderation(client, make_token):
    """Verify comment creation, HTML/secret sanitization, own-edit, moderation delete, and tenant isolation."""
    ctx = _setup_org_team(client, make_token)
    org_id = ctx["org_a"]["id"]
    org_b_id = ctx["org_b"]["id"]
    inc_id = ctx["inc"]["id"]

    # Viewer cannot post comment
    assert (
        client.post(
            f"/api/incidents/{inc_id}/comments",
            headers=_auth_headers(ctx["tok_viewer"], org_id),
            json={"message": "Viewer note"},
        ).status_code
        == 403
    )

    # Eng 1 posts comment with unsafe script tag + leaked API key
    r_c1 = client.post(
        f"/api/incidents/{inc_id}/comments",
        headers=_auth_headers(ctx["tok_eng1"], org_id),
        json={
            "message": "Found spike <script>alert(1)</script> after key=gsk_1234567890abcdef12345678 reset"
        },
    )
    assert r_c1.status_code == 201
    c1 = r_c1.get_json()["comment"]
    assert "<script>" not in c1["message"]
    assert "alert(1)" not in c1["message"]
    assert "gsk_1234567890abcdef12345678" not in c1["message"]

    # Pure HTML script input becomes empty -> 400
    assert (
        client.post(
            f"/api/incidents/{inc_id}/comments",
            headers=_auth_headers(ctx["tok_eng1"], org_id),
            json={"message": "<script>evil()</script>"},
        ).status_code
        == 400
    )

    # Eng 2 cannot edit or delete Eng 1's comment
    assert (
        client.patch(
            f"/api/incidents/{inc_id}/comments/{c1['id']}",
            headers=_auth_headers(ctx["tok_eng2"], org_id),
            json={"message": "Hijacked comment"},
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/incidents/{inc_id}/comments/{c1['id']}",
            headers=_auth_headers(ctx["tok_eng2"], org_id),
        ).status_code
        == 403
    )

    # Eng 1 edits own comment
    r_edit = client.patch(
        f"/api/incidents/{inc_id}/comments/{c1['id']}",
        headers=_auth_headers(ctx["tok_eng1"], org_id),
        json={"message": "Updated verified observation on DB pool metrics."},
    )
    assert r_edit.status_code == 200
    assert "Updated verified observation" in r_edit.get_json()["comment"]["message"]

    # Cross-org user cannot read comments
    assert (
        client.get(
            f"/api/incidents/{inc_id}/comments",
            headers=_auth_headers(ctx["tok_other"], org_b_id),
        ).status_code
        == 404
    )

    # Admin can moderate (delete) Eng 1's comment
    r_mod = client.delete(
        f"/api/incidents/{inc_id}/comments/{c1['id']}",
        headers=_auth_headers(ctx["tok_admin"], org_id),
    )
    assert r_mod.status_code == 200
    assert r_mod.get_json()["deleted"] is True


def test_incident_assignment_validation_history_and_notifications(client, make_token):
    """Verify assignment to active members, blocking non/suspended/cross-org members, notifications, and read isolation."""
    ctx = _setup_org_team(client, make_token)
    org_id = ctx["org_a"]["id"]
    org_b_id = ctx["org_b"]["id"]
    inc_id = ctx["inc"]["id"]

    # Assign to active org member eng2
    r_assign = client.patch(
        f"/api/incidents/{inc_id}/assignee",
        headers=_auth_headers(ctx["tok_eng1"], org_id),
        json={"assignee_user_id": "u-eng2", "reason": "Database primary on-call"},
    )
    assert r_assign.status_code == 200
    assert r_assign.get_json()["incident"]["assigned_to_user_id"] == "u-eng2"
    assert r_assign.get_json()["incident"]["assigned_to_email"] == "eng2@team.test"

    # Cross-org / unknown / suspended assignee rejected cleanly (400)
    assert (
        client.patch(
            f"/api/incidents/{inc_id}/assignee",
            headers=_auth_headers(ctx["tok_admin"], org_id),
            json={"assignee_user_id": "u-other"},
        ).status_code
        == 400
    )
    members_list = client.get(
        f"/api/organizations/{org_id}/members",
        headers=_auth_headers(ctx["tok_admin"], org_id),
    ).get_json()["members"]
    eng1_membership_id = next(m["id"] for m in members_list if m["user_id"] == "u-eng1")
    client.patch(
        f"/api/organizations/{org_id}/members/{eng1_membership_id}",
        headers=_auth_headers(ctx["tok_admin"], org_id),
        json={"status": "suspended"},
    )
    assert (
        client.patch(
            f"/api/incidents/{inc_id}/assignee",
            headers=_auth_headers(ctx["tok_admin"], org_id),
            json={"assignee_user_id": "u-eng1"},
        ).status_code
        == 400
    )
    client.patch(
        f"/api/organizations/{org_id}/members/{eng1_membership_id}",
        headers=_auth_headers(ctx["tok_admin"], org_id),
        json={"status": "active"},
    )

    # Viewer cannot assign
    assert (
        client.patch(
            f"/api/incidents/{inc_id}/assignee",
            headers=_auth_headers(ctx["tok_viewer"], org_id),
            json={"assignee_user_id": "u-eng1"},
        ).status_code
        == 403
    )

    # Eng 2 receives notification in Org A; Other user in Org B receives zero
    n_eng2 = client.get(
        "/api/notifications",
        headers=_auth_headers(ctx["tok_eng2"], org_id),
    ).get_json()
    assert n_eng2["unread_count"] >= 1
    assert any(n["notification_type"] == "incident_assigned" for n in n_eng2["items"])

    n_other = client.get(
        "/api/notifications",
        headers=_auth_headers(ctx["tok_other"], org_b_id),
    ).get_json()
    assert n_other["items"] == []
    assert n_other["unread_count"] == 0

    first_notif_id = n_eng2["items"][0]["id"]
    # Eng 1 or Other Org cannot mark Eng 2's notification as read -> 404
    assert (
        client.post(
            f"/api/notifications/{first_notif_id}/read",
            headers=_auth_headers(ctx["tok_eng1"], org_id),
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/notifications/{first_notif_id}/read",
            headers=_auth_headers(ctx["tok_other"], org_b_id),
        ).status_code
        == 404
    )

    # Eng 2 marks single then all read
    r_read1 = client.post(
        f"/api/notifications/{first_notif_id}/read",
        headers=_auth_headers(ctx["tok_eng2"], org_id),
    )
    assert r_read1.status_code == 200
    assert r_read1.get_json()["notification"]["is_read"] is True

    r_read_all = client.post(
        "/api/notifications/read-all",
        headers=_auth_headers(ctx["tok_eng2"], org_id),
    )
    assert r_read_all.status_code == 200
    assert (
        client.get(
            "/api/notifications",
            headers=_auth_headers(ctx["tok_eng2"], org_id),
        ).get_json()["unread_count"]
        == 0
    )

    # Unassign works cleanly and history records both
    r_unassign = client.patch(
        f"/api/incidents/{inc_id}/assignee",
        headers=_auth_headers(ctx["tok_admin"], org_id),
        json={"assignee_user_id": None, "reason": "Shift handoff complete"},
    )
    assert r_unassign.status_code == 200
    assert r_unassign.get_json()["incident"]["assigned_to_user_id"] is None

    hist = client.get(
        f"/api/incidents/{inc_id}/assignee",
        headers=_auth_headers(ctx["tok_viewer"], org_id),
    ).get_json()
    assert len(hist["history"]) == 2


def test_audit_trail_immutability_and_action_coverage(app, client, make_token):
    """Verify all governance actions append immutable audit records scoped per organization."""
    ctx = _setup_org_team(client, make_token)
    org_id = ctx["org_a"]["id"]
    org_b_id = ctx["org_b"]["id"]
    inc_id = ctx["inc"]["id"]

    # Membership change + resolution + verification evaluation
    with patch(
        "app.services.hindsight_service.retain_verified_resolution",
        return_value={"stored": True, "bank_id": ctx["org_a"]["hindsight_bank_id"], "error": None},
    ):
        r_res = client.post(
            f"/api/incidents/{inc_id}/resolve",
            headers=_auth_headers(ctx["tok_eng1"], org_id),
            json={
                "confirmed_root_cause": "Missing session cleanup in worker",
                "fix_applied": "Wrap session in context manager and recycle pool",
                "verified_by": "eng1@team.test",
            },
        )
        assert r_res.status_code == 200

    with app.app_context():
        va_ctx = SharedAgentContext(
            incident_id=inc_id,
            incident_key=ctx["inc"]["incident_key"],
            incident_details={"id": inc_id},
            service_name="checkout-api",
            environment="production",
            severity="critical",
        )
        VerificationAgent().execute({}, va_ctx)

    audit_a = client.get(
        "/api/audit-logs",
        headers=_auth_headers(ctx["tok_viewer"], org_id),
    ).get_json()
    action_types = {item["action_type"] for item in audit_a["items"]}
    assert "membership_added" in action_types
    assert "incident_created" in action_types
    assert "resolution_submitted" in action_types
    assert "verification_evaluated" in action_types

    # Cross-org tenant sees none of Org A's audit entries
    audit_b = client.get(
        "/api/audit-logs",
        headers=_auth_headers(ctx["tok_other"], org_b_id),
    ).get_json()
    assert all(item["organization_id"] == org_b_id for item in audit_b["items"])
    assert not any(item["incident_id"] == inc_id for item in audit_b["items"])

    # Audit log API is strictly append-only (no PATCH or DELETE routes exist -> 405)
    assert (
        client.delete(
            "/api/audit-logs",
            headers=_auth_headers(ctx["tok_admin"], org_id),
        ).status_code
        == 405
    )
    assert (
        client.patch(
            "/api/audit-logs",
            headers=_auth_headers(ctx["tok_admin"], org_id),
        ).status_code
        == 405
    )
