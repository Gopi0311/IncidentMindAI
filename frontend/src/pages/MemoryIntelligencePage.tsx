import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  BookCheck,
  Brain,
  CheckCircle2,
  Database,
  GitBranch,
  Layers,
  Link2,
  Loader2,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { getMemoryIntelligence, recallMemories } from '../api/client';
import { ErrorBanner, LoadingState, SeverityBadge } from '../components/ui/Badges';
import type {
  HealthResponse,
  MemoryIntelligenceResponse,
  MemoryRecallResponse,
} from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

type IntelligenceTab = 'recall' | 'root-causes' | 'resolutions' | 'runbooks';

export function MemoryIntelligencePage({
  health,
  refreshTick,
}: {
  health: HealthResponse | null;
  refreshTick: number;
}) {
  const [activeTab, setActiveTab] = useState<IntelligenceTab>('recall');

  // Overview state (/api/memory/intelligence)
  const [intelligence, setIntelligence] =
    useState<MemoryIntelligenceResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  // Natural-language Hindsight search state (/api/memory/recall)
  const [query, setQuery] = useState('');
  const [serviceFilter, setServiceFilter] = useState('');
  const [environmentFilter, setEnvironmentFilter] = useState('');
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [recallResult, setRecallResult] = useState<MemoryRecallResponse | null>(
    null
  );

  useEffect(() => {
    const controller = new AbortController();

    getMemoryIntelligence(controller.signal)
      .then((data) => {
        setIntelligence(data);
        setOverviewError(null);
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') {
          return;
        }
        setOverviewError(
          extractErrorMessage(
            err,
            'Failed to load Memory Intelligence overview from backend.'
          )
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoadingOverview(false);
        }
      });

    return () => controller.abort();
  }, [refreshTick]);

  async function handleRecallSubmit(e: FormEvent) {
    e.preventDefault();
    const trimmed = query.trim();
    if (trimmed.length < 3) {
      setSearchError('Enter at least 3 characters to search historical memories.');
      return;
    }

    setSearching(true);
    setSearchError(null);
    try {
      const response = await recallMemories({
        query: trimmed,
        service_name: serviceFilter.trim() || undefined,
        environment: environmentFilter.trim() || undefined,
      });
      setRecallResult(response);
      setActiveTab('recall');
    } catch (err: unknown) {
      setRecallResult(null);
      setSearchError(
        extractErrorMessage(err, 'Failed to query Hindsight Cloud memory recall.')
      );
    } finally {
      setSearching(false);
    }
  }

  const hindsightConfigured =
    intelligence?.metrics.hindsight_configured ??
    health?.integrations.hindsight.configured ??
    false;

  const bankId =
    intelligence?.metrics.hindsight_bank_id ??
    health?.integrations.hindsight.bank_id ??
    'incidentmind-incidents';

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="rounded-xl border border-cyan-500/20 bg-gradient-to-br from-slate-900/90 via-slate-900/80 to-cyan-950/30 p-5 shadow-lg">
        <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
          <div className="space-y-1.5">
            <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full bg-cyan-500/10 border border-cyan-500/30 text-cyan-300 text-xs font-medium">
              <Brain className="w-3.5 h-3.5" />
              Memory Intelligence Engine
            </div>
            <h2 className="text-lg font-semibold text-white">
              Verified Incident Memory, Root-Cause Patterns & Runbook Intelligence
            </h2>
            <p className="text-xs text-slate-400 max-w-3xl leading-relaxed">
              Query Hindsight Cloud with natural language, trace recurring confirmed root
              causes, compare verified fixes, and review advisory runbooks linked directly
              to past incidents. Unverified AI hypotheses are strictly separated and never
              retained in long-term memory.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border font-medium ${
                hindsightConfigured
                  ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                  : 'bg-amber-500/10 border-amber-500/30 text-amber-300'
              }`}
            >
              <Database className="w-3.5 h-3.5" />
              Hindsight Bank: <span className="font-mono">{bankId}</span>
            </span>
          </div>
        </div>
      </div>

      {/* Natural Language Similar Incident Search */}
      <section className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Search className="w-4 h-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-slate-100">
              Similar Incident Recall (Hindsight Cloud Semantic Search)
            </h3>
          </div>
          <span className="text-[11px] text-slate-400">
            Searches only retained Hindsight memories (never fabricated)
          </span>
        </div>

        <form onSubmit={handleRecallSubmit} className="space-y-3">
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <div className="md:col-span-6">
              <label
                htmlFor="memory-query"
                className="block text-[11px] font-medium text-slate-400 mb-1"
              >
                Describe symptoms, error pattern, or outage context
              </label>
              <input
                id="memory-query"
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="e.g. connection pool exhausted in payment-service under high traffic"
                className="w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div className="md:col-span-3">
              <label
                htmlFor="memory-service"
                className="block text-[11px] font-medium text-slate-400 mb-1"
              >
                Service filter (optional)
              </label>
              <input
                id="memory-service"
                type="text"
                value={serviceFilter}
                onChange={(e) => setServiceFilter(e.target.value)}
                placeholder="e.g. payment-service"
                className="w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div className="md:col-span-3">
              <label
                htmlFor="memory-env"
                className="block text-[11px] font-medium text-slate-400 mb-1"
              >
                Environment (optional)
              </label>
              <select
                id="memory-env"
                value={environmentFilter}
                onChange={(e) => setEnvironmentFilter(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950/90 px-3 py-2 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
              >
                <option value="">All environments</option>
                <option value="production">production</option>
                <option value="staging">staging</option>
                <option value="development">development</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
              <span>Quick examples:</span>
              <button
                type="button"
                onClick={() => setQuery('database connection pool exhausted timeout')}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 transition-colors"
              >
                DB pool exhaustion
              </button>
              <button
                type="button"
                onClick={() => setQuery('HTTP 502 bad gateway upstream timeout')}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 transition-colors"
              >
                502 Bad Gateway
              </button>
              <button
                type="button"
                onClick={() => setQuery('Redis cache timeout latency spike')}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 transition-colors"
              >
                Redis timeout
              </button>
            </div>

            <button
              type="submit"
              disabled={searching}
              className="inline-flex items-center gap-2 rounded-lg bg-cyan-600 hover:bg-cyan-500 disabled:opacity-60 px-4 py-2 text-xs font-semibold text-white transition-colors"
            >
              {searching ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Searching Hindsight...
                </>
              ) : (
                <>
                  <Search className="w-3.5 h-3.5" />
                  Search Historical Memory
                </>
              )}
            </button>
          </div>
        </form>

        {searchError && <ErrorBanner message={searchError} />}
      </section>

      {/* Metrics Summary */}
      {loadingOverview ? (
        <LoadingState message="Analyzing verified incident memory intelligence..." />
      ) : overviewError ? (
        <ErrorBanner message={overviewError} />
      ) : intelligence ? (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Engineer-Verified Resolutions</span>
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
              </div>
              <p className="mt-2 text-2xl font-bold text-white">
                {intelligence.metrics.total_verified_resolutions}
              </p>
              <p className="mt-1 text-[11px] text-slate-400">
                {intelligence.metrics.unique_root_cause_patterns} unique root-cause
                patterns
              </p>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Hindsight Sync Status</span>
                <Database className="w-4 h-4 text-cyan-400" />
              </div>
              <p className="mt-2 text-2xl font-bold text-emerald-300">
                {intelligence.metrics.synced_to_hindsight} synced
              </p>
              <p className="mt-1 text-[11px] text-slate-400">
                {intelligence.metrics.pending_or_failed_sync} pending / failed sync
              </p>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Memory-Assisted Investigations</span>
                <Sparkles className="w-4 h-4 text-blue-400" />
              </div>
              <p className="mt-2 text-2xl font-bold text-white">
                {intelligence.metrics.investigations_with_hindsight} /{' '}
                {intelligence.metrics.total_investigations}
              </p>
              <p className="mt-1 text-[11px] text-slate-400">
                AI investigations that recalled Hindsight context
              </p>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>Unverified AI Hypotheses</span>
                <ShieldAlert className="w-4 h-4 text-amber-400" />
              </div>
              <p className="mt-2 text-2xl font-bold text-amber-300">
                {intelligence.metrics.unverified_ai_hypotheses_count}
              </p>
              <p className="mt-1 text-[11px] text-slate-400">
                Isolated from historical facts & never retained in Hindsight
              </p>
            </div>
          </div>

          {/* Fact vs AI Distinction Notice */}
          <div className="rounded-xl border border-amber-500/25 bg-amber-500/5 px-4 py-3 flex items-start gap-3 text-xs text-amber-200/90">
            <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
            <p className="leading-relaxed">{intelligence.distinction_notice}</p>
          </div>

          {/* Navigation Tabs */}
          <div className="flex flex-wrap gap-2 border-b border-slate-800 pb-3">
            <button
              type="button"
              onClick={() => setActiveTab('recall')}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium transition-colors ${
                activeTab === 'recall'
                  ? 'bg-cyan-500/15 text-cyan-300 border border-cyan-500/30'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border border-transparent'
              }`}
            >
              <Search className="w-3.5 h-3.5" />
              Similar Incident Recall
              {recallResult ? ` (${recallResult.count})` : ''}
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('root-causes')}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium transition-colors ${
                activeTab === 'root-causes'
                  ? 'bg-cyan-500/15 text-cyan-300 border border-cyan-500/30'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border border-transparent'
              }`}
            >
              <GitBranch className="w-3.5 h-3.5" />
              Root Cause Intelligence ({intelligence.root_cause_groups.length})
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('resolutions')}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium transition-colors ${
                activeTab === 'resolutions'
                  ? 'bg-cyan-500/15 text-cyan-300 border border-cyan-500/30'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border border-transparent'
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              Resolution Intelligence ({intelligence.verified_resolutions.length})
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('runbooks')}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium transition-colors ${
                activeTab === 'runbooks'
                  ? 'bg-cyan-500/15 text-cyan-300 border border-cyan-500/30'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border border-transparent'
              }`}
            >
              <BookCheck className="w-3.5 h-3.5" />
              Runbook Intelligence ({intelligence.runbook_intelligence.length})
            </button>
          </div>

          {/* Tab 1: Similar Incident Recall Results */}
          {activeTab === 'recall' && (
            <div className="space-y-4">
              {!recallResult ? (
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center space-y-2">
                  <Brain className="w-8 h-8 text-cyan-400/70 mx-auto" />
                  <h4 className="text-sm font-semibold text-slate-200">
                    Run a Natural-Language Memory Query
                  </h4>
                  <p className="text-xs text-slate-400 max-w-lg mx-auto">
                    Enter symptoms, error patterns, or service names above to search
                    Hindsight Cloud for matching verified incident memories, relevance
                    metrics, and explainability details.
                  </p>
                </div>
              ) : recallResult.hindsight_status !== 'used' ? (
                <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-5 space-y-2">
                  <div className="flex items-center gap-2 text-sm font-semibold text-amber-300">
                    <XCircle className="w-4 h-4" />
                    Hindsight Cloud Memory Unavailable
                  </div>
                  <p className="text-xs text-amber-200/90">
                    {recallResult.error ||
                      'Hindsight Cloud could not be reached. No historical memories were fabricated.'}
                  </p>
                </div>
              ) : recallResult.memories.length === 0 ? (
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center space-y-2">
                  <Search className="w-7 h-7 text-slate-500 mx-auto" />
                  <h4 className="text-sm font-semibold text-slate-200">
                    No Matching Historical Memories Found
                  </h4>
                  <p className="text-xs text-slate-400 max-w-lg mx-auto">
                    Hindsight Cloud searched bank{' '}
                    <span className="font-mono text-slate-300">
                      {recallResult.bank_id}
                    </span>{' '}
                    ({recallResult.latency_ms} ms) and returned 0 matching memories for
                    &ldquo;{recallResult.query}&rdquo;.
                  </p>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
                    <span>
                      Returned{' '}
                      <strong className="text-slate-200">{recallResult.count}</strong>{' '}
                      memory match{recallResult.count === 1 ? '' : 'es'} from bank{' '}
                      <span className="font-mono text-slate-300">
                        {recallResult.bank_id}
                      </span>
                    </span>
                    <span className="font-mono">
                      Latency: {recallResult.latency_ms} ms
                    </span>
                  </div>

                  {recallResult.memories.map((mem, idx) => {
                    const exp = mem.explainability;
                    return (
                      <div
                        key={mem.id ?? `recall-${idx}`}
                        className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex flex-wrap items-center gap-2">
                            {exp?.verification_status === 'engineer_verified' ? (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-medium">
                                <CheckCircle2 className="w-3.5 h-3.5" />
                                Engineer-Verified Resolution
                              </span>
                            ) : (
                              <span className="px-2.5 py-0.5 rounded-full bg-purple-500/15 text-purple-300 border border-purple-500/30">
                                Historical Memory Context
                              </span>
                            )}

                            {exp?.source_incident_key &&
                              (exp.source_incident_id ? (
                                <Link
                                  to={`/incidents/${exp.source_incident_id}`}
                                  className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-cyan-500/10 text-cyan-300 border border-cyan-500/30 font-mono hover:bg-cyan-500/20"
                                >
                                  <Link2 className="w-3 h-3" />
                                  {exp.source_incident_key}
                                </Link>
                              ) : (
                                <span className="px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300 font-mono">
                                  {exp.source_incident_key}
                                </span>
                              ))}

                            {exp?.service_name && (
                              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                                {exp.service_name}
                                {exp.environment ? ` (${exp.environment})` : ''}
                              </span>
                            )}
                          </div>

                          <div className="flex items-center gap-2 font-mono text-[11px] text-slate-400">
                            {typeof exp?.relevance_score === 'number' ? (
                              <span className="px-2 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/20">
                                Relevance: {(exp.relevance_score * 100).toFixed(0)}%
                              </span>
                            ) : (
                              <span className="text-slate-500">
                                Semantic recall match
                              </span>
                            )}
                          </div>
                        </div>

                        {exp && (
                          <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 rounded-lg border border-slate-800 bg-slate-950/60 p-4 text-xs">
                            <div className="space-y-1.5">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                                Why It Matches
                              </p>
                              <ul className="space-y-1 text-slate-300 list-disc list-inside">
                                {exp.match_reasons.map((reason, rIdx) => (
                                  <li key={rIdx}>{reason}</li>
                                ))}
                              </ul>
                            </div>

                            <div className="space-y-1.5">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                                Historical Root Cause
                              </p>
                              <p className="text-slate-200 leading-relaxed">
                                {exp.historical_root_cause ||
                                  'No structured root cause recorded in this memory snippet.'}
                              </p>
                            </div>

                            <div className="space-y-1.5">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                                Verified Resolution
                              </p>
                              <p className="text-emerald-200/90 leading-relaxed">
                                {exp.verified_resolution ||
                                  'No verified fix text recorded in this memory snippet.'}
                              </p>
                              {exp.verified_by && (
                                <p className="text-[11px] text-slate-400">
                                  Verified by: {exp.verified_by}
                                </p>
                              )}
                            </div>
                          </div>
                        )}

                        <pre className="whitespace-pre-wrap font-sans text-xs text-slate-300 bg-slate-950/40 rounded-lg p-3 border border-slate-800/70 leading-relaxed">
                          {mem.text}
                        </pre>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          {/* Tab 2: Root Cause Intelligence */}
          {activeTab === 'root-causes' && (
            <div className="space-y-4">
              {intelligence.root_cause_groups.length === 0 ? (
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-xs text-slate-400">
                  No engineer-verified resolutions exist yet. Confirm an incident
                  resolution first to build recurring root-cause intelligence.
                </div>
              ) : (
                intelligence.root_cause_groups.map((group) => (
                  <div
                    key={group.group_id}
                    className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[11px] font-medium">
                            <ShieldCheck className="w-3 h-3" />
                            Historical Fact (Engineer-Verified)
                          </span>
                          <span className="px-2.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 text-[11px] font-semibold">
                            {group.recurrence_count} occurrence
                            {group.recurrence_count === 1 ? '' : 's'}
                          </span>
                          <span className="px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-300 text-[11px]">
                            {group.synced_count}/{group.recurrence_count} synced to
                            Hindsight
                          </span>
                        </div>
                        <h4 className="text-sm font-semibold text-white pt-1">
                          {group.canonical_root_cause}
                        </h4>
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {group.services.map((svc) => (
                          <span
                            key={svc}
                            className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[11px] font-mono"
                          >
                            {svc}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-2 pt-1">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Source Verified Incidents
                      </p>
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                        {group.source_incidents.map((src) => (
                          <Link
                            key={src.incident_id}
                            to={`/incidents/${src.incident_id}`}
                            className="flex items-center justify-between gap-3 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs hover:border-cyan-500/40 transition-colors"
                          >
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-cyan-300">
                                  {src.incident_key}
                                </span>
                                <SeverityBadge severity={src.severity} />
                              </div>
                              <p className="text-slate-200 truncate mt-0.5">
                                {src.title}
                              </p>
                            </div>
                            <div className="text-right shrink-0 text-[11px] text-slate-400">
                              <div>by {src.verified_by}</div>
                              <div
                                className={
                                  src.stored_in_hindsight
                                    ? 'text-emerald-400'
                                    : 'text-amber-400'
                                }
                              >
                                {src.stored_in_hindsight
                                  ? 'Synced in Hindsight'
                                  : 'SQL Only'}
                              </div>
                            </div>
                          </Link>
                        ))}
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* Tab 3: Resolution Intelligence */}
          {activeTab === 'resolutions' && (
            <div className="space-y-3">
              {intelligence.verified_resolutions.length === 0 ? (
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-xs text-slate-400">
                  No verified resolutions recorded yet. Unverified AI suggestions are
                  never shown as successful resolutions.
                </div>
              ) : (
                intelligence.verified_resolutions.map((res) => (
                  <div
                    key={res.id}
                    className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link
                          to={`/incidents/${res.incident_id}`}
                          className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/30 font-mono hover:bg-cyan-500/20"
                        >
                          <Link2 className="w-3 h-3" />
                          {res.incident_key || `INC-${res.incident_id}`}
                        </Link>
                        {res.service_name && (
                          <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">
                            {res.service_name}
                            {res.environment ? ` · ${res.environment}` : ''}
                          </span>
                        )}
                        {res.severity && <SeverityBadge severity={res.severity} />}
                      </div>

                      <div className="flex items-center gap-2">
                        <span
                          className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] border ${
                            res.stored_in_hindsight
                              ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                              : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                          }`}
                        >
                          {res.stored_in_hindsight ? (
                            <>
                              <CheckCircle2 className="w-3 h-3" />
                              Synced to Hindsight
                            </>
                          ) : (
                            <>
                              <AlertTriangle className="w-3 h-3" />
                              Sync Pending / Failed
                            </>
                          )}
                        </span>
                      </div>
                    </div>

                    {res.incident_title && (
                      <h4 className="text-sm font-semibold text-white">
                        {res.incident_title}
                      </h4>
                    )}

                    <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs pt-1">
                      <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-1">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                          Confirmed Root Cause
                        </p>
                        <p className="text-slate-200 leading-relaxed">
                          {res.confirmed_root_cause}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-1">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                          Verified Fix Applied
                        </p>
                        <p className="text-emerald-200/90 leading-relaxed">
                          {res.fix_applied}
                        </p>
                      </div>
                      <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-1">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                          Prevention & Sign-Off
                        </p>
                        <p className="text-slate-300 leading-relaxed">
                          {res.prevention_notes || 'No prevention notes recorded.'}
                        </p>
                        <p className="text-[11px] text-slate-400 pt-1">
                          Verified by <strong>{res.verified_by}</strong>
                          {res.created_at ? ` · ${formatDateTime(res.created_at)}` : ''}
                        </p>
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          )}

          {/* Tab 4: Runbook Intelligence */}
          {activeTab === 'runbooks' && (
            <div className="space-y-4">
              {intelligence.runbook_intelligence.length === 0 ? (
                <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-8 text-center text-xs text-slate-400">
                  No verified runbook intelligence available yet. Runbooks are generated
                  strictly from engineer-verified resolutions.
                </div>
              ) : (
                intelligence.runbook_intelligence.map((rb) => (
                  <div
                    key={rb.runbook_id}
                    className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 space-y-4"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2 text-[11px]">
                          <span className="px-2.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-medium">
                            Derived from {rb.verified_occurrences} Verified Resolution
                            {rb.verified_occurrences === 1 ? '' : 's'}
                          </span>
                          <span className="px-2.5 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30 font-medium">
                            Advisory Only · Human Approval Required
                          </span>
                        </div>
                        <h4 className="text-sm font-semibold text-white pt-1">
                          {rb.title}
                        </h4>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {rb.services.map((svc) => (
                          <span
                            key={svc}
                            className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 text-[11px] font-mono"
                          >
                            {svc}
                          </span>
                        ))}
                      </div>
                    </div>

                    <div className="space-y-2">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Verified Remediation Steps
                      </p>
                      <div className="space-y-2">
                        {rb.procedures.map((proc, pIdx) => (
                          <div
                            key={`${rb.runbook_id}-proc-${pIdx}`}
                            className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/60 px-3.5 py-2.5 text-xs"
                          >
                            <p className="text-slate-200 leading-relaxed">
                              {proc.action}
                            </p>
                            <div className="flex items-center gap-2 shrink-0 text-[11px]">
                              {proc.source_incident_key && proc.source_incident_id && (
                                <Link
                                  to={`/incidents/${proc.source_incident_id}`}
                                  className="font-mono text-cyan-300 hover:underline"
                                >
                                  Source: {proc.source_incident_key}
                                </Link>
                              )}
                              <span className="text-slate-400">
                                ({proc.verified_by})
                              </span>
                            </div>
                          </div>
                        ))}
                      </div>
                    </div>

                    {rb.prevention_notes.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                          Recorded Prevention Notes
                        </p>
                        <ul className="list-disc list-inside text-xs text-slate-300 space-y-1">
                          {rb.prevention_notes.map((note, nIdx) => (
                            <li key={nIdx}>{note}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    <p className="text-[11px] text-amber-300/90 border-t border-slate-800 pt-2.5">
                      {rb.disclaimer}
                    </p>
                  </div>
                ))
              )}
            </div>
          )}
        </>
      ) : null}
    </div>
  );
}
