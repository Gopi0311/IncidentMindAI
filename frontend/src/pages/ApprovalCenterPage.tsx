import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  Clock,
  Lock,
  MessageSquareWarning,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { getApprovals, reviewRemediationApproval } from '../api/client';
import { ErrorBanner, LoadingState, SeverityBadge } from '../components/ui/Badges';
import { useAuth } from '../hooks/useAuth';
import { useOrg } from '../hooks/useOrg';
import type { ApprovalStatus, RemediationApproval } from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

const STATUS_TABS: Array<{ key: string; label: string }> = [
  { key: 'pending', label: 'Pending' },
  { key: 'approved', label: 'Approved' },
  { key: 'changes_requested', label: 'Changes Requested' },
  { key: 'rejected', label: 'Rejected' },
  { key: 'cancelled', label: 'Cancelled' },
  { key: 'all', label: 'All History' },
];

function ApprovalStatusBadge({ status }: { status: ApprovalStatus }) {
  switch (status) {
    case 'approved':
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-300">
          <CheckCircle2 className="h-3 w-3" />
          Approved
        </span>
      );
    case 'rejected':
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-red-500/40 bg-red-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-red-300">
          <XCircle className="h-3 w-3" />
          Rejected
        </span>
      );
    case 'changes_requested':
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-300">
          <MessageSquareWarning className="h-3 w-3" />
          Changes Requested
        </span>
      );
    case 'cancelled':
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-slate-600 bg-slate-800 px-2.5 py-0.5 text-[11px] font-semibold text-slate-300">
          <Ban className="h-3 w-3" />
          Cancelled
        </span>
      );
    default:
      return (
        <span className="inline-flex items-center gap-1 rounded-full border border-cyan-500/40 bg-cyan-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-cyan-200">
          <Clock className="h-3 w-3" />
          Pending Review
        </span>
      );
  }
}

export function ApprovalCenterPage({ refreshTick }: { refreshTick: number }) {
  const { user } = useAuth();
  const { activeOrg, canWrite, isViewer } = useOrg();

  const [statusFilter, setStatusFilter] = useState<string>('pending');
  const [approvals, setApprovals] = useState<RemediationApproval[]>([]);
  const [pendingCount, setPendingCount] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [commentById, setCommentById] = useState<Record<number, string>>({});
  const [submittingId, setSubmittingId] = useState<number | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadApprovals() {
      try {
        const res = await getApprovals(
          { status: statusFilter, per_page: 50 },
          controller.signal
        );
        if (controller.signal.aborted) return;
        setApprovals(res.items);
        setPendingCount(res.pending_count);
        setError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(extractErrorMessage(err, 'Failed to load remediation approvals.'));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void loadApprovals();
    return () => controller.abort();
  }, [statusFilter, refreshTick, reloadNonce]);

  const handleDecision = async (
    approvalId: number,
    decision: 'approved' | 'rejected' | 'changes_requested' | 'cancelled'
  ) => {
    setSubmittingId(approvalId);
    setError(null);
    setActionMsg(null);
    try {
      const comment = (commentById[approvalId] || '').trim();
      const res = await reviewRemediationApproval(approvalId, {
        decision,
        approval_comments: comment || undefined,
      });
      setActionMsg(
        `Approval #${res.approval.id} updated to '${res.approval.status.replace('_', ' ')}'. Advisory only — manual execution remains required.`
      );
      setCommentById((prev) => ({ ...prev, [approvalId]: '' }));
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to submit approval decision.'));
    } finally {
      setSubmittingId(null);
    }
  };

  if (loading && approvals.length === 0) {
    return <LoadingState message="Loading Approval Center..." />;
  }

  const preventSelfApproval = Boolean(activeOrg?.prevent_self_approval);

  return (
    <div className="space-y-6">
      {/* Header / Governance Guardrail Banner */}
      <section className="agent-card p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex items-start gap-3">
            <div className="h-11 w-11 rounded-2xl bg-gradient-to-br from-cyan-500/20 to-emerald-500/15 border border-cyan-500/35 flex items-center justify-center text-cyan-300 shrink-0">
              <ShieldCheck className="h-6 w-6" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-bold text-white">
                  Human Remediation Approval Center
                </h2>
                <span className="rounded-full border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-cyan-200">
                  {pendingCount} Pending
                </span>
                {preventSelfApproval && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-amber-200">
                    <Lock className="h-3 w-3" />
                    Self-Approval Blocked
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-400 mt-1 max-w-3xl">
                Review AI-recommended remediations before engineers act. Approving records human sign-off in the immutable audit log and never executes production commands automatically.
              </p>
            </div>
          </div>

          {isViewer && (
            <span className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-300">
              Viewer Role: Read-Only Access
            </span>
          )}
        </div>

        {/* Status Tabs */}
        <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-800/80">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => {
                setLoading(true);
                setStatusFilter(tab.key);
              }}
              className={`rounded-xl border px-3 py-1.5 text-xs font-semibold transition-colors cursor-pointer ${
                statusFilter === tab.key
                  ? 'border-cyan-500/50 bg-cyan-500/15 text-cyan-200'
                  : 'border-slate-800 bg-slate-950/70 text-slate-400 hover:text-white'
              }`}
            >
              {tab.label}
              {tab.key === 'pending' ? ` (${pendingCount})` : ''}
            </button>
          ))}
        </div>
      </section>

      {error && <ErrorBanner message={error} />}
      {actionMsg && (
        <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-200">
          {actionMsg}
        </div>
      )}

      {/* Approval Cards */}
      {approvals.length === 0 ? (
        <div className="agent-card p-10 text-center space-y-2 text-xs text-slate-400">
          <ShieldAlert className="h-7 w-7 text-slate-600 mx-auto" />
          <p className="text-sm font-semibold text-slate-200">
            No {statusFilter === 'all' ? '' : statusFilter.replace('_', ' ')} approvals found
          </p>
          <p>
            Submit remediation actions for human review from an incident detail page or the Multi-Agent Control Center.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {approvals.map((item) => {
            const isSelfRequest =
              Boolean(user?.id) && item.requested_by_user_id === user?.id;
            const selfBlocked = preventSelfApproval && isSelfRequest;
            const canDecide =
              canWrite &&
              (item.status === 'pending' || item.status === 'changes_requested');

            return (
              <article
                key={item.id}
                className="agent-card p-5 space-y-4 border border-slate-800/90"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-slate-400">
                        Approval #{item.id}
                      </span>
                      {item.incident_key && (
                        <Link
                          to={`/incidents/${item.incident_id}`}
                          className="font-mono text-xs font-semibold text-cyan-300 hover:text-cyan-200 underline underline-offset-2"
                        >
                          {item.incident_key}
                        </Link>
                      )}
                      {item.incident_severity && (
                        <SeverityBadge severity={item.incident_severity} />
                      )}
                      <span className="rounded-md border border-slate-700 bg-slate-900 px-2 py-0.5 text-[11px] font-semibold text-slate-200">
                        {item.priority}
                      </span>
                      <ApprovalStatusBadge status={item.status} />
                    </div>
                    <h3 className="text-sm font-semibold text-white">
                      {item.incident_title || `Incident #${item.incident_id}`}
                    </h3>
                    <p className="text-xs text-slate-400">
                      Service: <strong className="text-slate-200">{item.incident_service || '—'}</strong> ({item.incident_environment || 'production'}) · Requested by{' '}
                      <strong className="text-cyan-200">
                        {item.requested_by_email || item.requested_by_user_id}
                      </strong>{' '}
                      on {formatDateTime(item.created_at)}
                    </p>
                  </div>

                  {item.orchestration_run_id && (
                    <Link
                      to={`/agents/control?incidentId=${item.incident_id}`}
                      className="text-xs font-medium text-cyan-300 hover:text-cyan-200"
                    >
                      Run #{item.orchestration_run_id} →
                    </Link>
                  )}
                </div>

                {/* Recommendation Details */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/75 p-4 space-y-3 text-xs">
                  <div>
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-cyan-400">
                      AI Recommendation ({item.recommendation_ref})
                    </span>
                    <p className="mt-1 text-sm font-medium text-slate-100 leading-relaxed">
                      {item.recommendation_text}
                    </p>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-slate-800/80">
                    <div>
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-emerald-400">
                        Expected Impact
                      </span>
                      <p className="mt-0.5 text-slate-300">
                        {item.expected_impact || 'Standard controlled mitigation.'}
                      </p>
                    </div>
                    <div>
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-amber-400">
                        Potential Risks
                      </span>
                      <p className="mt-0.5 text-slate-300">
                        {item.potential_risks || 'Requires human review before execution.'}
                      </p>
                    </div>
                  </div>
                </div>

                {/* Existing Review Info */}
                {item.reviewed_by_user_id && (
                  <div className="rounded-xl border border-slate-800 bg-slate-900/50 px-3.5 py-2.5 text-xs text-slate-300 space-y-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span>
                        Reviewed by{' '}
                        <strong className="text-white">
                          {item.reviewed_by_email || item.reviewed_by_user_id}
                        </strong>
                      </span>
                      <span className="text-slate-500">{formatDateTime(item.reviewed_at)}</span>
                    </div>
                    {item.approval_comments && (
                      <p className="text-slate-200">Notes: {item.approval_comments}</p>
                    )}
                  </div>
                )}

                {/* Decision Controls */}
                {canDecide && (
                  <div className="space-y-3 pt-2 border-t border-slate-800/80">
                    {selfBlocked && (
                      <div className="flex items-center gap-2 rounded-lg border border-amber-500/35 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
                        <AlertTriangle className="h-4 w-4 shrink-0" />
                        <span>
                          Self-approval restriction enabled: another engineer or admin must approve or review your request (you may still cancel it).
                        </span>
                      </div>
                    )}
                    <div className="flex flex-col sm:flex-row gap-2.5">
                      <input
                        type="text"
                        value={commentById[item.id] ?? ''}
                        onChange={(e) =>
                          setCommentById((prev) => ({
                            ...prev,
                            [item.id]: e.target.value,
                          }))
                        }
                        placeholder="Review notes (required for Reject or Request Changes)..."
                        className="flex-1 rounded-xl border border-slate-700 bg-slate-950 px-3 py-2 text-xs text-slate-100 placeholder:text-slate-500"
                      />
                      <div className="flex flex-wrap gap-2">
                        <button
                          type="button"
                          disabled={submittingId === item.id || selfBlocked}
                          onClick={() => void handleDecision(item.id, 'approved')}
                          className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 px-3 py-2 text-xs font-semibold text-white disabled:opacity-45 cursor-pointer"
                        >
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          Approve
                        </button>
                        <button
                          type="button"
                          disabled={submittingId === item.id || selfBlocked}
                          onClick={() =>
                            void handleDecision(item.id, 'changes_requested')
                          }
                          className="inline-flex items-center gap-1.5 rounded-xl border border-amber-500/45 bg-amber-500/15 hover:bg-amber-500/25 px-3 py-2 text-xs font-semibold text-amber-200 disabled:opacity-45 cursor-pointer"
                        >
                          <MessageSquareWarning className="h-3.5 w-3.5" />
                          Request Changes
                        </button>
                        <button
                          type="button"
                          disabled={submittingId === item.id || selfBlocked}
                          onClick={() => void handleDecision(item.id, 'rejected')}
                          className="inline-flex items-center gap-1.5 rounded-xl border border-red-500/45 bg-red-500/15 hover:bg-red-500/25 px-3 py-2 text-xs font-semibold text-red-200 disabled:opacity-45 cursor-pointer"
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Reject
                        </button>
                        <button
                          type="button"
                          disabled={submittingId === item.id}
                          onClick={() => void handleDecision(item.id, 'cancelled')}
                          className="inline-flex items-center gap-1 rounded-xl border border-slate-700 bg-slate-900 hover:bg-slate-800 px-3 py-2 text-xs font-medium text-slate-300 disabled:opacity-45 cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
