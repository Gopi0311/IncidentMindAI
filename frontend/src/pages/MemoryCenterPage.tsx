import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  Brain,
  CheckCircle2,
  Database,
  ExternalLink,
  Link2,
  Loader2,
  Search,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import {
  getHealth,
  getIncidentDetail,
  getIncidents,
  recallMemories,
} from '../api/client';
import {
  ErrorBanner,
  LoadingState,
  ReachabilityBadge,
} from '../components/ui/Badges';
import type {
  HealthResponse,
  MemoryRecallResponse,
  RecalledMemory,
  Resolution,
} from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

interface SyncRecord {
  incidentId: number;
  incidentKey: string;
  incidentTitle: string;
  serviceName: string;
  resolution: Resolution;
}

interface RecalledRecord {
  incidentId: number;
  incidentKey: string;
  serviceName: string;
  investigatedAt: string;
  memory: RecalledMemory;
}

export function MemoryCenterPage({
  health,
  refreshTick,
}: {
  health: HealthResponse | null;
  refreshTick: number;
}) {
  const [probedHealth, setProbedHealth] = useState<HealthResponse | null>(null);
  const [probing, setProbing] = useState(false);
  const [probeError, setProbeError] = useState<string | null>(null);

  const [syncRecords, setSyncRecords] = useState<SyncRecord[]>([]);
  const [recalledRecords, setRecalledRecords] = useState<RecalledRecord[]>([]);
  const [searchTerm, setSearchTerm] = useState('');
  const [loadingRecords, setLoadingRecords] = useState(true);
  const [recordsError, setRecordsError] = useState<string | null>(null);

  // Direct Hindsight Cloud natural-language search state
  const [hindsightQuery, setHindsightQuery] = useState('');
  const [hindsightServiceFilter, setHindsightServiceFilter] = useState('');
  const [searchingHindsight, setSearchingHindsight] = useState(false);
  const [hindsightSearchError, setHindsightSearchError] = useState<string | null>(
    null
  );
  const [hindsightSearchResult, setHindsightSearchResult] =
    useState<MemoryRecallResponse | null>(null);

  const activeHealth = probedHealth ?? health;
  const hindsight = activeHealth?.integrations.hindsight;

  useEffect(() => {
    const controller = new AbortController();

    async function loadMemoryRecords() {
      try {
        const list = await getIncidents({ per_page: 50 }, controller.signal);
        const details = await Promise.all(
          list.items.map((item) => getIncidentDetail(item.id, controller.signal))
        );
        const resRows: SyncRecord[] = [];
        const memRows: RecalledRecord[] = [];
        for (const detail of details) {
          for (const res of detail.resolutions) {
            resRows.push({
              incidentId: detail.id,
              incidentKey: detail.incident_key,
              incidentTitle: detail.title,
              serviceName: detail.service_name,
              resolution: res,
            });
          }
          for (const inv of detail.investigations) {
            for (const mem of inv.recalled_memories) {
              memRows.push({
                incidentId: detail.id,
                incidentKey: detail.incident_key,
                serviceName: detail.service_name,
                investigatedAt: inv.created_at,
                memory: mem,
              });
            }
          }
        }
        setSyncRecords(resRows);
        setRecalledRecords(memRows);
        setRecordsError(null);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setRecordsError(
          extractErrorMessage(
            err,
            'Could not load historical memory and resolution records.'
          )
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoadingRecords(false);
        }
      }
    }

    void loadMemoryRecords();
    return () => controller.abort();
  }, [refreshTick]);

  const handleProbeHindsight = async () => {
    setProbing(true);
    setProbeError(null);
    try {
      const result = await getHealth({ probe: true });
      setProbedHealth(result);
    } catch (err) {
      setProbeError(
        extractErrorMessage(err, 'Failed to probe Hindsight Cloud connectivity.')
      );
    } finally {
      setProbing(false);
    }
  };

  const handleHindsightSearch = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = hindsightQuery.trim();
    if (cleaned.length < 3) {
      setHindsightSearchError(
        'Enter at least 3 characters to query the Hindsight memory bank.'
      );
      return;
    }

    setSearchingHindsight(true);
    setHindsightSearchError(null);
    try {
      const result = await recallMemories({
        query: cleaned,
        service_name: hindsightServiceFilter.trim() || undefined,
      });
      setHindsightSearchResult(result);
    } catch (err) {
      setHindsightSearchResult(null);
      setHindsightSearchError(
        extractErrorMessage(err, 'Failed to search Hindsight Cloud memories.')
      );
    } finally {
      setSearchingHindsight(false);
    }
  };

  const term = searchTerm.trim().toLowerCase();
  const filteredSyncs = syncRecords.filter((item) => {
    if (!term) return true;
    return (
      item.incidentKey.toLowerCase().includes(term) ||
      item.serviceName.toLowerCase().includes(term) ||
      item.resolution.confirmed_root_cause.toLowerCase().includes(term) ||
      item.resolution.fix_applied.toLowerCase().includes(term)
    );
  });

  const filteredRecalled = recalledRecords.filter((item) => {
    if (!term) return true;
    return (
      item.incidentKey.toLowerCase().includes(term) ||
      item.serviceName.toLowerCase().includes(term) ||
      item.memory.text.toLowerCase().includes(term)
    );
  });

  return (
    <div className="space-y-6">
      {/* Hindsight Connection Status Card */}
      <div className="agent-card p-5 sm:p-6 space-y-5">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-3">
            <div className="h-10 w-10 rounded-xl bg-purple-500/15 border border-purple-500/35 flex items-center justify-center text-purple-300">
              <Brain className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">
                Hindsight Cloud Memory Engine
              </h2>
              <p className="text-xs text-slate-400">
                Long-term semantic and operational memory via{' '}
                <code className="text-slate-300">hindsight-client</code>
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={probing}
            onClick={() => void handleProbeHindsight()}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 disabled:opacity-50 cursor-pointer self-start sm:self-auto"
          >
            {probing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Activity className="h-3.5 w-3.5 text-purple-300" />
            )}
            Probe Live Connectivity
          </button>
        </div>

        {probeError && (
          <ErrorBanner title="Connectivity probe failed" message={probeError} />
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <span className="text-xs text-slate-400 block">SDK Status</span>
            <p className="mt-1.5 text-sm font-semibold text-white">
              {hindsight?.sdk_installed ? 'Installed' : 'Not Installed'}
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <span className="text-xs text-slate-400 block">Credentials</span>
            <p
              className={`mt-1.5 text-sm font-semibold ${
                hindsight?.configured ? 'text-emerald-300' : 'text-amber-300'
              }`}
            >
              {hindsight
                ? hindsight.configured
                  ? 'Configured'
                  : 'Not Configured'
                : 'Unknown'}
            </p>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <span className="text-xs text-slate-400 block">Connectivity</span>
            <div className="mt-1.5">
              {hindsight ? (
                <ReachabilityBadge state={hindsight.reachable} />
              ) : (
                <span className="text-xs text-slate-500">Waiting for API</span>
              )}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
            <span className="text-xs text-slate-400 block">Memory Bank ID</span>
            <p className="mt-1.5 font-mono text-xs text-cyan-300 break-all">
              {hindsight?.bank_id || 'Unavailable'}
            </p>
            {hindsight?.base_url && (
              <p className="mt-1 text-[11px] text-slate-500 truncate">
                {hindsight.base_url}
              </p>
            )}
          </div>
        </div>
      </div>

      {/* How Recall & Retention Work */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="agent-card p-5 space-y-2.5">
          <div className="flex items-center gap-2 text-cyan-300">
            <Search className="h-4 w-4" />
            <h3 className="text-sm font-semibold text-white">
              Historical Memory Recall
            </h3>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            During <code>POST /api/incidents/:id/investigate</code>, the agent sanitizes
            symptoms and logs, then queries Hindsight Cloud (<code>client.recall()</code>)
            for matching verified resolutions before calling Groq.
          </p>
        </div>

        <div className="agent-card p-5 space-y-2.5">
          <div className="flex items-center gap-2 text-emerald-300">
            <ShieldCheck className="h-4 w-4" />
            <h3 className="text-sm font-semibold text-white">
              Verified-Resolution Retention
            </h3>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Memories are retained via <code>client.retain()</code> strictly after an
            engineer confirms the root cause and fix in{' '}
            <code>POST /api/incidents/:id/resolve</code>. Unverified AI guesses and raw
            logs are never retained.
          </p>
        </div>
      </div>

      {/* Direct Hindsight Cloud Natural-Language Memory Search */}
      <section className="agent-card p-5 space-y-4 border-purple-500/30">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <Search className="h-4 w-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-white">
              Search Hindsight Memory Bank ({hindsight?.bank_id || 'incidentmind-incidents'})
            </h3>
          </div>
          <span className="text-[11px] text-slate-400">
            Natural-language recall via POST /api/memory/recall
          </span>
        </div>

        <form onSubmit={(e) => void handleHindsightSearch(e)} className="space-y-3">
          <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
            <div className="md:col-span-8">
              <label
                htmlFor="mc-hindsight-query"
                className="block text-[11px] font-medium text-slate-400 mb-1"
              >
                Natural-language query (symptoms, root cause, or error signature)
              </label>
              <input
                id="mc-hindsight-query"
                type="text"
                value={hindsightQuery}
                onChange={(e) => setHindsightQuery(e.target.value)}
                placeholder="e.g. PostgreSQL QueuePool timeout on checkout-api"
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-xs sm:text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
            <div className="md:col-span-4">
              <label
                htmlFor="mc-service-filter"
                className="block text-[11px] font-medium text-slate-400 mb-1"
              >
                Service tag filter (optional)
              </label>
              <input
                id="mc-service-filter"
                type="text"
                value={hindsightServiceFilter}
                onChange={(e) => setHindsightServiceFilter(e.target.value)}
                placeholder="e.g. checkout-api"
                className="w-full px-3.5 py-2.5 rounded-xl bg-slate-950 border border-slate-800 text-xs sm:text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
              <span>Try:</span>
              <button
                type="button"
                onClick={() => setHindsightQuery('database connection pool exhausted')}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
              >
                connection pool
              </button>
              <button
                type="button"
                onClick={() => setHindsightQuery('expired TLS certificate handshake error')}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
              >
                expired TLS
              </button>
              <button
                type="button"
                onClick={() => setHindsightQuery('Redis eviction storm high miss rate')}
                className="px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
              >
                Redis eviction
              </button>
            </div>

            <button
              type="submit"
              disabled={searchingHindsight}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-white cursor-pointer"
            >
              {searchingHindsight ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Searching Hindsight...
                </>
              ) : (
                <>
                  <Search className="h-3.5 w-3.5" />
                  Search Hindsight
                </>
              )}
            </button>
          </div>
        </form>

        {searchingHindsight && (
          <LoadingState message="Querying Hindsight Cloud semantic memory bank..." />
        )}

        {hindsightSearchError && (
          <ErrorBanner
            title="Hindsight memory search failed"
            message={hindsightSearchError}
          />
        )}

        {!searchingHindsight && hindsightSearchResult && (
          <div className="space-y-3 pt-1">
            {hindsightSearchResult.hindsight_status !== 'used' ? (
              <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-4 text-xs text-amber-200 flex items-start gap-2.5">
                <XCircle className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                <div>
                  <p className="font-semibold">Hindsight Cloud Unavailable</p>
                  <p className="mt-0.5 text-amber-200/85">
                    {hindsightSearchResult.error ||
                      'Memory bank could not be queried. No fake results were generated.'}
                  </p>
                </div>
              </div>
            ) : hindsightSearchResult.memories.length === 0 ? (
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-6 text-center text-xs text-slate-400">
                No matching memories found in{' '}
                <code className="text-slate-300">{hindsightSearchResult.bank_id}</code>{' '}
                for &ldquo;{hindsightSearchResult.query}&rdquo; ({hindsightSearchResult.latency_ms} ms).
              </div>
            ) : (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between text-xs text-slate-400">
                  <span>
                    Found{' '}
                    <strong className="text-emerald-300">
                      {hindsightSearchResult.count}
                    </strong>{' '}
                    matching memory card{hindsightSearchResult.count === 1 ? '' : 's'}
                  </span>
                  <span className="font-mono">
                    {hindsightSearchResult.latency_ms} ms
                  </span>
                </div>

                <div className="grid grid-cols-1 gap-3">
                  {hindsightSearchResult.memories.map((mem, idx) => {
                    const exp = mem.explainability;
                    return (
                      <article
                        key={mem.id ?? `hs-match-${idx}`}
                        className="rounded-xl border border-slate-800 bg-slate-950/75 p-4 space-y-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex flex-wrap items-center gap-2">
                            {exp?.verification_status === 'engineer_verified' ? (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/35 font-medium">
                                <CheckCircle2 className="h-3.5 w-3.5" />
                                Engineer-Verified
                              </span>
                            ) : (
                              <span className="px-2.5 py-0.5 rounded-full bg-purple-500/15 text-purple-300 border border-purple-500/30">
                                Historical Context
                              </span>
                            )}

                            {exp?.source_incident_key && (
                              <span className="font-mono px-2 py-0.5 rounded bg-slate-800 text-cyan-300">
                                {exp.source_incident_key}
                              </span>
                            )}

                            {exp?.service_name && (
                              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300">
                                {exp.service_name}
                                {exp.environment ? ` · ${exp.environment}` : ''}
                              </span>
                            )}
                          </div>

                          <div className="flex items-center gap-2">
                            {typeof exp?.relevance_score === 'number' && (
                              <span className="px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-mono text-[11px]">
                                Relevance: {(exp.relevance_score * 100).toFixed(0)}%
                              </span>
                            )}
                            {exp?.source_incident_id && (
                              <Link
                                to={`/incidents/${exp.source_incident_id}`}
                                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-cyan-300 border border-slate-700 text-[11px] font-medium"
                              >
                                <Link2 className="h-3 w-3" />
                                Open Incident
                                <ExternalLink className="h-3 w-3" />
                              </Link>
                            )}
                          </div>
                        </div>

                        {exp?.source_incident_title && (
                          <h4 className="text-sm font-semibold text-white">
                            {exp.source_incident_title}
                          </h4>
                        )}

                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                          <div className="rounded-lg border border-slate-800/80 bg-slate-900/60 p-3 space-y-1">
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                              Root Cause / Summary
                            </p>
                            <p className="text-slate-200 leading-relaxed">
                              {exp?.historical_root_cause || mem.text}
                            </p>
                          </div>

                          <div className="rounded-lg border border-slate-800/80 bg-slate-900/60 p-3 space-y-1">
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                              Verified Resolution
                            </p>
                            <p className="text-emerald-200/90 leading-relaxed">
                              {exp?.verified_resolution ||
                                'No verified resolution summary attached.'}
                            </p>
                            {exp?.verified_by && (
                              <p className="text-[11px] text-slate-400 pt-0.5">
                                Verified by {exp.verified_by}
                              </p>
                            )}
                          </div>
                        </div>
                      </article>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Filter Local Verified Resolutions & Agent Recall Audit */}
      <div className="agent-card p-4 sm:p-5 space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="relative flex-1">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Filter local SQL verified resolutions and investigation recall audit..."
              className="w-full pl-9 pr-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs sm:text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-purple-500"
            />
          </div>
          <span className="text-xs text-slate-400 shrink-0">
            {filteredSyncs.length} verified · {filteredRecalled.length} recalled
          </span>
        </div>
      </div>

      {loadingRecords ? (
        <LoadingState message="Loading verified resolutions and recalled memories..." />
      ) : recordsError ? (
        <ErrorBanner title="Failed to load memory records" message={recordsError} />
      ) : (
        <div className="space-y-6">
          {/* Verified Resolutions & Sync Statuses */}
          <div className="agent-card overflow-hidden">
            <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Database className="h-4 w-4 text-emerald-400" />
                <h3 className="text-sm font-semibold text-white">
                  Verified Resolutions &amp; Memory Sync Status
                </h3>
              </div>
              <span className="text-xs text-slate-400">{filteredSyncs.length}</span>
            </div>

            {filteredSyncs.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-400">
                No verified resolutions match your filter yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-slate-800 bg-slate-900/50 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                      <th className="py-3 px-4">Incident</th>
                      <th className="py-3 px-4">Service</th>
                      <th className="py-3 px-4">Confirmed Root Cause</th>
                      <th className="py-3 px-4">Verified By</th>
                      <th className="py-3 px-4">Hindsight Sync</th>
                      <th className="py-3 px-4">Recorded</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/80">
                    {filteredSyncs.map((item) => (
                      <tr key={item.resolution.id} className="hover:bg-slate-800/40">
                        <td className="py-3 px-4 font-mono text-xs text-cyan-300 whitespace-nowrap">
                          <Link
                            to={`/incidents/${item.incidentId}`}
                            className="hover:underline"
                          >
                            {item.incidentKey}
                          </Link>
                        </td>
                        <td className="py-3 px-4 text-xs text-slate-300 whitespace-nowrap">
                          {item.serviceName}
                        </td>
                        <td className="py-3 px-4 text-xs text-slate-200 max-w-md truncate">
                          {item.resolution.confirmed_root_cause}
                        </td>
                        <td className="py-3 px-4 text-xs text-slate-300 whitespace-nowrap">
                          {item.resolution.verified_by}
                        </td>
                        <td className="py-3 px-4 whitespace-nowrap">
                          {item.resolution.stored_in_hindsight ? (
                            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Synced
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-500/15 text-amber-300 border border-amber-500/35">
                              <XCircle className="h-3.5 w-3.5" />
                              Not Synced
                            </span>
                          )}
                        </td>
                        <td className="py-3 px-4 text-xs text-slate-400 whitespace-nowrap">
                          {formatDateTime(item.resolution.created_at)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Historical Incident Memories Recalled During Investigations */}
          <div className="agent-card p-5 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <Brain className="h-4 w-4 text-purple-400" />
                <h3 className="text-sm font-semibold text-white">
                  Historical Incident Memories Recalled by Agent
                </h3>
              </div>
              <span className="text-xs text-slate-400">{filteredRecalled.length}</span>
            </div>

            {filteredRecalled.length === 0 ? (
              <p className="text-xs text-slate-400 text-center py-6">
                No recalled Hindsight memories recorded across investigations yet.
              </p>
            ) : (
              <div className="space-y-3">
                {filteredRecalled.map((item, idx) => (
                  <div
                    key={`${item.incidentId}-${item.memory.id ?? idx}`}
                    className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-1.5 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-slate-400">
                      <div className="flex items-center gap-2">
                        <Link
                          to={`/agent?incidentId=${item.incidentId}`}
                          className="font-mono text-cyan-300 hover:underline"
                        >
                          Recalled for {item.incidentKey}
                        </Link>
                        <span>· {item.serviceName}</span>
                      </div>
                      <span>{formatDateTime(item.investigatedAt)}</span>
                    </div>
                    <p className="text-slate-200 whitespace-pre-wrap leading-relaxed">
                      {item.memory.text}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
