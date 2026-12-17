"""Verification Agent: assesses engineer resolution readiness without ever auto-verifying."""

from __future__ import annotations

from typing import Any

from flask import g, has_request_context

from app.agents.base_agent import BaseAgent, SharedAgentContext
from app.models import Incident, Investigation, Resolution
from app.services import audit_service


class VerificationAgent(BaseAgent):
    """Evaluates engineer-provided verification evidence and readiness for human approval."""

    agent_key = "verification"
    agent_name = "verification-agent"
    role = "Verification Agent"
    description = (
        "Checks engineer-submitted resolution evidence, highlights missing validation items, "
        "and assesses human approval readiness; never marks incidents verified automatically."
    )

    def execute(
        self, scoped_input: dict[str, Any], context: SharedAgentContext
    ) -> tuple[dict[str, Any], str]:
        resolutions = (
            Resolution.query.filter_by(incident_id=context.incident_id)
            .order_by(Resolution.created_at.desc())
            .all()
        )
        latest_res = resolutions[0] if resolutions else None

        investigation = (
            Investigation.query.filter_by(id=context.investigation_id).first()
            if context.investigation_id
            else None
        )
        inv_feedback = (investigation.to_dict().get("feedback") or {}) if investigation else {}
        inv_hyps = scoped_input.get("investigation_hypotheses") or {}

        missing_items: list[str] = []
        checklist: list[dict[str, Any]] = []

        has_confirmed_rc = bool(latest_res and latest_res.confirmed_root_cause) or bool(
            inv_feedback.get("actual_root_cause")
        )
        checklist.append(
            {
                "item": "Engineer-confirmed root cause documented",
                "satisfied": has_confirmed_rc,
            }
        )
        if not has_confirmed_rc:
            missing_items.append("Engineer has not yet submitted a confirmed root cause.")

        has_fix = bool(latest_res and latest_res.fix_applied)
        checklist.append(
            {"item": "Verified fix applied documented", "satisfied": has_fix}
        )
        if not has_fix:
            missing_items.append("Engineer-verified fix_applied is not recorded yet.")

        has_prevention = bool(latest_res and latest_res.prevention_notes)
        checklist.append(
            {"item": "Prevention notes recorded", "satisfied": has_prevention}
        )
        if not has_prevention:
            missing_items.append("Prevention notes recommended to prevent recurrence.")

        has_hypothesis_feedback = bool(inv_feedback.get("hypothesis_feedback"))
        checklist.append(
            {
                "item": "AI hypothesis accuracy feedback recorded",
                "satisfied": has_hypothesis_feedback,
            }
        )

        validation_steps: list[str] = []
        for rc in inv_hyps.get("root_causes") or []:
            validation_steps.extend(rc.get("validation_steps") or [])

        # Verification Agent can recommend readiness ONLY; human engineer remains mandatory signer
        ready_for_human_approval = bool(has_confirmed_rc and has_fix)
        approval_recommendation = (
            "Engineer resolution evidence is complete and verified; ready for final sign-off / retention."
            if ready_for_human_approval
            else "Awaiting engineer verification evidence before human sign-off and Hindsight retention."
        )

        output = {
            "ready_for_human_approval": ready_for_human_approval,
            "human_verification_required": True,
            "auto_verified": False,
            "approval_recommendation": approval_recommendation,
            "has_engineer_resolution": latest_res is not None,
            "stored_in_hindsight": bool(latest_res and latest_res.stored_in_hindsight),
            "verification_checklist": checklist,
            "missing_verification_information": missing_items,
            "recommended_validation_steps": validation_steps[:5],
        }
        context.verification_information = output
        incident_row = Incident.query.filter_by(id=context.incident_id).first()
        actor_uid = (
            str(getattr(g, "current_user_id", None) or "verification-agent")
            if has_request_context()
            else "verification-agent"
        )
        actor_email = (
            getattr(g, "current_user_email", None)
            if has_request_context()
            else None
        )
        if incident_row is not None and incident_row.organization_id is not None:
            audit_service.record_audit_event(
                organization_id=incident_row.organization_id,
                incident_id=incident_row.id,
                actor_user_id=actor_uid,
                actor_email=actor_email,
                action_type="verification_evaluated",
                resource_type="incident",
                resource_id=incident_row.id,
                summary=(
                    f"Verification Agent evaluated {incident_row.incident_key}: "
                    f"ready_for_human_approval={ready_for_human_approval}."
                ),
                metadata={
                    "ready_for_human_approval": ready_for_human_approval,
                    "missing_count": len(missing_items),
                },
            )
        summary = (
            "Engineer-verified resolution evidence present; ready for human approval."
            if ready_for_human_approval
            else f"Pending human verification ({len(missing_items)} required item(s) missing)."
        )
        return output, summary
