import { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Brain,
  CheckCircle2,
  Clock,
  Database,
  GitCompare,
  Loader2,
  ShieldCheck,
  Sparkles,
  Terminal,
} from 'lucide-react';
import {
  getIncidentDetail,
  investigateIncident,
  resolveIncident,
  updateIncident,
} from '../api/client';
import { AgentActivityTimeline } from '../components/incidents/AgentActivityTimeline';
import { IncidentCollaborationPanel } from '../components/incidents/IncidentCollaborationPanel';
import { InvestigationResultView } from '../components/incidents/InvestigationResultView';
import { MemoryCompareView } from '../components/incidents/MemoryCompareView';
import { ProactivePatternBanner } from '../components/incidents/ProactivePatternBanner';
import { ResolutionModal } from '../components/incidents/ResolutionModal';
import { useOrg } from '../hooks/useOrg';
import { useAuth } from '../hooks/useAuth';
import {
  ErrorBanner,
  LoadingState,
  SeverityBadge,
  StatusBadge,
} from '../components/ui/Badges';
import type {
  IncidentDetail,
  IncidentStatus,
  InvestigateResponse,
  ResolveIncidentPayload,
  ResolveIncidentResponse,
} from '../types/incident';
import {
  extractErrorMessage,
  formatDateTime,
  formatMinutes,
} from '../utils/format';

export function IncidentDetailPage({ refreshTick }: { refreshTick: number }) {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const { canWrite, role } = useOrg();

  const [incident, setIncident] = useState<IncidentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [localReload, setLocalReload] = useState(0);

  const [useMemory, setUseMemory] = useState(true);
  const [investigating, setInvestigating] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [compareStep, setCompareStep] = useState<string | null>(null);
  const [compareResult, setCompareResult] = useState<{
    withoutMemory: InvestigateResponse;
    withMemory: InvestigateResponse;
  } | null>(null);
  const [investigateError, setInvestigateError] = useState<string | null>(null);
  const [liveInvestigationMeta, setLiveInvestigationMeta] =
    useState<InvestigateResponse | null>(null);
  const [selectedInvestigationId, setSelectedInvestigationId] = useState<number | null>(
    null
  );

  const [resolutionModalOpen, setResolutionModalOpen] = useState(false);
  const [resolveInitialRootCause, setResolveInitialRootCause] = useState<string | null>(
    null
  );
  const [resolving, setResolving] = useState(false);
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [lastResolveResult, setLastResolveResult] =
    useState<ResolveIncidentResponse | null>(null);

  const [statusUpdating, setStatusUpdating] = useState(false);
  const [statusUpdateError, setStatusUpdateError] = useState<string | null>(null);

  useEffect(() => {
    if (!id) return;
    const controller = new AbortController();

    getIncidentDetail(id, controller.signal)
      .then((detail) => {
        setIncident(detail);
        setLoadError(null);
        if (detail.investigations.length > 0) {
          setSelectedInvestigationId((prev) => prev ?? detail.investigations[0].id);
        }
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        setLoadError(extractErrorMessage(err, 'Failed to load incident details.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [id, refreshTick, localReload]);

  const handleInvestigate = async (memoryFlag = useMemory) => {
    if (!incident) return;
    setInvestigating(true);
    setInvestigateError(null);
    try {
      const response = await investigateIncident(incident.id, {
        use_memory: memoryFlag,
      });
      setLiveInvestigationMeta(response);
      setSelectedInvestigationId(response.investigation.id);
      setLocalReload((n) => n + 1);
    } catch (err) {
      setInvestigateError(
        extractErrorMessage(
          err,
          'AI investigation failed. Verify backend and Groq configuration.'
        )
      );
    } finally {
      setInvestigating(false);
    }
  };

  const handleCompare = async () => {
    if (!incident) return;
    setComparing(true);
    setInvestigateError(null);
    setCompareResult(null);
    try {
      setCompareStep('Running baseline with Memory: OFF...');
      const withoutMemory = await investigateIncident(incident.id, {
        use_memory: false,
      });
      setCompareStep('Running with Memory: ON (Hindsight recall)...');
      const withMemory = await investigateIncident(incident.id, {
        use_memory: true,
      });
      setCompareResult({ withoutMemory, withMemory });
      setLiveInvestigationMeta(withMemory);
      setSelectedInvestigationId(withMemory.investigation.id);
      setLocalReload((n) => n + 1);
    } catch (err) {
      setInvestigateError(
        extractErrorMessage(
          err,
          'Memory comparison failed. Verify Groq and rate-limit configuration.'
        )
      );
    } finally {
      setComparing(false);
      setCompareStep(null);
    }
  };

  const handleResolveSubmit = async (payload: ResolveIncidentPayload) => {
    if (!incident) return;
    setResolving(true);
    setResolveError(null);
    try {
      const result = await resolveIncident(incident.id, payload);
      setLastResolveResult(result);
      setResolutionModalOpen(false);
      setLocalReload((n) => n + 1);
    } catch (err) {
      setResolveError(
        extractErrorMessage(err, 'Failed to submit verified resolution.')
      );
    } finally {
      setResolving(false);
    }
  };

  const handleStatusChange = async (newStatus: IncidentStatus) => {
    if (!incident || newStatus === incident.status) return;
    setStatusUpdating(true);
    setStatusUpdateError(null);
    try {
      await updateIncident(incident.id, { status: newStatus });
      setLocalReload((n) => n + 1);
    } catch (err) {
      setStatusUpdateError(
        extractErrorMessage(err, 'Failed to update incident status.')
      );
    } finally {
      setStatusUpdating(false);
    }
  };

  if (loading && !incident) {
    return <LoadingState message="Loading incident details..." />;
  }

  if (loadError && !incident) {
    return (
      <div className="space-y-4">
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-slate-200"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Incidents
        </Link>
        <ErrorBanner
          title="Could not load incident"
          message={loadError}
          onRetry={() => {
            setLoading(true);
            setLoadError(null);
            setLocalReload((n) => n + 1);
          }}
        />
      </div>
    );
  }

  if (!incident) return null;

  const activeInvestigation =
    incident.investigations.find((inv) => inv.id === selectedInvestigationId) ??
    incident.investigations[0] ??
    null;

  const liveMetaForActive =
    liveInvestigationMeta &&
    activeInvestigation &&
    liveInvestigationMeta.investigation.id === activeInvestigation.id
      ? liveInvestigationMeta
      : null;

  return (
    <div className="space-y-6">
      {/* Top Breadcrumb */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-slate-200"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Incidents
        </Link>
        <div className="flex items-center gap-2 text-xs text-slate-400">
          <span>Status:</span>
          <select
            aria-label="Change incident status"
            value={incident.status}
            disabled={statusUpdating || !canWrite}
            onChange={(e) => void handleStatusChange(e.target.value as IncidentStatus)}
            className="px-2.5 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-blue-500"
          >
            <option value="open">Open</option>
            <option value="investigating">Investigating</option>
            <option value="resolved">Resolved</option>
          </select>
        </div>
      </div>

      {!canWrite && (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          Read-only access (<strong>{role}</strong>): Investigating, updating, and verifying resolutions require Engineer or Admin role.
        </div>
      )}

      {statusUpdateError && (
        <ErrorBanner title="Status update failed" message={statusUpdateError} />
      )}

      {/* Incident Overview Card */}
      <div className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 sm:p-6 shadow-xl shadow-black/25 space-y-5">
        <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-4">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="font-mono text-xs font-semibold px-2.5 py-1 rounded bg-blue-500/15 text-blue-300 border border-blue-500/30">
                {incident.incident_key}
              </span>
              <SeverityBadge severity={incident.severity} />
              <StatusBadge status={incident.status} />
              <span className="text-xs px-2.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300 capitalize">
                {incident.environment}
              </span>
              <span className="text-xs px-2.5 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400 capitalize">
                {incident.category}
              </span>
            </div>
            <h2 className="text-lg sm:text-xl font-bold text-white">
              {incident.title}
            </h2>
            <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
              <span>
                Service:{' '}
                <strong className="text-slate-200">{incident.service_name}</strong>
              </span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" />
                Created: {formatDateTime(incident.created_at)}
              </span>
              {incident.resolved_at && (
                <span>
                  Resolved: {formatDateTime(incident.resolved_at)} (
                  {formatMinutes(incident.resolution_time_minutes)})
                </span>
              )}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <button
              type="button"
              role="switch"
              aria-checked={useMemory}
              disabled={investigating || comparing}
              onClick={() => setUseMemory((prev) => !prev)}
              className={`inline-flex items-center gap-2 px-3.5 py-2.5 rounded-lg text-xs sm:text-sm font-semibold border transition-colors cursor-pointer disabled:opacity-50 ${
                useMemory
                  ? 'bg-cyan-500/15 text-cyan-200 border-cyan-500/40 hover:bg-cyan-500/25'
                  : 'bg-slate-900 text-slate-300 border-slate-700 hover:text-white'
              }`}
            >
              <Brain className="h-4 w-4" />
              Memory: {useMemory ? 'ON' : 'OFF'}
            </button>

            <button
              type="button"
              disabled={investigating || comparing || !canWrite}
              onClick={() => void handleInvestigate()}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white shadow-md shadow-blue-950/50 disabled:opacity-50 transition-colors cursor-pointer"
            >
              {investigating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Investigating...
                </>
              ) : (
                <>
                  <Sparkles className="h-4 w-4" />
                  Investigate with AI
                </>
              )}
            </button>

            <button
              type="button"
              disabled={investigating || comparing || !canWrite}
              onClick={() => void handleCompare()}
              className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-lg text-sm font-semibold bg-slate-800 hover:bg-slate-700 text-cyan-200 border border-cyan-500/35 disabled:opacity-50 transition-colors cursor-pointer"
            >
              {comparing ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Comparing...
                </>
              ) : (
                <>
                  <GitCompare className="h-4 w-4" />
                  Compare
                </>
              )}
            </button>

            <button
              type="button"
              disabled={!canWrite}
              onClick={() => {
                setResolveError(null);
                setResolutionModalOpen(true);
              }}
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-lg text-sm font-semibold bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-50 shadow-md shadow-emerald-950/40 transition-colors cursor-pointer"
            >
              <ShieldCheck className="h-4 w-4" />
              Confirm Resolution
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-2 border-t border-slate-800/80">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-1.5">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Observed Symptoms
            </h3>
            <p className="text-sm text-slate-200 leading-relaxed whitespace-pre-wrap">
              {incident.symptoms}
            </p>
          </div>

          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4 space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-slate-400">
              <Terminal className="h-3.5 w-3.5" />
              Error Logs / Stack Trace
            </div>
            {incident.error_logs ? (
              <pre className="text-xs font-mono text-slate-300 overflow-x-auto whitespace-pre-wrap leading-relaxed">
                {incident.error_logs}
              </pre>
            ) : (
              <p className="text-xs text-slate-500 italic">No error logs attached.</p>
            )}
          </div>
        </div>
      </div>

      {/* Resolution Sync Outcome Banner (shown immediately after POST /resolve) */}
      {incident.proactive_pattern && (
        <ProactivePatternBanner pattern={incident.proactive_pattern} />
      )}

      {lastResolveResult && (
        <div className="rounded-xl border border-slate-700 bg-[#0b1324] p-4 sm:p-5 space-y-3 shadow-lg shadow-black/20">
          <h3 className="text-sm font-semibold text-white">
            Resolution Verification Status
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3.5 flex items-start gap-3">
              <Database className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
              <div className="text-xs">
                <p className="font-semibold text-emerald-200">
                  Database Save: Confirmed
                </p>
                <p className="text-emerald-200/80 mt-0.5">
                  Resolution #{lastResolveResult.resolution.id} persisted to SQLite and{' '}
                  {lastResolveResult.incident.incident_key} marked resolved.
                </p>
              </div>
            </div>

            {lastResolveResult.memory_sync.stored_in_hindsight ? (
              <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 p-3.5 flex items-start gap-3">
                <Brain className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                <div className="text-xs">
                  <p className="font-semibold text-emerald-200">
                    Hindsight Memory Sync:{' '}
                    {lastResolveResult.memory_sync.status === 'already_synced'
                      ? 'Already Synced (Duplicate Prevented)'
                      : 'Stored'}
                  </p>
                  <p className="text-emerald-200/80 mt-0.5">
                    Verified resolution retained in Hindsight Cloud for future recall.
                  </p>
                </div>
              </div>
            ) : (
              <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3.5 flex items-start gap-3">
                <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                <div className="text-xs">
                  <p className="font-semibold text-amber-200">
                    Hindsight Memory Sync: Failed (Database Resolution Preserved)
                  </p>
                  <p className="text-amber-200/85 mt-0.5">
                    {lastResolveResult.memory_sync.error ||
                      'Hindsight Cloud could not retain this memory right now. You can retry with the same verified details later without duplicating the database record.'}
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* AI Investigation Loading / Error / Result */}
      {investigating && (
        <div className="rounded-xl border border-blue-500/35 bg-blue-500/10 p-6 flex items-center gap-4">
          <Loader2 className="h-6 w-6 text-blue-400 animate-spin shrink-0" />
          <div>
            <p className="text-sm font-semibold text-blue-100">
              Running AI Incident Investigation...
            </p>
            <p className="text-xs text-blue-200/80 mt-0.5">
              Sanitizing logs, querying Hindsight Cloud for similar historical fixes, and
              analyzing root-cause hypotheses via Groq.
            </p>
          </div>
        </div>
      )}

      {investigateError && (
        <ErrorBanner
          title="AI Investigation Failed"
          message={investigateError}
          onRetry={() => void handleInvestigate()}
        />
      )}

      {comparing && compareStep && (
        <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 p-5 flex items-center gap-3 text-sm text-cyan-200">
          <Loader2 className="h-5 w-5 text-cyan-400 animate-spin shrink-0" />
          <div>
            <p className="font-semibold">Running Memory OFF vs Memory ON Comparison</p>
            <p className="text-xs text-slate-300 mt-0.5">{compareStep}</p>
          </div>
        </div>
      )}

      {compareResult && (
        <MemoryCompareView
          withoutMemory={compareResult.withoutMemory}
          withMemory={compareResult.withMemory}
          onClose={() => setCompareResult(null)}
        />
      )}

      {activeInvestigation ? (
        <div className="space-y-4">
          {incident.investigations.length > 1 && (
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-800 bg-[#0b1324] px-4 py-2.5 text-xs">
              <span className="text-slate-400">
                Investigation History ({incident.investigations.length} runs)
              </span>
              <div className="flex flex-wrap gap-2">
                {incident.investigations.map((inv, idx) => (
                  <button
                    key={inv.id}
                    type="button"
                    onClick={() => setSelectedInvestigationId(inv.id)}
                    className={`px-2.5 py-1 rounded border cursor-pointer ${
                      inv.id === activeInvestigation.id
                        ? 'bg-blue-500/20 text-blue-300 border-blue-500/40'
                        : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
                    }`}
                  >
                    Run #{incident.investigations.length - idx} ·{' '}
                    {inv.memory_enabled === false || inv.hindsight_status === 'skipped'
                      ? 'Mem OFF'
                      : 'Mem ON'}
                  </button>
                ))}
              </div>
            </div>
          )}

          <InvestigationResultView
            investigation={activeInvestigation}
            liveMeta={liveMetaForActive}
            incidentId={incident.id}
            resolutions={incident.resolutions}
            onFeedbackSaved={() => setLocalReload((n) => n + 1)}
            onOpenResolveWithRootCause={(rcText) => {
              setResolveError(null);
              setResolveInitialRootCause(rcText);
              setResolutionModalOpen(true);
            }}
          />
        </div>
      ) : (
        !investigating && (
          <div className="rounded-xl border border-dashed border-slate-800 bg-[#0b1324] p-8 text-center space-y-3">
            <Sparkles className="h-7 w-7 text-blue-400 mx-auto" />
            <h3 className="text-sm font-semibold text-white">
              No AI Investigation Run Yet
            </h3>
            <p className="text-xs text-slate-400 max-w-lg mx-auto">
              Click <strong>Investigate with AI</strong> above to query Hindsight Cloud for
              historical incidents and generate ranked root-cause hypotheses with Groq.
            </p>
          </div>
        )
      )}

      {/* Agent Execution Observability Timeline */}
      <AgentActivityTimeline
        incidentId={incident.id}
        isLive={investigating || comparing}
        refreshTrigger={
          localReload +
          incident.investigations.length * 10 +
          incident.resolutions.length
        }
      />

      {/* Recorded Resolutions */}
      {incident.resolutions.length > 0 && (
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-white">
                Engineer-Verified Resolutions ({incident.resolutions.length})
              </h3>
            </div>
          </div>

          <div className="space-y-3">
            {incident.resolutions.map((res) => (
              <div
                key={res.id}
                className="rounded-lg border border-slate-800 bg-slate-950/70 p-4 space-y-2.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-xs text-slate-400">
                    Verified by <strong className="text-slate-200">{res.verified_by}</strong>{' '}
                    · {formatDateTime(res.created_at)}
                  </span>
                  <span
                    className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${
                      res.stored_in_hindsight
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                    }`}
                  >
                    {res.stored_in_hindsight
                      ? 'Synced to Hindsight Memory'
                      : 'Saved in DB (Hindsight Sync Pending/Failed)'}
                  </span>
                </div>
                <div className="text-xs space-y-1.5 text-slate-300">
                  <p>
                    <strong className="text-slate-100">Confirmed Root Cause:</strong>{' '}
                    {res.confirmed_root_cause}
                  </p>
                  <p>
                    <strong className="text-slate-100">Fix Applied:</strong>{' '}
                    {res.fix_applied}
                  </p>
                  {res.prevention_notes && (
                    <p>
                      <strong className="text-slate-100">Prevention Notes:</strong>{' '}
                      {res.prevention_notes}
                    </p>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <IncidentCollaborationPanel
        incidentId={incident.id}
        refreshTick={refreshTick}
        onAssigned={() => setLocalReload((n) => n + 1)}
      />

      {resolutionModalOpen && (
        <ResolutionModal
          isOpen={resolutionModalOpen}
          incidentKey={incident.incident_key}
          initialRootCause={
            resolveInitialRootCause ??
            activeInvestigation?.feedback?.actual_root_cause ??
            activeInvestigation?.root_causes[0]?.cause ??
            ''
          }
          initialVerifier={user?.email ?? ''}
          submitting={resolving}
          error={resolveError}
          onClose={() => {
            setResolutionModalOpen(false);
            setResolveInitialRootCause(null);
          }}
          onSubmit={handleResolveSubmit}
        />
      )}
    </div>
  );
}
