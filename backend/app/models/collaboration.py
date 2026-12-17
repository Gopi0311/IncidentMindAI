"""Database models for remediation approvals, incident collaboration, assignments, notifications, and audit logs."""

import json
from sqlalchemy import CheckConstraint, Index

from app.extensions import db
from app.models.incident import _format_dt, utc_now

ALLOWED_APPROVAL_STATUSES = (
    "pending",
    "approved",
    "rejected",
    "changes_requested",
    "cancelled",
)

ALLOWED_NOTIFICATION_TYPES = (
    "incident_assigned",
    "approval_requested",
    "approval_accepted",
    "approval_rejected",
    "approval_changes_requested",
    "incident_comment",
    "resolution_submitted",
)


class RemediationApproval(db.Model):
    """Human-in-the-loop approval record for an AI-recommended remediation action."""

    __tablename__ = "remediation_approvals"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    orchestration_run_id = db.Column(
        db.Integer,
        db.ForeignKey("agent_orchestration_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    recommendation_ref = db.Column(db.String(160), nullable=False)
    recommendation_text = db.Column(db.Text, nullable=False)
    priority = db.Column(db.String(60), nullable=False, default="P2 - Controlled Mitigation")
    expected_impact = db.Column(db.Text, nullable=True)
    potential_risks = db.Column(db.Text, nullable=True)
    requested_by_user_id = db.Column(db.String(128), nullable=False, index=True)
    requested_by_email = db.Column(db.String(200), nullable=True)
    reviewed_by_user_id = db.Column(db.String(128), nullable=True, index=True)
    reviewed_by_email = db.Column(db.String(200), nullable=True)
    status = db.Column(
        db.String(30), nullable=False, default="pending", index=True
    )
    approval_comments = db.Column(db.Text, nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    reviewed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    incident = db.relationship("Incident", backref=db.backref("approvals", lazy=True))

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'changes_requested', 'cancelled')",
            name="ck_remediation_approvals_status",
        ),
        Index(
            "ix_approvals_org_status_created",
            "organization_id",
            "status",
            "created_at",
        ),
    )

    def to_dict(self) -> dict:
        inc = self.incident
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "incident_key": inc.incident_key if inc else None,
            "incident_title": inc.title if inc else None,
            "incident_service": inc.service_name if inc else None,
            "incident_severity": inc.severity if inc else None,
            "incident_environment": inc.environment if inc else None,
            "orchestration_run_id": self.orchestration_run_id,
            "recommendation_ref": self.recommendation_ref,
            "recommendation_text": self.recommendation_text,
            "priority": self.priority,
            "expected_impact": self.expected_impact,
            "potential_risks": self.potential_risks,
            "requested_by_user_id": self.requested_by_user_id,
            "requested_by_email": self.requested_by_email,
            "reviewed_by_user_id": self.reviewed_by_user_id,
            "reviewed_by_email": self.reviewed_by_email,
            "status": self.status,
            "approval_comments": self.approval_comments,
            "created_at": _format_dt(self.created_at),
            "reviewed_at": _format_dt(self.reviewed_at),
            "auto_executable": False,
        }


class IncidentComment(db.Model):
    """Organization-scoped engineer discussion comment on an incident."""

    __tablename__ = "incident_comments"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id = db.Column(db.String(128), nullable=False, index=True)
    user_email = db.Column(db.String(200), nullable=True)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )
    updated_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now
    )

    __table_args__ = (
        Index(
            "ix_incident_comments_org_inc_created",
            "organization_id",
            "incident_id",
            "created_at",
        ),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "user_id": self.user_id,
            "user_email": self.user_email,
            "message": self.message,
            "created_at": _format_dt(self.created_at),
            "updated_at": _format_dt(self.updated_at),
        }


class IncidentAssignmentHistory(db.Model):
    """Append-only assignment audit trail for incident ownership changes."""

    __tablename__ = "incident_assignment_history"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    previous_assignee_user_id = db.Column(db.String(128), nullable=True)
    previous_assignee_email = db.Column(db.String(200), nullable=True)
    new_assignee_user_id = db.Column(db.String(128), nullable=True, index=True)
    new_assignee_email = db.Column(db.String(200), nullable=True)
    assigned_by_user_id = db.Column(db.String(128), nullable=False)
    assigned_by_email = db.Column(db.String(200), nullable=True)
    reason = db.Column(db.String(240), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "previous_assignee_user_id": self.previous_assignee_user_id,
            "previous_assignee_email": self.previous_assignee_email,
            "new_assignee_user_id": self.new_assignee_user_id,
            "new_assignee_email": self.new_assignee_email,
            "assigned_by_user_id": self.assigned_by_user_id,
            "assigned_by_email": self.assigned_by_email,
            "reason": self.reason,
            "created_at": _format_dt(self.created_at),
        }


class InAppNotification(db.Model):
    """Organization- and recipient-scoped operational workflow notification."""

    __tablename__ = "in_app_notifications"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recipient_user_id = db.Column(db.String(128), nullable=False, index=True)
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    approval_id = db.Column(
        db.Integer,
        db.ForeignKey("remediation_approvals.id", ondelete="SET NULL"),
        nullable=True,
    )
    notification_type = db.Column(db.String(50), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    __table_args__ = (
        CheckConstraint(
            "notification_type IN ('incident_assigned', 'approval_requested', "
            "'approval_accepted', 'approval_rejected', 'approval_changes_requested', "
            "'incident_comment', 'resolution_submitted')",
            name="ck_in_app_notifications_type",
        ),
        Index(
            "ix_notifications_org_recipient_read",
            "organization_id",
            "recipient_user_id",
            "is_read",
        ),
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "recipient_user_id": self.recipient_user_id,
            "incident_id": self.incident_id,
            "approval_id": self.approval_id,
            "notification_type": self.notification_type,
            "title": self.title,
            "message": self.message,
            "is_read": bool(self.is_read),
            "read_at": _format_dt(self.read_at),
            "created_at": _format_dt(self.created_at),
        }


class AuditLogEntry(db.Model):
    """Append-only governance and compliance audit trail scoped per organization."""

    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    organization_id = db.Column(
        db.Integer,
        db.ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    incident_id = db.Column(
        db.Integer,
        db.ForeignKey("incidents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_user_id = db.Column(db.String(128), nullable=False, index=True)
    actor_email = db.Column(db.String(200), nullable=True)
    action_type = db.Column(db.String(80), nullable=False, index=True)
    resource_type = db.Column(db.String(60), nullable=False)
    resource_id = db.Column(db.String(60), nullable=True)
    summary = db.Column(db.String(300), nullable=False)
    metadata_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(
        db.DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    __table_args__ = (
        Index(
            "ix_audit_logs_org_created",
            "organization_id",
            "created_at",
        ),
    )

    def to_dict(self) -> dict:
        try:
            metadata = json.loads(self.metadata_json) if self.metadata_json else {}
        except json.JSONDecodeError:
            metadata = {}
        return {
            "id": self.id,
            "organization_id": self.organization_id,
            "incident_id": self.incident_id,
            "actor_user_id": self.actor_user_id,
            "actor_email": self.actor_email,
            "action_type": self.action_type,
            "resource_type": self.resource_type,
            "resource_id": self.resource_id,
            "summary": self.summary,
            "metadata": metadata,
            "created_at": _format_dt(self.created_at),
        }
