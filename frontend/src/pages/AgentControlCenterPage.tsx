import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  Brain,
  CheckCircle2,
  Clock,
  Cpu,
  GitBranch,
  Loader2,
  Play,
  RotateCcw,
  ShieldCheck,
  SkipForward,
  Sparkles,
  Square,
  Workflow,
  Wrench,
} from 'lucide-react';
import {
  cancelOrchestration,
  getAgentCatalog,
  getIncidents,
  getOrchestrationRun,
  listIncidentOrchestrations,
  requestRemediationApproval,
  retryOrchestrationAgent,
  startOrchestration,
} from '../api/client';
import { AgentActivityTimeline } from '../components/incidents/AgentActivityTimeline';
import {
  ErrorBanner,
  LoadingState,
  SeverityBadge,
  StatusBadge,
} from '../components/ui/Badges';
import { useOrg } from '../hooks/useOrg';
import type {
  AgentCatalogItem,
  AgentOrchestrationRun,
  AgentStageExecution,
  Incident,
  OrchestrationAgentKey,
} from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

const PIPELINE_KEYS: OrchestrationAgentKey[] = [
  'triage',
  'memory',
  'investigation',
  'remediation',
  'verification',
];

function getAgentIcon(agentKey: string) {
  switch (agentKey) {
    case 'triage':
      return AlertTriangle;
    case 'memory':
      return Brain;
    case 'investigation':
      return Cpu;
    case 'remediation':
      return Wrench;
    case 'verification':
      return ShieldCheck;
    default:
      return Workflow;
  }
}

function getStageColorClasses(status?: string): string {
  switch (status) {
    case 'completed':
      return 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200';
    case 'running':
      return 'border-cyan-500/45 bg-cyan-500/15 text-cyan-200';
    case 'skipped':
      return 'border-slate-700 bg-slate-900/70 text-slate-300';
    case 'failed':
      return 'border-red-500/45 bg-red-500/15 text-red-200';
    default:
      return 'border-slate-800 bg-slate-950/70 text-slate-400';
  }
}

function StageStatusIcon({ status }: { status?: string }) {
  switch (status) {
    case 'completed':
      return <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />;
    case 'running':
      return <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-300" />;
    case 'skipped':
      return <SkipForward className="h-3.5 w-3.5 text-slate-400" />;
    case 'failed':
      return <AlertTriangle className="h-3.5 w-3.5 text-red-400" />;
    default:
      return <Clock className="h-3.5 w-3.5 text-slate-500" />;
  }
}

export function AgentControlCenterPage({ refreshTick }: { refreshTick: number }) {
  const { canWrite, role } = useOrg();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialIncId = searchParams.get('incidentId');

  const [catalog, setCatalog] = useState<AgentCatalogItem[]>([]);
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [selectedIncidentId, setSelectedIncidentId] = useState<number | null>(
    initialIncId ? Number(initialIncId) : null
  );
  const [runs, setRuns] = useState<AgentOrchestrationRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [selectedAgentKey, setSelectedAgentKey] =
    useState<OrchestrationAgentKey>('triage');

  const [useMemory, setUseMemory] = useState(true);
  const [forceRerun, setForceRerun] = useState(false);

  const [loading, setLoading] = useState(true);
  const [orchestrating, setOrchestrating] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [retryingKey, setRetryingKey] = useState<string | null>(null);
  const [requestingIdx, setRequestingIdx] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  // Load agent catalog and recent incidents
  useEffect(() => {
    const controller = new AbortController();

    async function loadBase() {
      try {
        const [catRes, incRes] = await Promise.all([
          getAgentCatalog(controller.signal),
          getIncidents({ per_page: 50 }, controller.signal),
        ]);
        if (controller.signal.aborted) return;
        setCatalog(catRes.agents);
        setIncidents(incRes.items);
        if (!selectedIncidentId && incRes.items.length > 0) {
          setSelectedIncidentId(incRes.items[0].id);
        }
        setError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(extractErrorMessage(err, 'Failed to load Agent Control Center data.'));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void loadBase();
    return () => controller.abort();
  }, [refreshTick, selectedIncidentId]);

  // Load orchestration runs whenever selectedIncidentId or reloadNonce changes
  useEffect(() => {
    if (!selectedIncidentId) return undefined;
    const controller = new AbortController();

    async function loadRuns() {
      try {
        const data = await listIncidentOrchestrations(
          selectedIncidentId as number,
          controller.signal
        );
        if (controller.signal.aborted) return;
        setRuns(data.runs);
        if (data.runs.length > 0) {
          setSelectedRunId((prev) =>
            prev && data.runs.some((r) => r.id === prev) ? prev : data.runs[0].id
          );
        } else {
          setSelectedRunId(null);
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(extractErrorMessage(err, 'Failed to load orchestration runs.'));
      }
    }

    void loadRuns();
    return () => controller.abort();
  }, [selectedIncidentId, reloadNonce, refreshTick]);

  const selectedIncident =
    incidents.find((inc) => inc.id === selectedIncidentId) ?? null;
  const activeRun =
    runs.find((r) => r.id === selectedRunId) ?? runs[0] ?? null;
  const activeRunId = activeRun?.id ?? null;

  const isRunActive =
    activeRun?.status === 'queued' || activeRun?.status === 'running';

  // Poll active asynchronous orchestration runs every 1.8s until terminal state
  useEffect(() => {
    if (!selectedIncidentId || !activeRunId || !isRunActive) return undefined;
    let cancelled = false;
    let inFlight = false;
    const runId = activeRunId;

    const timerId = window.setInterval(() => {
      if (inFlight || cancelled) return;
      inFlight = true;
      void getOrchestrationRun(selectedIncidentId, runId)
        .then((res) => {
          if (cancelled) return;
          const updated = res.orchestration;
          setRuns((prev) =>
            prev.map((item) => (item.id === updated.id ? updated : item))
          );
          if (updated.status !== 'queued' && updated.status !== 'running') {
            setReloadNonce((n) => n + 1);
          }
        })
        .catch(() => {
          // Non-blocking poll error; next tick or manual refresh recovers.
        })
        .finally(() => {
          inFlight = false;
        });
    }, 1800);

    return () => {
      cancelled = true;
      window.clearInterval(timerId);
    };
  }, [selectedIncidentId, activeRunId, isRunActive]);

  const agentMap = new Map<OrchestrationAgentKey, AgentStageExecution>();
  if (activeRun) {
    for (const a of activeRun.agents) {
      agentMap.set(a.agent_key, a);
    }
  }
  const inspectedAgent = agentMap.get(selectedAgentKey) ?? null;
  const finishedStagesCount = activeRun
    ? activeRun.agents.filter(
        (stage) => stage.status === 'completed' || stage.status === 'skipped'
      ).length
    : 0;
  const progressPercent = Math.round(
    (finishedStagesCount / PIPELINE_KEYS.length) * 100
  );

  const handleSelectIncident = (id: number) => {
    setSelectedIncidentId(id);
    setSelectedRunId(null);
    setActionMessage(null);
    setError(null);
    setSearchParams({ incidentId: String(id) });
  };

  const handleStartOrchestration = async () => {
    if (!selectedIncidentId) return;
    setOrchestrating(true);
    setError(null);
    setActionMessage(null);
    try {
      const res = await startOrchestration(selectedIncidentId, {
        use_memory: useMemory,
        force: forceRerun,
      });
      setSelectedRunId(res.orchestration.id);
      if (
        res.orchestration.status === 'queued' ||
        res.orchestration.status === 'running'
      ) {
        setActionMessage(
          `Orchestration Run #${res.orchestration.id} (${res.orchestration.status}) submitted to background worker.`
        );
      } else {
        setActionMessage(
          `Orchestration Run #${res.orchestration.id} is '${res.orchestration.status}'.`
        );
      }
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setError(extractErrorMessage(err, 'Orchestration submission failed.'));
      setReloadNonce((n) => n + 1);
    } finally {
      setOrchestrating(false);
    }
  };

  const handleCancelRun = async () => {
    if (!selectedIncidentId || !activeRun) return;
    setCancelling(true);
    setError(null);
    setActionMessage(null);
    try {
      const res = await cancelOrchestration(selectedIncidentId, activeRun.id);
      setActionMessage(
        `Orchestration Run #${res.orchestration.id} status is now '${res.status}'.`
      );
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to cancel orchestration run.'));
    } finally {
      setCancelling(false);
    }
  };

  const handleRetryAgent = async (agentKey: string) => {
    if (!selectedIncidentId || !activeRun) return;
    setRetryingKey(agentKey);
    setError(null);
    setActionMessage(null);
    try {
      const res = await retryOrchestrationAgent(
        selectedIncidentId,
        activeRun.id,
        agentKey
      );
      setActionMessage(
        `Retry queued for '${agentKey}' on Run #${res.orchestration.id} (${res.orchestration.status}).`
      );
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setError(extractErrorMessage(err, `Retry failed for agent '${agentKey}'.`));
    } finally {
      setRetryingKey(null);
    }
  };

  const handleRequestApproval = async (
    idx: number,
    actionItem: {
      action?: string;
      priority_tier?: string;
      expected_impact?: string;
      potential_risks?: string;
    }
  ) => {
    if (!selectedIncidentId || !activeRun || !actionItem.action) return;
    setRequestingIdx(idx);
    setError(null);
    setActionMessage(null);
    try {
      const res = await requestRemediationApproval(selectedIncidentId, {
        orchestration_run_id: activeRun.id,
        recommendation_ref: `run-${activeRun.id}-action-${idx + 1}`,
        recommendation_text: actionItem.action,
        priority: actionItem.priority_tier || 'P2 - Controlled Mitigation',
        expected_impact: actionItem.expected_impact,
        potential_risks: actionItem.potential_risks,
      });
      setActionMessage(
        `Submitted Approval Request #${res.approval.id} to Approval Center for human review.`
      );
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to request remediation approval.'));
    } finally {
      setRequestingIdx(null);
    }
  };

  if (loading && incidents.length === 0) {
    return <LoadingState message="Loading Multi-Agent Control Center..." />;
  }

  return (
    <div className="space-y-6">
      {!canWrite && (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          Read-only access (<strong>{role}</strong>): Viewing multi-agent orchestration status. Starting or retrying workflows requires Engineer or Admin role.
        </div>
      )}
      {error && <ErrorBanner title="Orchestration notice" message={error} />}

      {actionMessage && (
        <div className="rounded-xl border border-cyan-500/35 bg-cyan-500/10 px-4 py-3 text-xs text-cyan-100 flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-cyan-300 shrink-0" />
          <span>{actionMessage}</span>
        </div>
      )}

      {/* Orchestration Launch Bar */}
      <section className="agent-card p-5 border-cyan-500/30 space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-500/35 bg-cyan-500/15 text-cyan-300 shrink-0">
              <Workflow className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-base font-semibold text-white">
                Coordinated Multi-Agent Pipeline
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Coordinates Triage → Memory → Investigation → Remediation → Verification
                with scoped context handoffs, non-blocking memory resilience, and
                human-in-the-loop verification safety.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={useMemory}
                onChange={(e) => setUseMemory(e.target.checked)}
                className="rounded border-slate-700"
              />
              Memory Agent ON
            </label>

            <label className="inline-flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={forceRerun}
                onChange={(e) => setForceRerun(e.target.checked)}
                className="rounded border-slate-700"
              />
              Force New Run
            </label>

            <button
              type="button"
              disabled={!selectedIncidentId || orchestrating || isRunActive || !canWrite}
              onClick={() => void handleStartOrchestration()}
              className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 px-4 py-2 text-xs font-semibold text-slate-950 disabled:opacity-50 cursor-pointer"
            >
              {orchestrating || isRunActive ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  {activeRun?.status === 'queued'
                    ? 'Queued in Worker...'
                    : 'Executing Async...'}
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5" />
                  Run Multi-Agent Workflow
                </>
              )}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-slate-800/80 text-xs">
          <div>
            <label className="block text-slate-400 mb-1" htmlFor="ctrl-incident">
              Target Incident
            </label>
            <select
              id="ctrl-incident"
              value={selectedIncidentId ?? ''}
              onChange={(e) => handleSelectIncident(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
            >
              {incidents.length === 0 ? (
                <option value="">No incidents available</option>
              ) : (
                incidents.map((inc) => (
                  <option key={inc.id} value={inc.id}>
                    {inc.incident_key} · {inc.service_name} ({inc.severity}) — {inc.title}
                  </option>
                ))
              )}
            </select>
          </div>

          {selectedIncident && (
            <div className="rounded-lg border border-slate-800 bg-slate-950/60 px-3.5 py-2 flex flex-wrap items-center justify-between gap-2">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="font-mono font-semibold text-cyan-300">
                    {selectedIncident.incident_key}
                  </span>
                  <SeverityBadge severity={selectedIncident.severity} />
                  <StatusBadge status={selectedIncident.status} />
                </div>
                <p className="text-[11px] text-slate-400">
                  {selectedIncident.service_name} ({selectedIncident.environment})
                </p>
              </div>
              <Link
                to={`/incidents/${selectedIncident.id}`}
                className="text-xs font-semibold text-cyan-300 hover:text-cyan-200"
              >
                Open Incident →
              </Link>
            </div>
          )}
        </div>
      </section>

      {/* Orchestration Workflow Pipeline Visualization */}
      <section className="agent-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <GitBranch className="h-4 w-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-white">
              Orchestration Workflow Visualization
            </h3>
            {activeRun && (
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${
                    activeRun.status === 'completed'
                      ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                      : activeRun.status === 'partially_completed' ||
                        activeRun.status === 'degraded'
                      ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
                      : activeRun.status === 'failed'
                      ? 'border-red-500/35 bg-red-500/10 text-red-300'
                      : activeRun.status === 'cancelled'
                      ? 'border-slate-600 bg-slate-800/70 text-slate-300'
                      : 'border-cyan-500/35 bg-cyan-500/10 text-cyan-200'
                  }`}
                >
                  Run #{activeRun.id}: {activeRun.status.replace('_', ' ')}
                  {activeRun.total_duration_ms !== null
                    ? ` (${activeRun.total_duration_ms} ms)`
                    : ''}
                </span>
                {isRunActive && canWrite && (
                  <button
                    type="button"
                    disabled={cancelling}
                    onClick={() => void handleCancelRun()}
                    className="inline-flex items-center gap-1 rounded-lg border border-red-500/40 bg-red-500/10 px-2.5 py-1 text-[11px] font-semibold text-red-200 hover:bg-red-500/20 cursor-pointer disabled:opacity-50"
                  >
                    <Square className="h-3 w-3" />
                    {cancelling ? 'Cancelling...' : 'Cancel Run'}
                  </button>
                )}
              </div>
            )}
          </div>

          {runs.length > 1 && (
            <div className="flex flex-wrap gap-1.5 text-xs">
              {runs.slice(0, 5).map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setSelectedRunId(r.id)}
                  className={`rounded-lg border px-2.5 py-1 cursor-pointer ${
                    activeRun?.id === r.id
                      ? 'border-cyan-500/45 bg-cyan-500/15 text-cyan-200'
                      : 'border-slate-800 bg-slate-900 text-slate-400 hover:text-white'
                  }`}
                >
                  Run #{r.id} ({r.status})
                </button>
              ))}
            </div>
          )}
        </div>

        {activeRun && (
          <div className="rounded-xl border border-slate-800/90 bg-slate-950/60 p-3.5 space-y-2 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-3 text-slate-300">
                <span>
                  Current Stage:{' '}
                  <strong className="font-mono text-cyan-300">
                    {activeRun.current_stage}
                  </strong>
                </span>
                <span>
                  Progress:{' '}
                  <strong className="text-white">
                    {finishedStagesCount}/{PIPELINE_KEYS.length} stages ({progressPercent}%)
                  </strong>
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-400">
                {activeRun.queued_at && (
                  <span>Queued: {formatDateTime(activeRun.queued_at)}</span>
                )}
                {activeRun.started_at && (
                  <span>Started: {formatDateTime(activeRun.started_at)}</span>
                )}
                {activeRun.completed_at && (
                  <span>Completed: {formatDateTime(activeRun.completed_at)}</span>
                )}
              </div>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className={`h-full transition-all duration-300 ${
                  activeRun.status === 'failed'
                    ? 'bg-red-500'
                    : activeRun.status === 'cancelled'
                    ? 'bg-slate-500'
                    : activeRun.status === 'partially_completed' ||
                      activeRun.status === 'degraded'
                    ? 'bg-amber-400'
                    : 'bg-cyan-400'
                }`}
                style={{ width: `${progressPercent}%` }}
              />
            </div>
            {activeRun.error_summary && (
              <div className="rounded-lg border border-red-500/35 bg-red-500/10 px-3 py-2 text-red-200">
                <strong>Execution issue:</strong> {activeRun.error_summary}
              </div>
            )}
          </div>
        )}

        {/* Visual Chain: Incident -> Triage -> Memory -> Investigation -> Remediation -> Verification */}
        <div className="flex flex-col lg:flex-row lg:items-stretch gap-2.5 overflow-x-auto pb-1">
          <div className="rounded-xl border border-slate-700/80 bg-slate-950/90 p-3 min-w-[140px] flex flex-col justify-between">
            <span className="text-[10px] uppercase tracking-wider text-slate-500">
              Trigger
            </span>
            <p className="mt-1 text-xs font-semibold text-white">
              {selectedIncident ? selectedIncident.incident_key : 'Incident'}
            </p>
            <span className="mt-2 inline-flex items-center gap-1 text-[11px] text-emerald-300">
              <CheckCircle2 className="h-3.5 w-3.5" />
              Ready
            </span>
          </div>

          {PIPELINE_KEYS.map((key) => {
            const stage = agentMap.get(key);
            const Icon = getAgentIcon(key);
            const isSelected = selectedAgentKey === key;
            const status = orchestrating
              ? activeRun?.current_stage === key
                ? 'running'
                : stage?.status
              : stage?.status;

            return (
              <div key={key} className="flex flex-col lg:flex-row items-center gap-2">
                <ArrowRight className="h-4 w-4 text-slate-600 rotate-90 lg:rotate-0 shrink-0" />
                <button
                  type="button"
                  onClick={() => setSelectedAgentKey(key)}
                  className={`w-full lg:w-[175px] text-left rounded-xl border p-3 transition cursor-pointer ${getStageColorClasses(
                    status
                  )} ${isSelected ? 'ring-2 ring-cyan-400/70' : 'hover:border-slate-600'}`}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <Icon className="h-4 w-4 shrink-0" />
                    <StageStatusIcon status={status} />
                  </div>
                  <p className="mt-2 text-xs font-semibold text-white capitalize">
                    {key} Agent
                  </p>
                  <div className="mt-1 flex items-center justify-between text-[11px] opacity-85">
                    <span className="capitalize">{status ?? 'pending'}</span>
                    {stage && <span>{stage.duration_ms} ms</span>}
                  </div>
                </button>
              </div>
            );
          })}
        </div>

        {/* Selected Stage Details + Retry Controls */}
        {activeRun ? (
          inspectedAgent ? (
            <div className="rounded-xl border border-slate-800 bg-slate-950/75 p-4 space-y-3 text-xs">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h4 className="text-sm font-semibold text-white">
                    {inspectedAgent.role} ({inspectedAgent.agent_name})
                  </h4>
                  <p className="text-slate-300 mt-0.5">{inspectedAgent.summary}</p>
                </div>

                <div className="flex items-center gap-2">
                  <span className="font-mono text-slate-400">
                    Duration: {inspectedAgent.duration_ms} ms
                  </span>
                  {inspectedAgent.status === 'failed' && inspectedAgent.retryable && (
                    <button
                      type="button"
                      disabled={retryingKey === inspectedAgent.agent_key}
                      onClick={() => void handleRetryAgent(inspectedAgent.agent_key)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/45 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 cursor-pointer disabled:opacity-50"
                    >
                      {retryingKey === inspectedAgent.agent_key ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <RotateCcw className="h-3.5 w-3.5" />
                      )}
                      Retry Failed Agent
                    </button>
                  )}
                </div>
              </div>

              {inspectedAgent.error && (
                <div className="rounded-lg border border-red-500/35 bg-red-500/10 p-3 text-red-200">
                  <strong>Failure detail:</strong> {inspectedAgent.error}
                </div>
              )}

              {inspectedAgent.agent_key === 'remediation' &&
                Array.isArray(inspectedAgent.output?.prioritized_actions) &&
                inspectedAgent.output.prioritized_actions.length > 0 && (
                  <div className="space-y-2">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      Submit Recommended Actions for Human Approval
                    </p>
                    {(
                      inspectedAgent.output.prioritized_actions as Array<{
                        action?: string;
                        priority_tier?: string;
                        expected_impact?: string;
                        potential_risks?: string;
                      }>
                    ).map((act, idx) => (
                      <div
                        key={`rem-act-${idx}`}
                        className="rounded-lg border border-slate-800 bg-slate-900/70 p-3 flex flex-wrap items-center justify-between gap-2"
                      >
                        <div className="space-y-0.5 max-w-2xl">
                          <span className="text-[10px] font-semibold text-cyan-300">
                            {act.priority_tier || 'Advisory Action'}
                          </span>
                          <p className="text-slate-100 font-medium">{act.action}</p>
                        </div>
                        {canWrite && (
                          <button
                            type="button"
                            disabled={requestingIdx === idx}
                            onClick={() => void handleRequestApproval(idx, act)}
                            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 hover:bg-emerald-500/25 px-3 py-1.5 text-[11px] font-semibold text-emerald-200 cursor-pointer disabled:opacity-50"
                          >
                            <ShieldCheck className="h-3.5 w-3.5" />
                            {requestingIdx === idx
                              ? 'Requesting...'
                              : 'Request Human Approval'}
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                )}

              <pre className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-[11px] text-slate-300">
                {JSON.stringify(inspectedAgent.output, null, 2)}
              </pre>
            </div>
          ) : null
        ) : (
          <p className="text-xs text-slate-400 py-3 text-center">
            No orchestration run has executed for this incident yet. Click{' '}
            <strong>Run Multi-Agent Workflow</strong> above to start.
          </p>
        )}
      </section>

      {/* Agent-to-Agent Handoffs */}
      {activeRun && activeRun.handoffs.length > 0 && (
        <section className="agent-card p-5 space-y-3">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <h3 className="text-sm font-semibold text-white">
              Agent-to-Agent Scoped Handoffs ({activeRun.handoffs.length})
            </h3>
            <span className="text-xs text-slate-400">
              Orchestrator context passing audit
            </span>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-xs">
            {activeRun.handoffs.map((h, idx) => (
              <div
                key={`${h.from_agent}-${h.to_agent}-${idx}`}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-cyan-300">
                    {h.from_agent} → {h.to_agent}
                  </span>
                  <span className="text-[10px] text-slate-500">
                    {formatDateTime(h.timestamp)}
                  </span>
                </div>
                <p className="text-slate-300">{h.reason}</p>
                <p className="text-[11px] text-slate-500 font-mono">
                  Scoped keys: {h.payload_keys.join(', ')}
                </p>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Specialized Agent Catalog */}
      <section className="agent-card p-5 space-y-4">
        <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
          <Bot className="h-4 w-4 text-purple-400" />
          <h3 className="text-sm font-semibold text-white">
            Specialized Agents &amp; Responsibilities
          </h3>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
          {catalog.map((item) => {
            const Icon = getAgentIcon(item.agent_key);
            return (
              <div
                key={item.agent_key}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2 text-xs"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Icon className="h-4 w-4 text-cyan-400" />
                    <span className="font-semibold text-white">{item.role}</span>
                  </div>
                  <span className="rounded-md border border-slate-800 bg-slate-900 px-2 py-0.5 font-mono text-[10px] text-slate-400">
                    {item.agent_name}
                  </span>
                </div>
                <p className="text-slate-300">{item.description}</p>
                <ul className="list-disc pl-4 space-y-1 text-[11px] text-slate-400">
                  {item.responsibilities.map((resp) => (
                    <li key={resp}>{resp}</li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      </section>

      {/* Persisted Agent Activity Timeline */}
      {selectedIncidentId && (
        <AgentActivityTimeline
          incidentId={selectedIncidentId}
          isLive={orchestrating}
          refreshTrigger={reloadNonce + (activeRun?.id ?? 0)}
        />
      )}
    </div>
  );
}
