import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  Brain,
  ChevronLeft,
  ChevronRight,
  Clock,
  Cpu,
  Play,
  RotateCcw,
  Sparkles,
  TrendingUp,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  getDashboardStats,
  getIncidentDetail,
  getIncidents,
  getLearningCurve,
  getObservabilityMetrics,
} from '../api/client';
import { ErrorBanner, LoadingState, SeverityBadge } from '../components/ui/Badges';
import type {
  DashboardStatsResponse,
  LearningCurveResponse,
  ObservabilityMetricsResponse,
  Severity,
} from '../types/incident';
import { extractErrorMessage, formatMinutes } from '../utils/format';

const SEVERITY_COLORS: Record<Severity, string> = {
  critical: '#ef4444',
  high: '#f97316',
  medium: '#f59e0b',
  low: '#64748b',
};

const STATUS_COLORS: Record<string, string> = {
  Open: '#f59e0b',
  Investigating: '#38bdf8',
  Resolved: '#10b981',
};

interface AgentPerfStats {
  totalInvestigations: number;
  hindsightUsedRuns: number;
  totalMemoriesRecalled: number;
  verifiedResolutions: number;
  syncedResolutions: number;
}

export function AnalyticsPage({ refreshTick }: { refreshTick: number }) {
  const [stats, setStats] = useState<DashboardStatsResponse | null>(null);
  const [agentStats, setAgentStats] = useState<AgentPerfStats | null>(null);
  const [learningCurve, setLearningCurve] =
    useState<LearningCurveResponse | null>(null);
  const [observability, setObservability] =
    useState<ObservabilityMetricsResponse | null>(null);
  const [replayOpen, setReplayOpen] = useState(false);
  const [replayIndex, setReplayIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [localReload, setLocalReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadAllAnalytics() {
      try {
        const [dash, list, curve, obs] = await Promise.all([
          getDashboardStats(controller.signal),
          getIncidents({ per_page: 50 }, controller.signal),
          getLearningCurve(controller.signal),
          getObservabilityMetrics(controller.signal),
        ]);
        setStats(dash);
        setLearningCurve(curve);
        setObservability(obs);

        const details = await Promise.all(
          list.items.map((item) => getIncidentDetail(item.id, controller.signal))
        );

        let totalInvestigations = 0;
        let hindsightUsedRuns = 0;
        let totalMemoriesRecalled = 0;
        let verifiedResolutions = 0;
        let syncedResolutions = 0;

        for (const inc of details) {
          totalInvestigations += inc.investigations.length;
          for (const inv of inc.investigations) {
            if (inv.hindsight_status === 'used') {
              hindsightUsedRuns += 1;
            }
            totalMemoriesRecalled += inv.recalled_memories.length;
          }
          verifiedResolutions += inc.resolutions.length;
          for (const res of inc.resolutions) {
            if (res.stored_in_hindsight) {
              syncedResolutions += 1;
            }
          }
        }

        setAgentStats({
          totalInvestigations,
          hindsightUsedRuns,
          totalMemoriesRecalled,
          verifiedResolutions,
          syncedResolutions,
        });
        setError(null);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(extractErrorMessage(err, 'Failed to load analytics data.'));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void loadAllAnalytics();
    return () => controller.abort();
  }, [refreshTick, localReload]);

  if (loading && !stats) {
    return <LoadingState message="Computing operational & agent analytics..." />;
  }

  if (error && !stats) {
    return (
      <ErrorBanner
        title="Analytics unavailable"
        message={error}
        onRetry={() => {
          setLoading(true);
          setError(null);
          setLocalReload((n) => n + 1);
        }}
      />
    );
  }

  if (!stats) return null;

  const severityData = (['critical', 'high', 'medium', 'low'] as Severity[]).map(
    (sev) => ({
      name: sev.charAt(0).toUpperCase() + sev.slice(1),
      key: sev,
      count: stats.severity_distribution[sev] ?? 0,
    })
  );

  const statusData = [
    { name: 'Open', value: stats.open_incidents },
    { name: 'Investigating', value: stats.investigating_incidents },
    { name: 'Resolved', value: stats.resolved_incidents },
  ].filter((item) => item.value > 0);

  return (
    <div className="space-y-6">
      {error && (
        <ErrorBanner
          title="Could not refresh analytics"
          message={error}
          onRetry={() => setLocalReload((n) => n + 1)}
        />
      )}

      {/* Incident & Resolution KPIs */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="agent-card p-5">
          <span className="text-xs text-slate-400">Average Resolution Time (MTTR)</span>
          <div className="mt-2 flex items-center gap-2.5">
            <Clock className="h-5 w-5 text-cyan-400" />
            <span className="text-2xl font-bold text-white">
              {formatMinutes(stats.average_resolution_time_minutes)}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-500">
            Across {stats.resolved_incidents} resolved incident
            {stats.resolved_incidents === 1 ? '' : 's'}
          </p>
        </div>

        <div className="agent-card p-5">
          <span className="text-xs text-slate-400">Active Triage Load</span>
          <p className="mt-2 text-2xl font-bold text-white">
            {stats.open_incidents + stats.investigating_incidents}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {stats.open_incidents} open · {stats.investigating_incidents} investigating
          </p>
        </div>

        <div className="agent-card p-5">
          <span className="text-xs text-slate-400">Impacted Services</span>
          <p className="mt-2 text-2xl font-bold text-white">
            {stats.incidents_by_service.length}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Across {stats.total_incidents} total recorded incidents
          </p>
        </div>
      </div>

      {/* Real AI Investigation & Memory Usage Metrics (only from loaded backend records) */}
      {agentStats && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="agent-card p-5 border-cyan-500/25">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>AI Investigations Run</span>
              <Sparkles className="h-4 w-4 text-cyan-400" />
            </div>
            <p className="mt-2 text-2xl font-bold text-white">
              {agentStats.totalInvestigations}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {agentStats.hindsightUsedRuns} with Hindsight recall active
            </p>
          </div>

          <div className="agent-card p-5 border-purple-500/25">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Historical Memories Recalled</span>
              <Brain className="h-4 w-4 text-purple-400" />
            </div>
            <p className="mt-2 text-2xl font-bold text-white">
              {agentStats.totalMemoriesRecalled}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Total memory references injected into Groq prompts
            </p>
          </div>

          <div className="agent-card p-5 border-emerald-500/25">
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>Verified Resolutions Synced</span>
              <Cpu className="h-4 w-4 text-emerald-400" />
            </div>
            <p className="mt-2 text-2xl font-bold text-white">
              {agentStats.syncedResolutions} / {agentStats.verifiedResolutions}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Confirmed fixes retained in Hindsight Cloud
            </p>
          </div>
        </div>
      )}

      {/* Agent Execution Observability (Persisted Activity Telemetry) */}
      {observability && (
        <section
          aria-label="Agent Execution Observability"
          className="agent-card p-5 border-cyan-500/25 space-y-4"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-white">
                Agent Execution Observability
              </h3>
            </div>
            <span className="text-xs text-slate-400">
              Computed from {observability.total_activity_events} persisted activity event
              {observability.total_activity_events === 1 ? '' : 's'}
            </span>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-6 gap-3">
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
              <span className="text-[11px] text-slate-400">Tracked Runs</span>
              <p className="mt-1 text-xl font-bold text-white">
                {observability.total_investigations}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Total executions
              </p>
            </div>

            <div className="rounded-xl border border-emerald-500/25 bg-slate-950/70 p-3.5">
              <span className="text-[11px] text-slate-400">Successful</span>
              <p className="mt-1 text-xl font-bold text-emerald-300">
                {observability.successful_investigations}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Completed analyses
              </p>
            </div>

            <div className="rounded-xl border border-red-500/25 bg-slate-950/70 p-3.5">
              <span className="text-[11px] text-slate-400">Failed</span>
              <p className="mt-1 text-xl font-bold text-red-300">
                {observability.failed_investigations}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                Safe failure states
              </p>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5">
              <span className="text-[11px] text-slate-400">Avg Duration</span>
              <p className="mt-1 text-xl font-bold text-white">
                {observability.average_investigation_duration_ms !== null
                  ? `${Math.round(observability.average_investigation_duration_ms)} ms`
                  : 'N/A'}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                End-to-end latency
              </p>
            </div>

            <div className="rounded-xl border border-purple-500/25 bg-slate-950/70 p-3.5">
              <span className="text-[11px] text-slate-400">Memory Recall Rate</span>
              <p className="mt-1 text-xl font-bold text-purple-300">
                {observability.memory_recall_success_rate_pct !== null
                  ? `${observability.memory_recall_success_rate_pct}%`
                  : 'N/A'}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                {observability.memory_recall_success_count}/
                {observability.memory_recall_attempts} attempts
              </p>
            </div>

            <div className="rounded-xl border border-cyan-500/25 bg-slate-950/70 p-3.5">
              <span className="text-[11px] text-slate-400">Groq Success Rate</span>
              <p className="mt-1 text-xl font-bold text-cyan-300">
                {observability.groq_success_rate_pct !== null
                  ? `${observability.groq_success_rate_pct}%`
                  : 'N/A'}
              </p>
              <p className="mt-0.5 text-[11px] text-slate-500">
                {observability.groq_analysis_success_count}/
                {observability.groq_analysis_attempts} runs
              </p>
            </div>
          </div>
        </section>
      )}

      {/* Learning Curve & Operational Memory Progression */}
      {learningCurve && (
        <section className="space-y-4">
          <div className="agent-card p-5 border-cyan-500/30 space-y-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <div className="inline-flex items-center gap-2 text-xs font-semibold text-cyan-300">
                  <TrendingUp className="h-4 w-4" />
                  Learning Curve — Real Operational Memory Progression
                </div>
                <p className="text-xs text-slate-400 mt-1">
                  Computed directly from stored SQL investigations, recalled Hindsight
                  citations, recurring verified root-cause patterns, and resolution times.
                </p>
              </div>
              <button
                type="button"
                onClick={() => {
                  setReplayIndex(0);
                  setReplayOpen((prev) => !prev);
                }}
                className={`inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold border transition-colors cursor-pointer shrink-0 ${
                  replayOpen
                    ? 'bg-slate-800 text-slate-200 border-slate-700'
                    : 'bg-cyan-600 hover:bg-cyan-500 text-white border-cyan-500/40'
                }`}
              >
                {replayOpen ? (
                  <>
                    <RotateCcw className="h-3.5 w-3.5" />
                    Close Replay Demo
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" />
                    Replay demo
                  </>
                )}
              </button>
            </div>

            {/* Learning Curve Summary KPIs */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                <span className="text-slate-400">Avg Confidence (Memory ON)</span>
                <p className="mt-1 text-lg font-bold text-cyan-300">
                  {learningCurve.summary.avg_confidence_with_memory_pct !== null
                    ? `${learningCurve.summary.avg_confidence_with_memory_pct}%`
                    : 'No runs yet'}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  vs{' '}
                  {learningCurve.summary.avg_confidence_without_memory_pct !== null
                    ? `${learningCurve.summary.avg_confidence_without_memory_pct}% without memory`
                    : 'no Memory OFF runs'}
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                <span className="text-slate-400">Investigations Citing Verified Fix</span>
                <p className="mt-1 text-lg font-bold text-emerald-300">
                  {learningCurve.summary.pct_citing_verified_fix !== null
                    ? `${learningCurve.summary.pct_citing_verified_fix}%`
                    : 'No runs yet'}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Across {learningCurve.summary.total_investigations} total runs
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                <span className="text-slate-400">Recurring Root-Cause Patterns</span>
                <p className="mt-1 text-lg font-bold text-white">
                  {learningCurve.summary.recurring_root_cause_patterns}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Patterns matched 2+ times across{' '}
                  {learningCurve.summary.total_resolved_incidents} resolutions
                </p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3.5">
                <span className="text-slate-400">Mean Time to Confirmed Resolution</span>
                <p className="mt-1 text-lg font-bold text-white">
                  {formatMinutes(learningCurve.summary.mean_resolution_time_minutes)}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  Verified SQL resolution average
                </p>
              </div>
            </div>

            {/* Interactive Replay Demo Mode */}
            {replayOpen && (
              <div className="rounded-xl border border-cyan-500/40 bg-slate-950/80 p-4 sm:p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
                  <h4 className="text-xs sm:text-sm font-semibold text-white">
                    Chronological Learning Replay (Real Stored Incidents)
                  </h4>
                  {learningCurve.replay_stages.length > 0 && (
                    <div className="flex items-center gap-2">
                      {learningCurve.replay_stages.map((st, idx) => (
                        <button
                          key={st.incident_id}
                          type="button"
                          onClick={() => setReplayIndex(idx)}
                          className={`px-2.5 py-1 rounded-lg text-xs font-medium border cursor-pointer ${
                            idx === replayIndex
                              ? 'bg-cyan-500/20 text-cyan-200 border-cyan-500/50'
                              : 'bg-slate-900 text-slate-400 border-slate-800 hover:text-white'
                          }`}
                        >
                          #{st.stage}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {learningCurve.replay_stages.length === 0 ? (
                  <p className="text-xs text-slate-400 py-4 text-center">
                    At least 2 chronologically resolved incidents in a recurring pattern
                    are needed for Replay Demo. Seed the 25 demo incidents or resolve 2+
                    similar incidents first.
                  </p>
                ) : (
                  (() => {
                    const activeStage =
                      learningCurve.replay_stages[replayIndex] ??
                      learningCurve.replay_stages[0];
                    return (
                      <div className="space-y-3 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="px-2.5 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/35 text-cyan-300 font-semibold">
                              Stage {activeStage.stage}: {activeStage.label}
                            </span>
                            <Link
                              to={`/incidents/${activeStage.incident_id}`}
                              className="font-mono text-cyan-300 hover:underline"
                            >
                              {activeStage.incident_key}
                            </Link>
                            <SeverityBadge severity={activeStage.severity} />
                            <span className="px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
                              {activeStage.service_name}
                            </span>
                          </div>
                          <div className="flex items-center gap-2 font-mono text-slate-300">
                            <span>
                              MTTR: {formatMinutes(activeStage.resolution_time_minutes)}
                            </span>
                            {activeStage.time_saved_vs_stage1_minutes !== null &&
                              activeStage.time_saved_vs_stage1_minutes > 0 && (
                                <span className="px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                                  -{activeStage.time_saved_vs_stage1_minutes}m faster vs #1
                                </span>
                              )}
                          </div>
                        </div>

                        <p className="text-sm font-semibold text-white">
                          {activeStage.title}
                        </p>

                        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-1">
                            <p className="text-[11px] uppercase tracking-wider text-slate-400">
                              Prior Memory Available
                            </p>
                            <p className="text-slate-200">
                              {activeStage.prior_verified_memories === 0
                                ? '0 prior verified memories (cold-start investigation).'
                                : `${activeStage.prior_verified_memories} prior verified memory record(s): ${activeStage.referenced_incident_keys.join(', ')}`}
                            </p>
                          </div>
                          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-1">
                            <p className="text-[11px] uppercase tracking-wider text-slate-400">
                              Confirmed Root Cause
                            </p>
                            <p className="text-slate-200">
                              {activeStage.confirmed_root_cause}
                            </p>
                          </div>
                          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-3 space-y-1">
                            <p className="text-[11px] uppercase tracking-wider text-emerald-400">
                              Verified Fix Retained
                            </p>
                            <p className="text-emerald-200/90">
                              {activeStage.fix_applied}
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center justify-between pt-2">
                          <button
                            type="button"
                            disabled={replayIndex <= 0}
                            onClick={() => setReplayIndex((i) => Math.max(0, i - 1))}
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-slate-200 disabled:opacity-40 cursor-pointer"
                          >
                            <ChevronLeft className="h-3.5 w-3.5" />
                            Previous
                          </button>
                          <button
                            type="button"
                            disabled={
                              replayIndex >= learningCurve.replay_stages.length - 1
                            }
                            onClick={() =>
                              setReplayIndex((i) =>
                                Math.min(learningCurve.replay_stages.length - 1, i + 1)
                              )
                            }
                            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 text-cyan-200 disabled:opacity-40 cursor-pointer"
                          >
                            Next Stage
                            <ChevronRight className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      </div>
                    );
                  })()
                )}
              </div>
            )}

            {/* Learning Curve Recharts */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                <h4 className="text-xs font-semibold text-white">
                  Recurring Root Causes &amp; Mean Resolution Time
                </h4>
                <p className="text-[11px] text-slate-400 mb-3">
                  Cumulative MTTR (min) vs recurring verified root-cause patterns over time
                </p>
                {learningCurve.timeline.length === 0 ? (
                  <EmptyState label="No chronological incident history recorded yet." />
                ) : (
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart
                        data={learningCurve.timeline}
                        margin={{ top: 8, right: 12, left: -12, bottom: 0 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                        <YAxis stroke="#94a3b8" fontSize={11} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#0f172a',
                            borderColor: '#334155',
                            borderRadius: '8px',
                            color: '#f8fafc',
                            fontSize: '12px',
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Line
                          type="monotone"
                          dataKey="mean_resolution_time_minutes"
                          name="Mean MTTR (min)"
                          stroke="#38bdf8"
                          strokeWidth={2}
                          dot={{ r: 3 }}
                          connectNulls
                        />
                        <Line
                          type="monotone"
                          dataKey="recurring_root_cause_incidents"
                          name="Recurring Pattern Hits"
                          stroke="#10b981"
                          strokeWidth={2}
                          dot={{ r: 3 }}
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>

              <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                <h4 className="text-xs font-semibold text-white">
                  AI Confidence &amp; Memory Citation Rate
                </h4>
                <p className="text-[11px] text-slate-400 mb-3">
                  Cumulative average top confidence (%) and % citing recalled fixes
                </p>
                {learningCurve.timeline.every(
                  (pt) => pt.avg_confidence_pct === null
                ) ? (
                  <EmptyState label="Run AI investigations to populate confidence & citation trends." />
                ) : (
                  <div className="h-64 w-full">
                    <ResponsiveContainer width="100%" height="100%">
                      <LineChart
                        data={learningCurve.timeline}
                        margin={{ top: 8, right: 12, left: -12, bottom: 0 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                        <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                        <YAxis domain={[0, 100]} stroke="#94a3b8" fontSize={11} />
                        <Tooltip
                          contentStyle={{
                            backgroundColor: '#0f172a',
                            borderColor: '#334155',
                            borderRadius: '8px',
                            color: '#f8fafc',
                            fontSize: '12px',
                          }}
                        />
                        <Legend wrapperStyle={{ fontSize: '11px' }} />
                        <Line
                          type="monotone"
                          dataKey="avg_confidence_pct"
                          name="Avg Confidence (%)"
                          stroke="#a855f7"
                          strokeWidth={2}
                          dot={{ r: 3 }}
                          connectNulls
                        />
                        <Line
                          type="monotone"
                          dataKey="pct_citing_verified_fix"
                          name="% Citing Verified Fix"
                          stroke="#22d3ee"
                          strokeWidth={2}
                          dot={{ r: 3 }}
                          connectNulls
                        />
                      </LineChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </div>
          </div>
        </section>
      )}

      {/* Charts Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="agent-card p-5">
          <h3 className="text-sm font-semibold text-white">
            Incident Severity Distribution
          </h3>
          <p className="text-xs text-slate-400 mb-4">
            Real counts per severity tier from /api/dashboard/stats
          </p>
          {stats.total_incidents === 0 ? (
            <EmptyState label="No incidents available to plot severity distribution." />
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={severityData} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="name" stroke="#94a3b8" fontSize={12} />
                  <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '8px',
                      color: '#f8fafc',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                    {severityData.map((entry) => (
                      <Cell key={entry.key} fill={SEVERITY_COLORS[entry.key]} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="agent-card p-5">
          <h3 className="text-sm font-semibold text-white">
            Incident Status Distribution
          </h3>
          <p className="text-xs text-slate-400 mb-4">
            Open vs. Investigating vs. Resolved proportions
          </p>
          {statusData.length === 0 ? (
            <EmptyState label="No incidents available to plot status distribution." />
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={statusData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={55}
                    outerRadius={95}
                    paddingAngle={4}
                  >
                    {statusData.map((entry) => (
                      <Cell
                        key={entry.name}
                        fill={STATUS_COLORS[entry.name] ?? '#64748b'}
                      />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '8px',
                      color: '#f8fafc',
                      fontSize: '12px',
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                </PieChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="lg:col-span-2 agent-card p-5">
          <h3 className="text-sm font-semibold text-white">
            Incident Counts by Service
          </h3>
          <p className="text-xs text-slate-400 mb-4">
            Services ordered by total reported incident count
          </p>
          {stats.incidents_by_service.length === 0 ? (
            <EmptyState label="No service breakdown available yet." />
          ) : (
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={stats.incidents_by_service}
                  margin={{ top: 8, right: 16, left: -12, bottom: 20 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="service_name" stroke="#94a3b8" fontSize={12} />
                  <YAxis allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '8px',
                      color: '#f8fafc',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="count" fill="#38bdf8" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function EmptyState({ label }: { label: string }) {
  return (
    <div className="h-72 flex items-center justify-center rounded-xl border border-dashed border-slate-800 text-xs text-slate-500">
      {label}
    </div>
  );
}
