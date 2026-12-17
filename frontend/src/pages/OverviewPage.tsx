import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertOctagon,
  ArrowRight,
  Brain,
  CheckCircle2,
  Clock,
  Flame,
  Loader2,
  Play,
  PlusCircle,
  SearchCode,
  ShieldAlert,
} from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getDashboardStats, runDemoScenario } from '../api/client';
import {
  ErrorBanner,
  LoadingState,
  SeverityBadge,
  StatusBadge,
} from '../components/ui/Badges';
import type { DashboardStatsResponse, Severity } from '../types/incident';
import { extractErrorMessage, formatDateTime, formatMinutes } from '../utils/format';

const SEVERITY_CHART_COLORS: Record<Severity, string> = {
  critical: '#ef4444',
  high: '#f97316',
  medium: '#f59e0b',
  low: '#64748b',
};

export function OverviewPage({ refreshTick }: { refreshTick: number }) {
  const navigate = useNavigate();
  const [stats, setStats] = useState<DashboardStatsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [localReload, setLocalReload] = useState(0);
  const [runningDemo, setRunningDemo] = useState(false);
  const [demoError, setDemoError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    getDashboardStats(controller.signal)
      .then((data) => {
        setStats(data);
        setError(null);
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(
          extractErrorMessage(err, 'Failed to fetch dashboard statistics.')
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [refreshTick, localReload]);

  const handleRetry = () => {
    setLoading(true);
    setError(null);
    setLocalReload((n) => n + 1);
  };

  const handleRunDemoScenario = async () => {
    setRunningDemo(true);
    setDemoError(null);
    try {
      const res = await runDemoScenario();
      navigate(`/agent?incidentId=${res.incident.id}`);
    } catch (err) {
      setDemoError(
        extractErrorMessage(err, 'Failed to launch the 60-second demo scenario.')
      );
    } finally {
      setRunningDemo(false);
    }
  };

  if (loading && !stats) {
    return <LoadingState message="Loading live dashboard statistics..." />;
  }

  if (error && !stats) {
    return (
      <ErrorBanner
        title="Dashboard statistics unavailable"
        message={error}
        onRetry={handleRetry}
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

  return (
    <div className="space-y-6">
      {error && (
        <ErrorBanner
          title="Could not refresh statistics"
          message={error}
          onRetry={handleRetry}
        />
      )}

      {/* Header Action Strip */}
      <div className="enterprise-panel p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-base sm:text-lg font-semibold text-white tracking-tight">
            Incident Operations Command
          </h2>
          <p className="text-xs sm:text-sm text-slate-400 mt-0.5">
            Real-time metrics computed from live organization incident records.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={runningDemo}
            onClick={() => void handleRunDemoScenario()}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs sm:text-sm font-semibold bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white shadow-md shadow-emerald-950/40 transition-colors cursor-pointer"
          >
            {runningDemo ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Preparing Demo...
              </>
            ) : (
              <>
                <Play className="h-4 w-4" />
                Run demo scenario
              </>
            )}
          </button>
          <Link
            to="/incidents"
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs sm:text-sm font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors"
          >
            View Queue
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            to="/incidents/new"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs sm:text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white shadow-md shadow-blue-950/50 transition-colors"
          >
            <PlusCircle className="h-4 w-4" />
            New Incident
          </Link>
        </div>
      </div>

      {demoError && (
        <ErrorBanner title="Demo scenario failed" message={demoError} />
      )}

      {/* KPI Cards (2 balanced rows of 4) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <KpiCard
          label="Total Incidents"
          value={String(stats.total_incidents)}
          subtitle="All recorded incidents"
          icon={<ShieldAlert className="h-4 w-4 text-slate-300" />}
          accent="border-slate-800/90"
        />
        <KpiCard
          label="Open"
          value={String(stats.open_incidents)}
          subtitle="Awaiting triage or action"
          icon={<AlertOctagon className="h-4 w-4 text-amber-400" />}
          accent="border-amber-500/25"
        />
        <KpiCard
          label="Investigating"
          value={String(stats.investigating_incidents)}
          subtitle="Active AI or engineer review"
          icon={<SearchCode className="h-4 w-4 text-sky-400" />}
          accent="border-sky-500/30"
        />
        <KpiCard
          label="Resolved"
          value={String(stats.resolved_incidents)}
          subtitle="Closed with resolution"
          icon={<CheckCircle2 className="h-4 w-4 text-emerald-400" />}
          accent="border-emerald-500/30"
        />
        <KpiCard
          label="Critical"
          value={String(stats.critical_incidents)}
          subtitle="Highest priority tier"
          icon={<Flame className="h-4 w-4 text-red-400" />}
          accent="border-red-500/30"
        />
        <KpiCard
          label="High Severity"
          value={String(stats.high_severity_incidents)}
          subtitle="Elevated impact incidents"
          icon={<AlertOctagon className="h-4 w-4 text-orange-400" />}
          accent="border-orange-500/30"
        />
        <KpiCard
          label="Avg Resolution"
          value={formatMinutes(stats.average_resolution_time_minutes)}
          subtitle="Mean time to resolution"
          icon={<Clock className="h-4 w-4 text-cyan-400" />}
          accent="border-slate-800/90"
        />
        <KpiCard
          label="AI Accuracy (Memory)"
          value={
            stats.ai_accuracy_metrics?.ai_accuracy_with_memory_pct !== null &&
            stats.ai_accuracy_metrics?.ai_accuracy_with_memory_pct !== undefined
              ? `${stats.ai_accuracy_metrics.ai_accuracy_with_memory_pct}%`
              : stats.ai_accuracy_metrics?.ai_accuracy_overall_pct !== null &&
                  stats.ai_accuracy_metrics?.ai_accuracy_overall_pct !== undefined
                ? `${stats.ai_accuracy_metrics.ai_accuracy_overall_pct}%`
                : '—'
          }
          subtitle={
            stats.ai_accuracy_metrics?.ai_accuracy_with_memory_pct !== null &&
            stats.ai_accuracy_metrics?.ai_accuracy_with_memory_pct !== undefined
              ? 'Verified with Hindsight recall'
              : stats.ai_accuracy_metrics?.ai_accuracy_overall_pct !== null &&
                  stats.ai_accuracy_metrics?.ai_accuracy_overall_pct !== undefined
                ? 'Overall verified accuracy'
                : 'No feedback yet · awaiting review'
          }
          icon={<Brain className="h-4 w-4 text-purple-400" />}
          accent="border-purple-500/30"
        />
      </div>

      {/* Charts */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-semibold text-white">
                Severity Distribution
              </h3>
              <p className="text-xs text-slate-400">
                Breakdown across critical, high, medium, and low tiers
              </p>
            </div>
          </div>
          {stats.total_incidents === 0 ? (
            <EmptyChartState message="No incidents recorded yet." />
          ) : (
            <div className="h-64 w-full">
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
                      <Cell
                        key={entry.key}
                        fill={SEVERITY_CHART_COLORS[entry.key]}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-semibold text-white">
                Incidents by Service
              </h3>
              <p className="text-xs text-slate-400">
                Services ranked by reported incident volume
              </p>
            </div>
          </div>
          {stats.incidents_by_service.length === 0 ? (
            <EmptyChartState message="No service incident data available." />
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={stats.incidents_by_service}
                  layout="vertical"
                  margin={{ top: 8, right: 16, left: 20, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis type="number" allowDecimals={false} stroke="#94a3b8" fontSize={12} />
                  <YAxis
                    type="category"
                    dataKey="service_name"
                    stroke="#94a3b8"
                    fontSize={12}
                    width={115}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      borderColor: '#334155',
                      borderRadius: '8px',
                      color: '#f8fafc',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="count" fill="#3b82f6" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Recent Incidents Table */}
      <div className="rounded-xl border border-slate-800 bg-[#0b1324] shadow-lg shadow-black/20 overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-white">Recent Incidents</h3>
            <p className="text-xs text-slate-400">
              Latest 5 incidents stored in the backend database
            </p>
          </div>
          <Link
            to="/incidents"
            className="text-xs font-medium text-blue-400 hover:text-blue-300"
          >
            See all incidents →
          </Link>
        </div>

        {stats.recent_incidents.length === 0 ? (
          <div className="p-8 text-center">
            <p className="text-sm text-slate-400">
              No incidents have been reported yet.
            </p>
            <Link
              to="/incidents/new"
              className="mt-3 inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white"
            >
              <PlusCircle className="h-3.5 w-3.5" />
              Create First Incident
            </Link>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-800 bg-slate-900/50 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <th className="py-3 px-4">Key</th>
                  <th className="py-3 px-4">Title</th>
                  <th className="py-3 px-4">Service</th>
                  <th className="py-3 px-4">Severity</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80 text-sm">
                {stats.recent_incidents.map((inc) => (
                  <tr
                    key={inc.id}
                    className="hover:bg-slate-800/40 transition-colors"
                  >
                    <td className="py-3 px-4 font-mono text-xs text-blue-300 whitespace-nowrap">
                      <Link to={`/incidents/${inc.id}`} className="hover:underline">
                        {inc.incident_key}
                      </Link>
                    </td>
                    <td className="py-3 px-4 font-medium text-slate-100 max-w-xs truncate">
                      <Link to={`/incidents/${inc.id}`} className="hover:text-blue-300">
                        {inc.title}
                      </Link>
                    </td>
                    <td className="py-3 px-4 text-slate-300 whitespace-nowrap">
                      {inc.service_name}
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      <SeverityBadge severity={inc.severity} />
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      <StatusBadge status={inc.status} />
                    </td>
                    <td className="py-3 px-4 text-xs text-slate-400 whitespace-nowrap">
                      {formatDateTime(inc.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

function KpiCard({
  label,
  value,
  subtitle,
  icon,
  accent,
}: {
  label: string;
  value: string;
  subtitle?: string;
  icon: React.ReactNode;
  accent: string;
}) {
  return (
    <div
      className={`h-full flex flex-col justify-between rounded-xl border ${accent} bg-[#0c1527] p-4 shadow-md shadow-black/20 transition-colors hover:border-slate-700`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-medium text-slate-400">{label}</span>
        <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-slate-900/90 border border-slate-800/80 shrink-0">
          {icon}
        </span>
      </div>
      <div className="mt-2.5">
        <p className="text-2xl font-bold tracking-tight text-white tabular-nums">
          {value}
        </p>
        {subtitle && (
          <p className="mt-1 text-[11px] text-slate-400 truncate" title={subtitle}>
            {subtitle}
          </p>
        )}
      </div>
    </div>
  );
}

function EmptyChartState({ message }: { message: string }) {
  return (
    <div className="h-64 flex items-center justify-center rounded-lg border border-dashed border-slate-800 text-xs text-slate-500">
      {message}
    </div>
  );
}
