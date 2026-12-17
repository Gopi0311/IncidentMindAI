import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  BookOpen,
  Bot,
  Brain,
  CheckCircle2,
  ExternalLink,
  Info,
  Search,
  ShieldCheck,
} from 'lucide-react';
import { getIncidentDetail, getIncidents } from '../api/client';
import { ErrorBanner, LoadingState, SeverityBadge } from '../components/ui/Badges';
import type { IncidentDetail, Resolution } from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

interface VerifiedRunbook {
  incident: IncidentDetail;
  resolution: Resolution;
}

export function RunbooksPage({ refreshTick }: { refreshTick: number }) {
  const [runbooks, setRunbooks] = useState<VerifiedRunbook[]>([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [localReload, setLocalReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadVerifiedRunbooks() {
      try {
        const resolved = await getIncidents(
          { status: 'resolved', per_page: 50 },
          controller.signal
        );
        const details = await Promise.all(
          resolved.items.map((item) => getIncidentDetail(item.id, controller.signal))
        );
        const items: VerifiedRunbook[] = [];
        for (const inc of details) {
          for (const res of inc.resolutions) {
            items.push({ incident: inc, resolution: res });
          }
        }
        setRunbooks(items);
        setError(null);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(
          extractErrorMessage(err, 'Failed to load verified resolution procedures.')
        );
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void loadVerifiedRunbooks();
    return () => controller.abort();
  }, [refreshTick, localReload]);

  const filtered = runbooks.filter(({ incident, resolution }) => {
    const term = search.trim().toLowerCase();
    if (!term) return true;
    return (
      incident.incident_key.toLowerCase().includes(term) ||
      incident.service_name.toLowerCase().includes(term) ||
      incident.category.toLowerCase().includes(term) ||
      resolution.confirmed_root_cause.toLowerCase().includes(term) ||
      resolution.fix_applied.toLowerCase().includes(term)
    );
  });

  if (loading) {
    return <LoadingState message="Loading verified resolution runbooks..." />;
  }

  if (error) {
    return (
      <ErrorBanner
        title="Could not load runbooks"
        message={error}
        onRetry={() => {
          setLoading(true);
          setError(null);
          setLocalReload((n) => n + 1);
        }}
      />
    );
  }

  return (
    <div className="space-y-6">
      <div className="agent-card p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-white">
              Verified Resolution Runbooks ({runbooks.length})
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Procedures compiled exclusively from engineer-verified incident
              resolutions.
            </p>
          </div>
          <div className="relative w-full sm:w-72">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Filter by service, key, or fix..."
              className="w-full pl-9 pr-3 py-2 rounded-xl bg-slate-950 border border-slate-800 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </div>
        </div>

        <div className="rounded-xl border border-blue-500/30 bg-blue-500/10 p-3.5 flex items-start gap-2.5 text-xs text-blue-100/90">
          <Info className="h-4 w-4 text-blue-400 shrink-0 mt-0.5" />
          <p>
            IncidentMind AI never fabricates standalone runbooks or executes commands
            automatically. Each entry below links directly to a real historical incident
            and its engineer-verified remediation steps.
          </p>
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="agent-card border-dashed p-10 text-center space-y-3">
          <BookOpen className="h-8 w-8 text-cyan-400 mx-auto" />
          <h3 className="text-sm font-semibold text-white">
            {runbooks.length === 0
              ? 'No Verified Runbooks Learned Yet'
              : 'No Runbooks Match Your Filter'}
          </h3>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            {runbooks.length === 0
              ? 'Resolve an incident in the Incident Response Agent with a confirmed root cause and fix to generate your first verified runbook.'
              : 'Try clearing the search query to see all verified resolution procedures.'}
          </p>
          {runbooks.length === 0 && (
            <Link
              to="/agent"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-500 hover:bg-cyan-400 text-slate-950"
            >
              <Bot className="h-4 w-4" />
              Open Incident Response Agent
            </Link>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
          {filtered.map(({ incident, resolution }) => (
            <article
              key={resolution.id}
              className="agent-card agent-card-glow p-5 flex flex-col justify-between gap-4"
            >
              <div className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                      {incident.incident_key}
                    </span>
                    <SeverityBadge severity={incident.severity} />
                    <span className="text-xs px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-300">
                      {incident.service_name}
                    </span>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${
                      resolution.stored_in_hindsight
                        ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                    }`}
                  >
                    <Brain className="h-3 w-3" />
                    {resolution.stored_in_hindsight
                      ? 'Synced in Hindsight'
                      : 'DB Only'}
                  </span>
                </div>

                <h3 className="text-sm font-semibold text-white">{incident.title}</h3>

                <div className="space-y-2 text-xs">
                  <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-3">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 block mb-1">
                      Confirmed Root Cause
                    </span>
                    <p className="text-slate-200">{resolution.confirmed_root_cause}</p>
                  </div>

                  <div className="rounded-xl border border-emerald-500/25 bg-emerald-950/15 p-3">
                    <span className="text-[10px] font-semibold uppercase tracking-wider text-emerald-300 flex items-center gap-1 mb-1">
                      <CheckCircle2 className="h-3 w-3" />
                      Verified Resolution Procedure
                    </span>
                    <p className="text-slate-100">{resolution.fix_applied}</p>
                  </div>

                  {resolution.prevention_notes && (
                    <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-3">
                      <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1 mb-1">
                        <ShieldCheck className="h-3 w-3 text-cyan-400" />
                        Prevention Safeguard
                      </span>
                      <p className="text-slate-300">{resolution.prevention_notes}</p>
                    </div>
                  )}
                </div>
              </div>

              <div className="pt-3 border-t border-slate-800/80 flex items-center justify-between text-xs text-slate-400">
                <span>
                  Verified by <strong className="text-slate-200">{resolution.verified_by}</strong>{' '}
                  · {formatDateTime(resolution.created_at)}
                </span>
                <Link
                  to={`/incidents/${incident.id}`}
                  className="inline-flex items-center gap-1 text-cyan-300 hover:text-cyan-200 font-medium"
                >
                  Source Incident
                  <ExternalLink className="h-3 w-3" />
                </Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
