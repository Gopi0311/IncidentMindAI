# Human Approval, Collaboration, Notification & Audit Architecture (Phase 6.9)

IncidentMind AI enforces human-in-the-loop governance across incident triage, AI-suggested remediation, team discussion, assignment, notifications, and immutable compliance auditing.

## 1. Human Remediation Approval Workflow

- **Never Auto-Approved or Auto-Executed:** Neither `Investigation` nor `RemediationAgent` can approve or execute production actions. All remediation suggestions remain advisory (`auto_executable=False`) until an authorized engineer submits an explicit approval request (`status="pending"`), which another authorized engineer or admin reviews.
- **Persistent Approval Lifecycle (`RemediationApproval`):**
  - Statuses: `pending`, `approved`, `rejected`, `changes_requested`, `cancelled`.
  - Records `organization_id`, `incident_id`, optional `orchestration_run_id`, `recommendation_ref`, `recommendation_text`, `priority`, `expected_impact`, `potential_risks`, `requested_by_user_id`, `reviewed_by_user_id`, `approval_comments`, `created_at`, and `reviewed_at`.
- **Self-Approval Governance Policy (`Organization.prevent_self_approval`):**
  - Organization Admins can toggle `prevent_self_approval` via **Settings -> Organization Settings** (`PATCH /api/organizations/<org_id>`).
  - When enabled (`true`), `review_remediation_approval()` rejects (`HTTP 403`) `approved`, `rejected`, and `changes_requested` decisions if `requested_by_user_id == actor_user_id`, while still allowing requesters to `cancel` their own pending request.
- **RBAC Enforcement:**
  - `Viewer` accounts have strictly read-only access to the **Approval Center** (`/approvals`) and receive `HTTP 403` on approval creation or review mutations.
  - Cross-organization access attempts fail closed with `HTTP 404`.

## 2. Incident Collaboration & Ownership

- **Comments (`IncidentComment`):**
  - Chronological, organization-scoped discussion threads per incident.
  - All messages pass through `sanitize_user_comment()`, stripping `<script>`, `<style>`, `<iframe>`, and HTML tags while redacting leaked API keys/JWTs/passwords.
  - Edit permissions: restricted to the original comment author (`HTTP 403` otherwise).
  - Delete / Moderation permissions: restricted to the author OR an organization `admin` (`HTTP 403` otherwise), recorded in the audit trail.
- **Incident Assignment (`Incident.assigned_to_user_id` + `IncidentAssignmentHistory`):**
  - Engineers and Admins can assign, reassign, or unassign (`assignee_user_id: null`) incidents.
  - Assignees are strictly verified against `OrganizationMembership(organization_id=org_id, user_id=target, status="active")` — unknown, suspended, or cross-organization users are rejected (`HTTP 400`).

## 3. Organization-Scoped Notifications (`InAppNotification`)

- Notifications are emitted for 7 lifecycle events:
  1. `incident_assigned` (notifies the new active assignee)
  2. `approval_requested` (notifies active `admin` / `engineer` reviewers)
  3. `approval_accepted` (notifies requester and assignee)
  4. `approval_rejected` (notifies requester and assignee)
  5. `approval_changes_requested` (notifies requester and assignee)
  6. `incident_comment` (notifies active org members excluding comment author)
  7. `resolution_submitted` (notifies active org members)
- Every notification row is scoped to `(organization_id, recipient_user_id)` with per-user `is_read` and `read_at` timestamps. Cross-user or cross-org read attempts return `HTTP 404`.

## 4. Append-Only Governance Audit Trail (`AuditLogEntry`)

- `audit_service.record_audit_event()` appends secret-scrubbed immutable records for:
  - `incident_created`
  - `incident_assigned` / `incident_unassigned`
  - `comment_created` / `comment_edited` / `comment_deleted`
  - `approval_requested` / `approval_approved` / `approval_rejected` / `approval_changes_requested` / `approval_cancelled`
  - `resolution_submitted`
  - `verification_evaluated`
  - `membership_added` / `membership_updated` / `membership_removed`
  - `organization_policy_updated`
- Audit history exposes only read-only `GET /api/audit-logs` endpoints (`PATCH`/`DELETE` return `HTTP 405 Method Not Allowed`).
