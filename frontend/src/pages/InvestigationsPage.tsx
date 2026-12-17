import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Bot,
  Brain,
  Clock,
  Cpu,
  ExternalLink,
  SearchCode,
  Sparkles,
} from 'lucide-react';
import { getIncidentDetail, getIncidents } from '../api/client';
import {
  ErrorBanner,
  LoadingState,
  SeverityBadge,
  StatusBadge,
} from '../components/ui/Badges';
import type { IncidentDetail, Investigation } from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

interface InvestigationRow {
  incident: IncidentDetail;
  investigation: Investigation;
}

export function InvestigationsPage({ refreshTick }: { refreshTick: number }) {
  const [rows, setRows] = useState<InvestigationRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [localReload, setLocalReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();

    async function loadInvestigations() {
      try {
        const list = await getIncidents({ per_page: 50 }, controller.signal);
        const details = await Promise.all(
          list.items.map((item) => getIncidentDetail(item.id, controller.signal))
        );
        const flattened: InvestigationRow[] = [];
        for (const inc of details) {
          for (const inv of inc.investigations) {
            flattened.push({ incident: inc, investigation: inv });
          }
        }
        flattened.sort(
          (a, b) =>
            new Date(b.investigation.created_at).getTime() -
            new Date(a.investigation.created_at).getTime()
        );
        setRows(flattened);
        setError(null);
      } catch (err) {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(
          extractErrorMessage(err, 'Failed to load investigation history.')
        );
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void loadInvestigations();
    return () => controller.abort();
  }, [refreshTick, localReload]);

  if (loading) {
    return <LoadingState message="Loading AI investigation history..." />;
  }

  if (error) {
    return (
      <ErrorBanner
        title="Could not load investigations"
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
      <div className="agent-card p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-base font-semibold text-white">
            AI Investigation History ({rows.length})
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Every saved investigation run, its ranked hypotheses, and recalled Hindsight
            references.
          </p>
        </div>
        <Link
          to="/agent"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold bg-cyan-500 hover:bg-cyan-400 text-slate-950 self-start sm:self-auto"
        >
          <Sparkles className="h-4 w-4" />
          New Investigation in Agent
        </Link>
      </div>

      {rows.length === 0 ? (
        <div className="agent-card border-dashed p-10 text-center space-y-3">
          <SearchCode className="h-8 w-8 text-cyan-400 mx-auto" />
          <h3 className="text-sm font-semibold text-white">
            No AI Investigations Recorded Yet
          </h3>
          <p className="text-xs text-slate-400 max-w-md mx-auto">
            Open the Incident Response Agent and run an investigation on any incident to
            populate root-cause hypotheses and recalled memory trails here.
          </p>
          <Link
            to="/agent"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-cyan-500 hover:bg-cyan-400 text-slate-950"
          >
            <Bot className="h-4 w-4" />
            Open Incident Response Agent
          </Link>
        </div>
      ) : (
        <div className="space-y-4">
          {rows.map(({ incident, investigation }) => (
            <article
              key={investigation.id}
              className="agent-card agent-card-glow p-5 space-y-4"
            >
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 border-b border-slate-800/80 pb-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-semibold px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                      {incident.incident_key}
                    </span>
                    <SeverityBadge severity={incident.severity} />
                    <StatusBadge status={incident.status} />
                    <span
                      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium border ${
                        investigation.hindsight_status === 'used'
                          ? 'bg-purple-500/15 text-purple-200 border-purple-500/35'
                          : 'bg-amber-500/15 text-amber-200 border-amber-500/35'
                      }`}
                    >
                      <Brain className="h-3 w-3" />
                      {investigation.hindsight_status === 'used'
                        ? `Hindsight Used (${investigation.recalled_memories.length} recalled)`
                        : 'Hindsight Unavailable'}
                    </span>
                  </div>
                  <h3 className="text-sm sm:text-base font-semibold text-white">
                    {incident.title}{' '}
                    <span className="text-xs font-normal text-slate-400">
                      · {incident.service_name}
                    </span>
                  </h3>
                </div>

                <div className="flex flex-wrap items-center gap-2.5 text-xs text-slate-400 shrink-0">
                  <span className="inline-flex items-center gap-1 px-2 py-1 rounded bg-slate-900 border border-slate-800">
                    <Cpu className="h-3.5 w-3.5 text-cyan-400" />
                    {investigation.model_used}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3.5 w-3.5" />
                    {formatDateTime(investigation.created_at)}
                  </span>
                  <Link
                    to={`/agent?incidentId=${incident.id}`}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-cyan-500/15 hover:bg-cyan-500/25 text-cyan-200 border border-cyan-500/35 font-medium"
                  >
                    Open in Agent
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                </div>
              </div>

              <p className="text-xs sm:text-sm text-slate-200 leading-relaxed">
                {investigation.summary}
              </p>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {/* Root Cause Hypotheses */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-2.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Root Cause Hypotheses ({investigation.root_causes.length})
                  </p>
                  <div className="space-y-2">
                    {investigation.root_causes.map((rc, idx) => (
                      <div
                        key={idx}
                        className="flex items-start justify-between gap-3 text-xs border-b border-slate-800/60 last:border-0 pb-2 last:pb-0"
                      >
                        <span className="text-slate-200">{rc.cause}</span>
                        <span className="font-semibold text-cyan-300 shrink-0">
                          {Math.round(rc.confidence * 100)}%
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Recalled Historical Memory References */}
                <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-2.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    Historical Memory References
                  </p>
                  {investigation.recalled_memories.length === 0 ? (
                    <p className="text-xs text-slate-500 italic">
                      No historical memories were recalled during this run.
                    </p>
                  ) : (
                    <ul className="space-y-2 text-xs text-slate-300">
                      {investigation.recalled_memories.slice(0, 3).map((mem, idx) => (
                        <li
                          key={mem.id ?? idx}
                          className="rounded-lg bg-slate-900/70 border border-slate-800 p-2.5 line-clamp-2"
                        >
                          {mem.text}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
