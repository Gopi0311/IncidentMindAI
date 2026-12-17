import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  Check,
  Edit3,
  History,
  MessageSquare,
  Send,
  ShieldCheck,
  Trash2,
  UserPlus,
  X,
} from 'lucide-react';
import {
  assignIncident,
  createIncidentComment,
  deleteIncidentComment,
  getAuditLogs,
  getIncidentApprovals,
  getIncidentAssignee,
  getIncidentComments,
  getOrgMembers,
  requestRemediationApproval,
  updateIncidentComment,
} from '../../api/client';
import { useAuth } from '../../hooks/useAuth';
import { useOrg } from '../../hooks/useOrg';
import type {
  AuditLogEntry,
  IncidentAssignmentHistoryEntry,
  IncidentComment,
  OrganizationMembership,
  RemediationApproval,
} from '../../types/incident';
import { extractErrorMessage, formatDateTime } from '../../utils/format';

export function IncidentCollaborationPanel({
  incidentId,
  refreshTick,
  onAssigned,
}: {
  incidentId: number;
  refreshTick: number;
  onAssigned?: () => void;
}) {
  const { user } = useAuth();
  const { activeOrgId, canWrite, isAdmin } = useOrg();

  const [members, setMembers] = useState<OrganizationMembership[]>([]);
  const [assigneeId, setAssigneeId] = useState<string>('');
  const [currentAssigneeLabel, setCurrentAssigneeLabel] = useState<string>('Unassigned');
  const [assignReason, setAssignReason] = useState('');
  const [assignmentHistory, setAssignmentHistory] = useState<IncidentAssignmentHistoryEntry[]>([]);
  const [assignBusy, setAssignBusy] = useState(false);

  const [comments, setComments] = useState<IncidentComment[]>([]);
  const [commentInput, setCommentInput] = useState('');
  const [commentBusy, setCommentBusy] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editingText, setEditingText] = useState('');

  const [approvals, setApprovals] = useState<RemediationApproval[]>([]);
  const [customRec, setCustomRec] = useState('');
  const [approvalBusy, setApprovalBusy] = useState(false);

  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [collabError, setCollabError] = useState<string | null>(null);
  const [collabSuccess, setCollabSuccess] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  useEffect(() => {
    if (!activeOrgId) return undefined;
    const controller = new AbortController();

    async function loadAll() {
      try {
        const [memRes, assRes, comRes, appRes, audRes] = await Promise.all([
          getOrgMembers(activeOrgId as number, controller.signal),
          getIncidentAssignee(incidentId, controller.signal),
          getIncidentComments(incidentId, controller.signal),
          getIncidentApprovals(incidentId, controller.signal),
          getAuditLogs({ incident_id: incidentId, per_page: 25 }, controller.signal),
        ]);
        if (controller.signal.aborted) return;
        setMembers(memRes.members.filter((m) => m.status === 'active'));
        setAssigneeId(assRes.assigned_to_user_id ?? '');
        setCurrentAssigneeLabel(
          assRes.assigned_to_email || assRes.assigned_to_user_id || 'Unassigned'
        );
        setAssignmentHistory(assRes.history);
        setComments(comRes.items);
        setApprovals(appRes.items);
        setAuditLogs(audRes.items);
        setCollabError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setCollabError(extractErrorMessage(err, 'Failed to load collaboration details.'));
      }
    }

    void loadAll();
    return () => controller.abort();
  }, [activeOrgId, incidentId, refreshTick, reloadNonce]);

  const handleAssignSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setAssignBusy(true);
    setCollabError(null);
    setCollabSuccess(null);
    try {
      await assignIncident(incidentId, {
        assignee_user_id: assigneeId || null,
        reason: assignReason.trim() || undefined,
      });
      setAssignReason('');
      setCollabSuccess(assigneeId ? 'Incident assignee updated.' : 'Assignee cleared.');
      setReloadNonce((n) => n + 1);
      onAssigned?.();
    } catch (err) {
      setCollabError(extractErrorMessage(err, 'Failed to update assignee.'));
    } finally {
      setAssignBusy(false);
    }
  };

  const handleAddComment = async (e: FormEvent) => {
    e.preventDefault();
    if (!commentInput.trim()) return;
    setCommentBusy(true);
    setCollabError(null);
    try {
      await createIncidentComment(incidentId, commentInput.trim());
      setCommentInput('');
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setCollabError(extractErrorMessage(err, 'Failed to post comment.'));
    } finally {
      setCommentBusy(false);
    }
  };

  const handleSaveEdit = async (commentId: number) => {
    if (!editingText.trim()) return;
    setCollabError(null);
    try {
      await updateIncidentComment(incidentId, commentId, editingText.trim());
      setEditingId(null);
      setEditingText('');
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setCollabError(extractErrorMessage(err, 'Failed to update comment.'));
    }
  };

  const handleDeleteComment = async (commentId: number) => {
    setCollabError(null);
    try {
      await deleteIncidentComment(incidentId, commentId);
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setCollabError(extractErrorMessage(err, 'Failed to delete comment.'));
    }
  };

  const handleRequestCustomApproval = async (e: FormEvent) => {
    e.preventDefault();
    if (!customRec.trim()) return;
    setApprovalBusy(true);
    setCollabError(null);
    setCollabSuccess(null);
    try {
      const res = await requestRemediationApproval(incidentId, {
        recommendation_text: customRec.trim(),
        recommendation_ref: 'incident-discussion',
        priority: 'P2 - Controlled Mitigation',
      });
      setCustomRec('');
      setCollabSuccess(
        `Approval request #${res.approval.id} queued in Approval Center.`
      );
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setCollabError(extractErrorMessage(err, 'Failed to submit approval request.'));
    } finally {
      setApprovalBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      {collabError && (
        <div className="rounded-xl border border-red-500/35 bg-red-500/10 px-4 py-2.5 text-xs text-red-200">
          {collabError}
        </div>
      )}
      {collabSuccess && (
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200">
          {collabSuccess}
        </div>
      )}

      {/* Incident Assignment & Approvals Summary */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Assignment Card */}
        <section className="agent-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <UserPlus className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-white">Incident Ownership &amp; Assignee</h3>
            </div>
            <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 text-[11px] font-medium text-cyan-200">
              {currentAssigneeLabel}
            </span>
          </div>

          {canWrite && (
            <form onSubmit={handleAssignSubmit} className="space-y-2.5 text-xs">
              <div className="flex flex-col sm:flex-row gap-2">
                <select
                  aria-label="Incident Assignee"
                  value={assigneeId}
                  onChange={(e) => setAssigneeId(e.target.value)}
                  className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                >
                  <option value="">Unassigned</option>
                  {members.map((m) => (
                    <option key={m.id} value={m.user_id}>
                      {m.user_email || m.user_id} ({m.role})
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  disabled={assignBusy}
                  className="rounded-xl bg-cyan-600 hover:bg-cyan-500 px-3.5 py-2 font-semibold text-white disabled:opacity-50 cursor-pointer"
                >
                  {assignBusy ? 'Saving...' : 'Update Assignee'}
                </button>
              </div>
              <input
                type="text"
                value={assignReason}
                onChange={(e) => setAssignReason(e.target.value)}
                placeholder="Optional handoff note (e.g., Database on-call escalation)..."
                className="w-full rounded-xl border border-slate-800 bg-slate-950/70 px-3 py-1.5 text-slate-200 placeholder:text-slate-500"
              />
            </form>
          )}

          {assignmentHistory.length > 0 && (
            <div className="space-y-1.5 pt-2 border-t border-slate-800/80 text-[11px]">
              <span className="font-semibold uppercase tracking-wider text-slate-500">
                Assignment History
              </span>
              <div className="space-y-1 max-h-32 overflow-y-auto">
                {assignmentHistory.slice(0, 6).map((h) => (
                  <div
                    key={h.id}
                    className="flex items-center justify-between gap-2 text-slate-400"
                  >
                    <span>
                      {h.new_assignee_email || h.new_assignee_user_id || 'Unassigned'} (by{' '}
                      {h.assigned_by_email || h.assigned_by_user_id})
                    </span>
                    <span className="text-slate-500 shrink-0">
                      {formatDateTime(h.created_at)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Remediation Approval Status Card */}
        <section className="agent-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-white">
                Remediation Approvals ({approvals.length})
              </h3>
            </div>
            <Link
              to="/approvals"
              className="text-xs font-medium text-cyan-300 hover:text-cyan-200"
            >
              Open Approval Center →
            </Link>
          </div>

          {canWrite && (
            <form onSubmit={handleRequestCustomApproval} className="flex gap-2 text-xs">
              <input
                type="text"
                value={customRec}
                onChange={(e) => setCustomRec(e.target.value)}
                minLength={5}
                placeholder="Request approval for a mitigation step..."
                className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 placeholder:text-slate-500"
              />
              <button
                type="submit"
                disabled={approvalBusy || customRec.trim().length < 5}
                className="rounded-xl border border-emerald-500/40 bg-emerald-500/15 hover:bg-emerald-500/25 px-3 py-2 font-semibold text-emerald-200 disabled:opacity-50 cursor-pointer"
              >
                {approvalBusy ? 'Sending...' : 'Request Approval'}
              </button>
            </form>
          )}

          {approvals.length === 0 ? (
            <p className="text-xs text-slate-400">
              No remediation approval requests recorded for this incident yet.
            </p>
          ) : (
            <div className="space-y-2 max-h-40 overflow-y-auto text-xs">
              {approvals.map((ap) => (
                <div
                  key={ap.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-2.5 space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-200 truncate">
                      #{ap.id} · {ap.recommendation_text}
                    </span>
                    <span className="rounded-full border border-slate-700 px-2 py-0.5 text-[10px] font-semibold uppercase text-cyan-200 shrink-0">
                      {ap.status.replace('_', ' ')}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-500">
                    Requested by {ap.requested_by_email || ap.requested_by_user_id}
                    {ap.reviewed_by_email ? ` · Reviewed by ${ap.reviewed_by_email}` : ''}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Incident Discussion Comments */}
      <section className="agent-card p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <MessageSquare className="h-4 w-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-white">
              Incident Discussion ({comments.length})
            </h3>
          </div>
          <span className="text-[11px] text-slate-500">
            Organization-scoped · HTML &amp; secrets automatically sanitized
          </span>
        </div>

        <div className="space-y-2.5 max-h-80 overflow-y-auto">
          {comments.length === 0 ? (
            <p className="text-xs text-slate-400 py-2">
              No discussion notes yet. Engineers and admins can collaborate here.
            </p>
          ) : (
            comments.map((c) => {
              const isOwn = Boolean(user?.id) && c.user_id === user?.id;
              const canDelete = canWrite && (isOwn || isAdmin);
              const isEditing = editingId === c.id;

              return (
                <div
                  key={c.id}
                  className="rounded-xl border border-slate-800/90 bg-slate-950/75 p-3.5 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-cyan-200">
                        {c.user_email || c.user_id}
                      </span>
                      <span className="text-[11px] text-slate-500">
                        {formatDateTime(c.created_at)}
                        {c.updated_at !== c.created_at ? ' (edited)' : ''}
                      </span>
                    </div>
                    <div className="flex items-center gap-1.5">
                      {canWrite && isOwn && !isEditing && (
                        <button
                          type="button"
                          onClick={() => {
                            setEditingId(c.id);
                            setEditingText(c.message);
                          }}
                          className="rounded p-1 text-slate-400 hover:text-cyan-300 cursor-pointer"
                          title="Edit comment"
                        >
                          <Edit3 className="h-3.5 w-3.5" />
                        </button>
                      )}
                      {canDelete && !isEditing && (
                        <button
                          type="button"
                          onClick={() => void handleDeleteComment(c.id)}
                          className="rounded p-1 text-slate-400 hover:text-red-300 cursor-pointer"
                          title={isOwn ? 'Delete comment' : 'Admin delete (moderation)'}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {isEditing ? (
                    <div className="flex items-center gap-2 pt-1">
                      <input
                        type="text"
                        value={editingText}
                        onChange={(e) => setEditingText(e.target.value)}
                        className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-slate-100"
                      />
                      <button
                        type="button"
                        onClick={() => void handleSaveEdit(c.id)}
                        className="rounded-lg bg-cyan-600 p-1.5 text-white cursor-pointer"
                        title="Save"
                      >
                        <Check className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-lg bg-slate-800 p-1.5 text-slate-300 cursor-pointer"
                        title="Cancel"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <p className="text-slate-200 whitespace-pre-wrap leading-relaxed">
                      {c.message}
                    </p>
                  )}
                </div>
              );
            })
          )}
        </div>

        {canWrite && (
          <form onSubmit={handleAddComment} className="flex gap-2 text-xs pt-2 border-t border-slate-800/80">
            <input
              type="text"
              value={commentInput}
              onChange={(e) => setCommentInput(e.target.value)}
              maxLength={2000}
              placeholder="Add investigation notes, observations, or handoff updates..."
              className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100 placeholder:text-slate-500"
            />
            <button
              type="submit"
              disabled={commentBusy || !commentInput.trim()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-cyan-600 hover:bg-cyan-500 px-4 py-2 font-semibold text-white disabled:opacity-50 cursor-pointer"
            >
              <Send className="h-3.5 w-3.5" />
              Post
            </button>
          </form>
        )}
      </section>

      {/* Append-Only Audit History */}
      <section className="agent-card p-5 space-y-3">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-slate-400" />
            <h3 className="text-sm font-semibold text-white">
              Governance Audit History ({auditLogs.length})
            </h3>
          </div>
          <span className="text-[11px] text-slate-500">Append-only immutable trail</span>
        </div>

        {auditLogs.length === 0 ? (
          <p className="text-xs text-slate-400">No audit entries recorded yet.</p>
        ) : (
          <div className="space-y-1.5 max-h-60 overflow-y-auto text-xs">
            {auditLogs.map((entry) => (
              <div
                key={entry.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800/70 bg-slate-950/60 px-3 py-2"
              >
                <div className="flex items-center gap-2 min-w-0">
                  <span className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300 shrink-0">
                    {entry.action_type}
                  </span>
                  <span className="text-slate-200 truncate">{entry.summary}</span>
                </div>
                <span className="text-[11px] text-slate-500 shrink-0">
                  {formatDateTime(entry.created_at)}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
