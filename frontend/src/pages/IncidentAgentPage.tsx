import { useEffect, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  AlertTriangle,
  Bot,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  Database,
  GitCompare,
  Lightbulb,
  Link2,
  Loader2,
  PlusCircle,
  Send,
  ShieldCheck,
  Sparkles,
  Terminal,
} from 'lucide-react';
import {
  createIncident,
  getIncidentDetail,
  getIncidents,
  investigateIncident,
  recallMemories,
  resolveIncident,
} from '../api/client';
import { AgentActivityTimeline } from '../components/incidents/AgentActivityTimeline';
import { InvestigationResultView } from '../components/incidents/InvestigationResultView';
import { MemoryCompareView } from '../components/incidents/MemoryCompareView';
import { ProactivePatternBanner } from '../components/incidents/ProactivePatternBanner';
import { ResolutionModal } from '../components/incidents/ResolutionModal';
import {
  ErrorBanner,
  LoadingState,
  SeverityBadge,
  StatusBadge,
} from '../components/ui/Badges';
import { useAuth } from '../hooks/useAuth';
import type {
  Environment,
  HealthResponse,
  Incident,
  IncidentDetail,
  InvestigateResponse,
  MemoryRecallResponse,
  ResolveIncidentPayload,
  ResolveIncidentResponse,
  Severity,
} from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

export function IncidentAgentPage({
  health,
  refreshTick,
}: {
  health: HealthResponse | null;
  refreshTick: number;
}) {
  const { user } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const requestedId = searchParams.get('incidentId');

  const [mode, setMode] = useState<'select' | 'create'>('select');
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<number | null>(
    requestedId ? Number(requestedId) : null
  );
  const [detail, setDetail] = useState<IncidentDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  // Inline New Incident & Logs form state
  const [title, setTitle] = useState('');
  const [serviceName, setServiceName] = useState('');
  const [environment, setEnvironment] = useState<Environment>('production');
  const [severity, setSeverity] = useState<Severity>('high');
  const [category, setCategory] = useState('database');
  const [symptoms, setSymptoms] = useState('');
  const [errorLogs, setErrorLogs] = useState('');
  const [createError, setCreateError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  // Investigation & Memory ON/OFF comparison state
  const [useMemory, setUseMemory] = useState(true);
  const [investigating, setInvestigating] = useState(false);
  const [comparing, setComparing] = useState(false);
  const [compareStep, setCompareStep] = useState<string | null>(null);
  const [compareResult, setCompareResult] = useState<{
    withoutMemory: InvestigateResponse;
    withMemory: InvestigateResponse;
  } | null>(null);
  const [investigateError, setInvestigateError] = useState<string | null>(null);
  const [liveMeta, setLiveMeta] = useState<InvestigateResponse | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);

  // Stage 1: Pre-Investigation Memory Recall state
  const [preRecall, setPreRecall] = useState<MemoryRecallResponse | null>(null);
  const [preRecallLoading, setPreRecallLoading] = useState(false);
  const [preRecallError, setPreRecallError] = useState<string | null>(null);
  const [expandedMemoryIdx, setExpandedMemoryIdx] = useState<number | null>(null);

  // Resolution state
  const [resolutionModalOpen, setResolutionModalOpen] = useState(false);
  const [resolveInitialRootCause, setResolveInitialRootCause] = useState<string | null>(
    null
  );
  const [resolving, setResolving] = useState(false);
  const [resolveError, setResolveError] = useState<string | null>(null);
  const [lastResolveResult, setLastResolveResult] =
    useState<ResolveIncidentResponse | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  // Load incident list for selector
  useEffect(() => {
    const controller = new AbortController();
    getIncidents({ per_page: 50 }, controller.signal)
      .then((res) => {
        setIncidents(res.items);
        setListError(null);
        setSelectedId((prev) => {
          if (prev && res.items.some((i) => i.id === prev)) return prev;
          if (requestedId) {
            const parsed = Number(requestedId);
            if (!Number.isNaN(parsed) && res.items.some((i) => i.id === parsed)) {
              return parsed;
            }
          }
          return res.items[0]?.id ?? null;
        });
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        setListError(extractErrorMessage(err, 'Failed to load incident queue.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingList(false);
      });
    return () => controller.abort();
  }, [refreshTick, reloadNonce, requestedId]);

  // Load selected incident details and trigger non-blocking Stage 1 Hindsight recall
  useEffect(() => {
    if (!selectedId) {
      return;
    }
    const controller = new AbortController();
    getIncidentDetail(selectedId, controller.signal)
      .then((res) => {
        setDetail(res);
        setDetailError(null);
        setSelectedRunId(res.investigations[0]?.id ?? null);
        setExpandedMemoryIdx(null);

        if (useMemory) {
          setPreRecallLoading(true);
          setPreRecallError(null);
          const recallQuery = `${res.title}. ${res.symptoms}`.slice(0, 480);
          void recallMemories({
            query: recallQuery,
            service_name: res.service_name,
            environment: res.environment,
          })
            .then((recallRes) => {
              if (!controller.signal.aborted) {
                setPreRecall(recallRes);
              }
            })
            .catch((recallErr: unknown) => {
              if (!controller.signal.aborted) {
                setPreRecall(null);
                setPreRecallError(
                  extractErrorMessage(
                    recallErr,
                    'Hindsight recall preview unavailable; Groq investigation remains available.'
                  )
                );
              }
            })
            .finally(() => {
              if (!controller.signal.aborted) {
                setPreRecallLoading(false);
              }
            });
        }
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        setDetailError(extractErrorMessage(err, 'Failed to load incident details.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoadingDetail(false);
      });
    return () => controller.abort();
  }, [selectedId, refreshTick, reloadNonce, useMemory]);

  const handleRefreshPreRecall = async () => {
    if (!detail) return;
    setPreRecallLoading(true);
    setPreRecallError(null);
    try {
      const recallRes = await recallMemories({
        query: `${detail.title}. ${detail.symptoms}`.slice(0, 480),
        service_name: detail.service_name,
        environment: detail.environment,
      });
      setPreRecall(recallRes);
    } catch (err) {
      setPreRecallError(
        extractErrorMessage(err, 'Failed to recall Hindsight memories.')
      );
    } finally {
      setPreRecallLoading(false);
    }
  };

  const runInvestigationForId = async (
    targetId: number,
    memoryFlag = useMemory
  ) => {
    setInvestigating(true);
    setInvestigateError(null);
    try {
      const response = await investigateIncident(targetId, {
        use_memory: memoryFlag,
      });
      setLiveMeta(response);
      setSelectedRunId(response.investigation.id);
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setInvestigateError(
        extractErrorMessage(
          err,
          'AI investigation failed. Check Groq configuration and backend status.'
        )
      );
    } finally {
      setInvestigating(false);
    }
  };

  const runComparisonForId = async (targetId: number) => {
    setComparing(true);
    setInvestigateError(null);
    setCompareResult(null);
    try {
      setCompareStep('Running baseline investigation with Memory: OFF...');
      const withoutMemory = await investigateIncident(targetId, {
        use_memory: false,
      });
      setCompareStep('Running investigation with Memory: ON (Hindsight recall)...');
      const withMemory = await investigateIncident(targetId, {
        use_memory: true,
      });
      setCompareResult({ withoutMemory, withMemory });
      setLiveMeta(withMemory);
      setSelectedRunId(withMemory.investigation.id);
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setInvestigateError(
        extractErrorMessage(
          err,
          'Memory comparison run failed. Verify Groq and rate-limit settings.'
        )
      );
    } finally {
      setComparing(false);
      setCompareStep(null);
    }
  };

  const handleCreateAndInvestigate = async (e: FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    setInvestigateError(null);

    if (title.trim().length < 3 || serviceName.trim().length < 2 || symptoms.trim().length < 5) {
      setCreateError(
        'Please provide a valid title (3+ chars), service name (2+ chars), and symptoms (5+ chars).'
      );
      return;
    }

    setCreating(true);
    try {
      const created = await createIncident({
        title: title.trim(),
        service_name: serviceName.trim(),
        environment,
        severity,
        category: category.trim() || 'application',
        symptoms: symptoms.trim(),
        error_logs: errorLogs.trim() || undefined,
      });
      setTitle('');
      setServiceName('');
      setSymptoms('');
      setErrorLogs('');
      setSelectedId(created.id);
      setSearchParams({ incidentId: String(created.id) });
      setMode('select');
      setLastResolveResult(null);
      setReloadNonce((n) => n + 1);
      setCreating(false);
      await runInvestigationForId(created.id);
    } catch (err) {
      setCreating(false);
      setCreateError(extractErrorMessage(err, 'Failed to create incident.'));
    }
  };

  const handleResolveSubmit = async (payload: ResolveIncidentPayload) => {
    if (!detail) return;
    setResolving(true);
    setResolveError(null);
    try {
      const res = await resolveIncident(detail.id, payload);
      setLastResolveResult(res);
      setResolutionModalOpen(false);
      setReloadNonce((n) => n + 1);
    } catch (err) {
      setResolveError(extractErrorMessage(err, 'Failed to confirm resolution.'));
    } finally {
      setResolving(false);
    }
  };

  const groqConfigured = Boolean(health?.integrations.groq.configured);
  const hindsightConfigured = Boolean(health?.integrations.hindsight.configured);
  const agentStatusLabel =
    groqConfigured && hindsightConfigured
      ? 'Active'
      : groqConfigured
        ? 'Ready'
        : 'Needs Configuration';

  const activeDetail = selectedId && detail?.id === selectedId ? detail : null;

  const activeInvestigation =
    activeDetail?.investigations.find((inv) => inv.id === selectedRunId) ??
    activeDetail?.investigations[0] ??
    null;

  const liveMetaForActive =
    liveMeta && activeInvestigation && liveMeta.investigation.id === activeInvestigation.id
      ? liveMeta
      : null;

  return (
    <div className="space-y-6">
      {/* Agent Identity & Live Capabilities Banner */}
      <div className="agent-card p-5 sm:p-6 border-cyan-500/30 bg-gradient-to-r from-[#0b152a]/95 via-[#0a1224]/95 to-[#10132c]/95">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex items-start gap-4">
            <div className="h-12 w-12 rounded-2xl bg-gradient-to-br from-cyan-500/25 to-blue-600/25 border border-cyan-400/40 flex items-center justify-center text-cyan-300 shrink-0">
              <Bot className="h-6 w-6" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2.5">
                <h2 className="text-lg font-bold text-white">
                  Incident Response Agent
                </h2>
                <span
                  className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${
                    agentStatusLabel === 'Active'
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'
                      : agentStatusLabel === 'Ready'
                        ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/40'
                  }`}
                >
                  <span className="h-1.5 w-1.5 rounded-full bg-current animate-pulse" />
                  {agentStatusLabel}
                </span>
              </div>
              <p className="text-xs sm:text-sm text-slate-300 mt-1">
                Model: <code className="text-cyan-300">{health?.integrations.groq.model ?? 'unavailable'}</code>{' '}
                · Memory Bank:{' '}
                <code className="text-purple-300">
                  {health?.integrations.hindsight.bank_id ?? 'incidentmind-incidents'}
                </code>
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              to="/why-memory"
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-medium bg-slate-900/90 hover:bg-slate-800 text-slate-200 border border-slate-700"
            >
              <Lightbulb className="h-3.5 w-3.5 text-amber-300" />
              Why Memory Matters
            </Link>
            <button
              type="button"
              onClick={() => setMode('select')}
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold border transition-colors cursor-pointer ${
                mode === 'select'
                  ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/45'
                  : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
              }`}
            >
              Select Incident
            </button>
            <button
              type="button"
              onClick={() => setMode('create')}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border transition-colors cursor-pointer ${
                mode === 'create'
                  ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/45'
                  : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
              }`}
            >
              <PlusCircle className="h-3.5 w-3.5" />
              New Incident &amp; Logs
            </button>
          </div>
        </div>
      </div>

      {/* Mode A: Submit New Incident & Logs Directly to Agent */}
      {mode === 'create' && (
        <form
          onSubmit={(e) => void handleCreateAndInvestigate(e)}
          className="agent-card p-6 space-y-5"
        >
          <div>
            <h3 className="text-base font-semibold text-white">
              Submit Incident &amp; Logs to Agent
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Creates a tracked incident in SQLite, redacts secrets, queries Hindsight
              memory, and immediately invokes Groq analysis.
            </p>
          </div>

          {createError && <ErrorBanner title="Submission error" message={createError} />}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="md:col-span-2">
              <label
                htmlFor="agent-title"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Incident Title *
              </label>
              <input
                id="agent-title"
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Payment service database connection pool exhausted"
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>

            <div>
              <label
                htmlFor="agent-service"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Service Name *
              </label>
              <input
                id="agent-service"
                type="text"
                required
                value={serviceName}
                onChange={(e) => setServiceName(e.target.value)}
                placeholder="e.g., payment-service"
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <div>
                <label
                  htmlFor="agent-env"
                  className="block text-xs font-medium text-slate-300 mb-1.5"
                >
                  Environment
                </label>
                <select
                  id="agent-env"
                  value={environment}
                  onChange={(e) => setEnvironment(e.target.value as Environment)}
                  className="w-full px-2.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white focus:outline-none focus:border-cyan-500"
                >
                  <option value="production">Production</option>
                  <option value="staging">Staging</option>
                  <option value="development">Dev</option>
                  <option value="qa">QA</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="agent-sev"
                  className="block text-xs font-medium text-slate-300 mb-1.5"
                >
                  Severity
                </label>
                <select
                  id="agent-sev"
                  value={severity}
                  onChange={(e) => setSeverity(e.target.value as Severity)}
                  className="w-full px-2.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white focus:outline-none focus:border-cyan-500"
                >
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="agent-cat"
                  className="block text-xs font-medium text-slate-300 mb-1.5"
                >
                  Category
                </label>
                <select
                  id="agent-cat"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full px-2.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white focus:outline-none focus:border-cyan-500"
                >
                  <option value="database">Database</option>
                  <option value="application">Application</option>
                  <option value="networking">Networking</option>
                  <option value="compute">Compute</option>
                  <option value="cache">Cache</option>
                  <option value="deployment">Deployment</option>
                  <option value="memory">Memory</option>
                </select>
              </div>
            </div>

            <div>
              <label
                htmlFor="agent-symptoms"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Observed Symptoms *
              </label>
              <textarea
                id="agent-symptoms"
                rows={4}
                required
                value={symptoms}
                onChange={(e) => setSymptoms(e.target.value)}
                placeholder="Describe impact, timeouts, latency spikes, or failed endpoints..."
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>

            <div>
              <label
                htmlFor="agent-logs"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Error Logs / Stack Trace
              </label>
              <textarea
                id="agent-logs"
                rows={4}
                value={errorLogs}
                onChange={(e) => setErrorLogs(e.target.value)}
                placeholder="Paste stack traces or error output (secrets are automatically redacted)..."
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 font-mono text-xs text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-800">
            <button
              type="button"
              onClick={() => setMode('select')}
              className="px-4 py-2 rounded-xl text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={creating || investigating}
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-slate-950 disabled:opacity-50 cursor-pointer"
            >
              {creating ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Creating Incident...
                </>
              ) : (
                <>
                  <Send className="h-4 w-4" />
                  Submit &amp; Investigate with AI
                </>
              )}
            </button>
          </div>
        </form>
      )}

      {/* Mode B: Select Incident & Active Telemetry */}
      {mode === 'select' && (
        <div className="agent-card p-5 space-y-4">
          {listError && <ErrorBanner title="Failed to load incidents" message={listError} />}

          <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
            <div className="flex-1">
              <label
                htmlFor="agent-incident-select"
                className="block text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5"
              >
                Active Incident Context
              </label>
              {loadingList ? (
                <p className="text-xs text-slate-400">Loading incident queue...</p>
              ) : incidents.length === 0 ? (
                <p className="text-xs text-slate-400">
                  No incidents in database yet. Click{' '}
                  <button
                    type="button"
                    onClick={() => setMode('create')}
                    className="text-cyan-300 underline cursor-pointer"
                  >
                    New Incident &amp; Logs
                  </button>{' '}
                  to submit one.
                </p>
              ) : (
                <select
                  id="agent-incident-select"
                  value={selectedId ?? ''}
                  onChange={(e) => {
                    const next = Number(e.target.value);
                    setLoadingDetail(true);
                    setSelectedId(next);
                    setSearchParams({ incidentId: String(next) });
                    setInvestigateError(null);
                    setLastResolveResult(null);
                  }}
                  className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-cyan-500"
                >
                  {incidents.map((inc) => (
                    <option key={inc.id} value={inc.id}>
                      {inc.incident_key} — [{inc.severity.toUpperCase()} · {inc.status}] {inc.title} ({inc.service_name})
                    </option>
                  ))}
                </select>
              )}
            </div>

            {detail && (
              <div className="flex flex-wrap items-center gap-2.5 pt-2 md:pt-5 shrink-0">
                <button
                  type="button"
                  role="switch"
                  aria-checked={useMemory}
                  disabled={investigating || comparing}
                  onClick={() => setUseMemory((prev) => !prev)}
                  className={`inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-xs sm:text-sm font-semibold border transition-colors cursor-pointer disabled:opacity-50 ${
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
                  disabled={investigating || comparing}
                  onClick={() => void runInvestigationForId(detail.id)}
                  className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-slate-950 shadow-lg shadow-cyan-950/40 disabled:opacity-50 cursor-pointer"
                >
                  {investigating ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Analyzing...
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
                  disabled={investigating || comparing}
                  onClick={() => void runComparisonForId(detail.id)}
                  className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-sm font-semibold bg-slate-800 hover:bg-slate-700 text-cyan-200 border border-cyan-500/35 disabled:opacity-50 cursor-pointer"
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
                  onClick={() => {
                    setResolveError(null);
                    setResolutionModalOpen(true);
                  }}
                  className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer"
                >
                  <ShieldCheck className="h-4 w-4" />
                  Confirm Resolution
                </button>
              </div>
            )}
          </div>

          {loadingDetail && !detail && <LoadingState message="Loading incident context..." />}
          {detailError && <ErrorBanner title="Could not load incident" message={detailError} />}

          {detail && (
            <div className="pt-3 border-t border-slate-800/80 space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs font-semibold px-2.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                  {detail.incident_key}
                </span>
                <SeverityBadge severity={detail.severity} />
                <StatusBadge status={detail.status} />
                <span className="text-xs px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
                  {detail.service_name}
                </span>
                <span className="text-xs px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400 capitalize">
                  {detail.environment} · {detail.category}
                </span>
                <span className="text-xs text-slate-500 inline-flex items-center gap-1 ml-auto">
                  <Clock className="h-3 w-3" />
                  {formatDateTime(detail.created_at)}
                </span>
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
                    Supplied Symptoms
                  </p>
                  <p className="text-xs sm:text-sm text-slate-200 leading-relaxed">
                    {detail.symptoms}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1 flex items-center gap-1.5">
                    <Terminal className="h-3.5 w-3.5" />
                    Error Telemetry
                  </p>
                  {detail.error_logs ? (
                    <pre className="text-xs font-mono text-slate-300 whitespace-pre-wrap overflow-x-auto">
                      {detail.error_logs}
                    </pre>
                  ) : (
                    <p className="text-xs text-slate-500 italic">No error logs attached.</p>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Animated Agent Pipeline Status During Investigation */}
      {investigating && (
        <div className="agent-card p-6 border-cyan-500/40 bg-cyan-500/5 space-y-4">
          <div className="flex items-center gap-3">
            <Loader2 className="h-6 w-6 text-cyan-400 animate-spin shrink-0" />
            <div>
              <p className="text-sm font-semibold text-cyan-100">
                Incident Response Agent is investigating...
              </p>
              <p className="text-xs text-cyan-200/80">
                Running live pipeline across Hindsight Cloud and Groq inference
              </p>
            </div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div className="rounded-xl border border-cyan-500/30 bg-slate-950/70 p-3 flex items-center gap-2 text-cyan-200">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              <span>1. Redacting secrets &amp; tokens</span>
            </div>
            <div className="rounded-xl border border-purple-500/30 bg-slate-950/70 p-3 flex items-center gap-2 text-purple-200">
              <Brain className="h-4 w-4 text-purple-400 animate-pulse" />
              <span>2. Recalling Hindsight memories</span>
            </div>
            <div className="rounded-xl border border-blue-500/30 bg-slate-950/70 p-3 flex items-center gap-2 text-blue-200">
              <Cpu className="h-4 w-4 text-blue-400 animate-pulse" />
              <span>3. Synthesizing Groq hypotheses</span>
            </div>
          </div>
        </div>
      )}

      {investigateError && (
        <ErrorBanner
          title="Agent Investigation Failed"
          message={investigateError}
          onRetry={detail ? () => void runInvestigationForId(detail.id) : undefined}
        />
      )}

      {detail?.proactive_pattern && (
        <ProactivePatternBanner pattern={detail.proactive_pattern} />
      )}

      {/* Stage 1: Pre-Investigation Memory Recall (explicitly separated from AI hypotheses) */}
      {detail && (
        <section
          aria-label="Stage 1 Hindsight Memory Recall"
          className="agent-card p-5 border-purple-500/35 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex flex-wrap items-center gap-2">
              <Brain className="h-4 w-4 text-purple-400" />
              <h3 className="text-sm font-semibold text-white">
                Stage 1: Historical Memory Recall (Hindsight Cloud)
              </h3>
              {!useMemory ? (
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-800 text-slate-300 border border-slate-700">
                  Skipped (Memory: OFF)
                </span>
              ) : preRecallLoading ? (
                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] bg-purple-500/15 text-purple-200 border border-purple-500/30">
                  <Loader2 className="h-3 w-3 animate-spin" />
                  Querying Hindsight...
                </span>
              ) : preRecall?.hindsight_status === 'used' ? (
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">
                  {preRecall.count} memor{preRecall.count === 1 ? 'y' : 'ies'} retrieved
                </span>
              ) : (
                <span className="px-2.5 py-0.5 rounded-full text-[11px] bg-amber-500/15 text-amber-300 border border-amber-500/30">
                  Non-blocking degraded mode
                </span>
              )}
            </div>

            {useMemory && (
              <button
                type="button"
                disabled={preRecallLoading}
                onClick={() => void handleRefreshPreRecall()}
                className="text-xs px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-purple-300 border border-slate-700 cursor-pointer disabled:opacity-50"
              >
                Refresh Recall
              </button>
            )}
          </div>

          {!useMemory ? (
            <p className="text-xs text-slate-400">
              Memory toggle is currently <strong>OFF</strong>. Turn Memory ON to inspect
              relevant historical fixes prior to Groq analysis.
            </p>
          ) : preRecallLoading && !preRecall ? (
            <p className="text-xs text-slate-400 flex items-center gap-2">
              <Loader2 className="h-3.5 w-3.5 animate-spin text-purple-400" />
              Retrieving past verified resolutions matching {detail.service_name} (
              {detail.environment})...
            </p>
          ) : preRecallError ? (
            <p className="text-xs text-amber-200/90">{preRecallError}</p>
          ) : preRecall && preRecall.hindsight_status !== 'used' ? (
            <p className="text-xs text-amber-200/90">
              Hindsight Cloud unavailable (
              {preRecall.error || 'connectivity issue'}). You can still run{' '}
              <strong>Investigate with AI</strong>; Groq analysis runs cleanly without
              recalled context.
            </p>
          ) : preRecall && preRecall.memories.length === 0 ? (
            <p className="text-xs text-slate-400">
              0 relevant historical memories matched in Hindsight bank{' '}
              <code className="text-slate-300">{preRecall.bank_id}</code>. Groq will
              analyze current incident telemetry without historical priors.
            </p>
          ) : preRecall ? (
            <div className="space-y-2.5">
              {preRecall.memories.slice(0, 4).map((mem, idx) => {
                const exp = mem.explainability;
                const isExpanded = expandedMemoryIdx === idx;
                return (
                  <div
                    key={mem.id ?? `pre-mem-${idx}`}
                    className="rounded-xl border border-slate-800 bg-slate-950/75 p-3.5 space-y-2 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        {exp?.source_incident_key &&
                          (exp.source_incident_id ? (
                            <Link
                              to={`/incidents/${exp.source_incident_id}`}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-mono hover:bg-cyan-500/25"
                            >
                              <Link2 className="h-3 w-3" />
                              {exp.source_incident_key}
                            </Link>
                          ) : (
                            <span className="font-mono text-cyan-300">
                              {exp.source_incident_key}
                            </span>
                          ))}
                        {exp?.verification_status === 'engineer_verified' ? (
                          <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                            Engineer-Verified Fix
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded-full bg-purple-500/15 text-purple-300 border border-purple-500/30">
                            Historical Context
                          </span>
                        )}
                        {typeof exp?.relevance_score === 'number' && (
                          <span className="font-mono text-slate-300">
                            Hindsight score: {(exp.relevance_score * 100).toFixed(0)}%
                          </span>
                        )}
                        {exp?.ranking && (
                          <span className="px-2 py-0.5 rounded bg-purple-500/15 text-purple-200 border border-purple-500/30 font-mono capitalize">
                            Rank #{exp.ranking.rank_position ?? idx + 1} ({exp.ranking.ranking_tier})
                          </span>
                        )}
                      </div>

                      <button
                        type="button"
                        onClick={() =>
                          setExpandedMemoryIdx(isExpanded ? null : idx)
                        }
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-slate-900 hover:bg-slate-800 text-slate-300 border border-slate-700 cursor-pointer"
                      >
                        {isExpanded ? (
                          <>
                            Hide Details
                            <ChevronUp className="h-3 w-3" />
                          </>
                        ) : (
                          <>
                            Inspect Details
                            <ChevronDown className="h-3 w-3" />
                          </>
                        )}
                      </button>
                    </div>

                    <p className="text-slate-200 leading-relaxed">
                      <strong>Historical Root Cause:</strong>{' '}
                      {exp?.historical_root_cause || mem.text}
                    </p>

                    {isExpanded && (
                      <div className="pt-2 border-t border-slate-800/80 space-y-2">
                        {exp?.verified_resolution && (
                          <p className="text-emerald-200/90 leading-relaxed">
                            <strong>Verified Resolution Applied:</strong>{' '}
                            {exp.verified_resolution}
                          </p>
                        )}
                        {exp?.ranking?.ranking_factors &&
                          exp.ranking.ranking_factors.length > 0 && (
                            <div>
                              <span className="text-purple-300 font-semibold">
                                Why ranked #{exp.ranking.rank_position ?? idx + 1}:
                              </span>{' '}
                              <span className="text-purple-200/85">
                                {exp.ranking.ranking_factors.join(' · ')}
                              </span>
                            </div>
                          )}
                        {exp?.match_reasons && exp.match_reasons.length > 0 && (
                          <div>
                            <span className="text-slate-400 font-semibold">
                              Why it matched:
                            </span>{' '}
                            <span className="text-slate-300">
                              {exp.match_reasons.join(' · ')}
                            </span>
                          </div>
                        )}
                        <pre className="whitespace-pre-wrap font-mono text-[11px] text-slate-400 bg-slate-900/70 p-2.5 rounded-lg border border-slate-800">
                          {mem.text}
                        </pre>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          ) : null}
        </section>
      )}

      {comparing && compareStep && (
        <div className="agent-card p-5 border-cyan-500/40 flex items-center gap-3 text-sm text-cyan-200">
          <Loader2 className="h-5 w-5 text-cyan-400 animate-spin shrink-0" />
          <div>
            <p className="font-semibold">Side-by-Side Memory Comparison Running</p>
            <p className="text-xs text-slate-400 mt-0.5">{compareStep}</p>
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

      {/* Verification Sync Banner */}
      {lastResolveResult && (
        <div className="agent-card p-5 border-emerald-500/35 space-y-3">
          <h3 className="text-sm font-semibold text-white">
            Engineer Verification &amp; Memory Retention Status
          </h3>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3.5 flex items-start gap-3 text-xs">
              <Database className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
              <div>
                <p className="font-semibold text-emerald-200">
                  Confirmed Fix Saved in Database
                </p>
                <p className="text-emerald-200/80 mt-0.5">
                  {lastResolveResult.incident.incident_key} marked resolved (Resolution #
                  {lastResolveResult.resolution.id}).
                </p>
              </div>
            </div>
            {lastResolveResult.memory_sync.stored_in_hindsight ? (
              <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3.5 flex items-start gap-3 text-xs">
                <Brain className="h-4 w-4 text-emerald-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-emerald-200">
                    Hindsight Memory:{' '}
                    {lastResolveResult.memory_sync.status === 'already_synced'
                      ? 'Already Retained'
                      : 'Retained'}
                  </p>
                  <p className="text-emerald-200/80 mt-0.5">
                    Verified resolution stored for future incident recall.
                  </p>
                </div>
              </div>
            ) : (
              <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3.5 flex items-start gap-3 text-xs">
                <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold text-amber-200">
                    Hindsight Retention Failed (DB Resolution Preserved)
                  </p>
                  <p className="text-amber-200/85 mt-0.5">
                    {lastResolveResult.memory_sync.error}
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Stage 2: Newly Generated AI Hypotheses (explicitly separated from Stage 1 Memory) */}
      {detail && activeInvestigation ? (
        <div className="space-y-4">
          <div className="flex items-center gap-2 px-1">
            <Sparkles className="h-4 w-4 text-cyan-400" />
            <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
              Stage 2: Newly Generated AI Hypotheses &amp; Advisory Plan (Groq)
            </h3>
          </div>
          {detail.investigations.length > 1 && (
            <div className="agent-card px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
              <span className="text-slate-400">
                Agent Investigation Runs ({detail.investigations.length})
              </span>
              <div className="flex flex-wrap gap-2">
                {detail.investigations.map((inv, idx) => (
                  <button
                    key={inv.id}
                    type="button"
                    onClick={() => setSelectedRunId(inv.id)}
                    className={`px-2.5 py-1 rounded-lg border cursor-pointer ${
                      inv.id === activeInvestigation.id
                        ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/40'
                        : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
                    }`}
                  >
                    Run #{detail.investigations.length - idx} ·{' '}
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
            incidentId={detail.id}
            resolutions={detail.resolutions}
            onFeedbackSaved={() => setReloadNonce((n) => n + 1)}
            onOpenResolveWithRootCause={(rcText) => {
              setResolveError(null);
              setResolveInitialRootCause(rcText);
              setResolutionModalOpen(true);
            }}
          />
        </div>
      ) : (
        detail &&
        !investigating && (
          <div className="agent-card border-dashed p-10 text-center space-y-3">
            <Sparkles className="h-8 w-8 text-cyan-400 mx-auto" />
            <h3 className="text-sm font-semibold text-white">
              Ready to Investigate {detail.incident_key}
            </h3>
            <p className="text-xs text-slate-400 max-w-lg mx-auto">
              Click <strong>Investigate with AI</strong> to retrieve matching Hindsight
              Cloud memories and generate ranked root-cause hypotheses with Groq.
            </p>
          </div>
        )
      )}

      {/* Agent Execution Observability Timeline */}
      {detail && (
        <AgentActivityTimeline
          incidentId={detail.id}
          isLive={investigating || comparing}
          refreshTrigger={
            reloadNonce +
            detail.investigations.length * 10 +
            detail.resolutions.length
          }
        />
      )}

      {/* Engineer-Confirmed Resolutions (explicitly separated from AI suggestions) */}
      {detail && detail.resolutions.length > 0 && (
        <section className="agent-card p-5 border-emerald-500/30 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-white">
                Engineer-Confirmed Resolutions (Verified Ground Truth)
              </h3>
            </div>
            <span className="text-xs text-emerald-300">
              {detail.resolutions.length} verified
            </span>
          </div>

          <div className="space-y-3">
            {detail.resolutions.map((res) => (
              <div
                key={res.id}
                className="rounded-xl border border-emerald-500/25 bg-slate-950/70 p-4 space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-slate-400">
                    Verified by <strong className="text-slate-100">{res.verified_by}</strong>{' '}
                    · {formatDateTime(res.created_at)}
                  </span>
                  <span
                    className={`px-2.5 py-0.5 rounded-full font-medium border ${
                      res.stored_in_hindsight
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                    }`}
                  >
                    {res.stored_in_hindsight
                      ? 'Retained in Hindsight'
                      : 'DB Saved (Sync Pending)'}
                  </span>
                </div>
                <p className="text-slate-200">
                  <strong className="text-white">Confirmed Root Cause:</strong>{' '}
                  {res.confirmed_root_cause}
                </p>
                <p className="text-slate-200">
                  <strong className="text-white">Verified Fix Applied:</strong>{' '}
                  {res.fix_applied}
                </p>
                {res.prevention_notes && (
                  <p className="text-slate-300">
                    <strong className="text-white">Prevention Notes:</strong>{' '}
                    {res.prevention_notes}
                  </p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {detail && resolutionModalOpen && (
        <ResolutionModal
          isOpen={resolutionModalOpen}
          incidentKey={detail.incident_key}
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
