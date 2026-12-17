import { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Cpu,
  Database,
  FileSearch,
  Loader2,
  MessageSquare,
  RefreshCw,
  ShieldCheck,
  SkipForward,
  Sparkles,
} from 'lucide-react';
import { getIncidentActivity, getInvestigationActivity } from '../../api/client';
import type {
  ActivityEventStatus,
  ActivityEventType,
  AgentActivityEvent,
} from '../../types/incident';

interface AgentActivityTimelineProps {
  incidentId: number;
  investigationId?: number | null;
  isLive?: boolean;
  refreshTrigger?: number;
}

const POLL_INTERVAL_MS = 1800;

function formatTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function getStageIcon(eventType: ActivityEventType) {
  switch (eventType) {
    case 'incident_received':
      return Activity;
    case 'input_sanitized':
      return ShieldCheck;
    case 'memory_recall_started':
    case 'memory_recall_completed':
    case 'memory_retained':
      return Database;
    case 'memory_ranking_completed':
    case 'evidence_correlation_completed':
      return FileSearch;
    case 'groq_analysis_started':
    case 'groq_analysis_completed':
      return Cpu;
    case 'recommendation_generated':
      return Sparkles;
    case 'engineer_feedback_received':
      return MessageSquare;
    case 'resolution_verified':
      return Brain;
    case 'investigation_failed':
      return AlertTriangle;
    default:
      return Activity;
  }
}

function getStatusBadgeClasses(status: ActivityEventStatus): string {
  switch (status) {
    case 'success':
      return 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300';
    case 'running':
      return 'border-cyan-500/40 bg-cyan-500/15 text-cyan-200';
    case 'skipped':
      return 'border-slate-600/60 bg-slate-800/70 text-slate-300';
    case 'failed':
      return 'border-red-500/35 bg-red-500/10 text-red-300';
  }
}

function getNodeRingClasses(status: ActivityEventStatus): string {
  switch (status) {
    case 'success':
      return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300';
    case 'running':
      return 'border-cyan-400/60 bg-cyan-500/20 text-cyan-200';
    case 'skipped':
      return 'border-slate-700 bg-slate-900 text-slate-400';
    case 'failed':
      return 'border-red-500/50 bg-red-500/15 text-red-300';
  }
}

function StatusGlyph({ status }: { status: ActivityEventStatus }) {
  switch (status) {
    case 'success':
      return <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />;
    case 'running':
      return <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-300" />;
    case 'skipped':
      return <SkipForward className="h-3.5 w-3.5 text-slate-400" />;
    case 'failed':
      return <AlertTriangle className="h-3.5 w-3.5 text-red-400" />;
  }
}

export function AgentActivityTimeline({
  incidentId,
  investigationId = null,
  isLive = false,
  refreshTrigger = 0,
}: AgentActivityTimelineProps) {
  const [events, setEvents] = useState<AgentActivityEvent[]>([]);
  const [totalEvents, setTotalEvents] = useState<number>(0);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedIds, setExpandedIds] = useState<Record<number, boolean>>({});
  const [page, setPage] = useState<number>(1);
  const [hasNext, setHasNext] = useState<boolean>(false);

  const applyActivityResponse = (
    response: Awaited<ReturnType<typeof getIncidentActivity>>,
    append: boolean
  ) => {
    setEvents((prev) => (append ? [...prev, ...response.items] : response.items));
    setTotalEvents(response.pagination.total);
    setPage(response.pagination.page);
    setHasNext(response.pagination.has_next);
    setError(null);
  };

  const requestActivity = (targetPage: number, signal?: AbortSignal) =>
    investigationId != null
      ? getInvestigationActivity(incidentId, investigationId, {
          page: targetPage,
          per_page: 50,
          signal,
        })
      : getIncidentActivity(incidentId, {
          page: targetPage,
          per_page: 50,
          signal,
        });

  // Initial load & refresh on prop change
  useEffect(() => {
    const controller = new AbortController();

    async function loadInitialActivity() {
      try {
        const response =
          investigationId != null
            ? await getInvestigationActivity(incidentId, investigationId, {
                page: 1,
                per_page: 50,
                signal: controller.signal,
              })
            : await getIncidentActivity(incidentId, {
                page: 1,
                per_page: 50,
                signal: controller.signal,
              });

        if (controller.signal.aborted) return;
        setEvents(response.items);
        setTotalEvents(response.pagination.total);
        setPage(response.pagination.page);
        setHasNext(response.pagination.has_next);
        setError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : 'Unable to load agent activity timeline.'
        );
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    void loadInitialActivity();
    return () => controller.abort();
  }, [incidentId, investigationId, refreshTrigger]);

  // Lightweight live polling ONLY while investigation is actively running
  useEffect(() => {
    if (!isLive) return undefined;

    let activeController: AbortController | null = null;
    const timerId = window.setInterval(() => {
      activeController?.abort();
      const currentController = new AbortController();
      activeController = currentController;

      const req =
        investigationId != null
          ? getInvestigationActivity(incidentId, investigationId, {
              page: 1,
              per_page: 50,
              signal: currentController.signal,
            })
          : getIncidentActivity(incidentId, {
              page: 1,
              per_page: 50,
              signal: currentController.signal,
            });

      req
        .then((response) => {
          if (currentController.signal.aborted) return;
          setEvents(response.items);
          setTotalEvents(response.pagination.total);
          setPage(response.pagination.page);
          setHasNext(response.pagination.has_next);
          setError(null);
        })
        .catch((err) => {
          if (currentController.signal.aborted) return;
          // Keep previously displayed timeline events visible on transient polling failures
          setError(
            err instanceof Error
              ? `Live polling interrupted: ${err.message}`
              : 'Live polling interrupted.'
          );
        });
    }, POLL_INTERVAL_MS);

    return () => {
      window.clearInterval(timerId);
      activeController?.abort();
    };
  }, [incidentId, investigationId, isLive]);

  const handleManualRefresh = () => {
    setLoading(true);
    const controller = new AbortController();
    requestActivity(1, controller.signal)
      .then((response) => applyActivityResponse(response, false))
      .catch((err) => {
        setError(
          err instanceof Error ? err.message : 'Unable to refresh agent activity.'
        );
      })
      .finally(() => {
        setLoading(false);
      });
  };

  const handleLoadMore = () => {
    const controller = new AbortController();
    requestActivity(page + 1, controller.signal)
      .then((response) => applyActivityResponse(response, true))
      .catch((err) => {
        setError(
          err instanceof Error ? err.message : 'Unable to load additional activity events.'
        );
      });
  };

  const toggleMetadata = (id: number) => {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <section
      aria-label="Agent Activity Timeline"
      className="rounded-2xl border border-slate-800/90 bg-slate-950/70 p-5 shadow-lg shadow-slate-950/50"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 pb-4">
        <div className="flex items-center gap-2.5">
          <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-cyan-500/30 bg-cyan-500/10 text-cyan-300">
            <Activity className="h-4 w-4" />
          </span>
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Agent Activity Timeline
            </h3>
            <p className="text-xs text-slate-400">
              Persisted execution stages ({totalEvents} recorded event
              {totalEvents === 1 ? '' : 's'})
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isLive ? (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-200">
              <Loader2 className="h-3 w-3 animate-spin" />
              Live updates active
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-700 bg-slate-900/90 px-2.5 py-1 text-xs text-slate-400">
              <Clock className="h-3 w-3" />
              Persisted audit trail
            </span>
          )}
          <button
            type="button"
            onClick={handleManualRefresh}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition hover:border-slate-600 hover:bg-slate-800"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="mt-3 flex items-center gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-400" />
          <span>{error}</span>
        </div>
      )}

      {loading && events.length === 0 ? (
        <div className="mt-4 space-y-3" aria-busy="true">
          {[1, 2, 3].map((row) => (
            <div
              key={row}
              className="h-16 animate-pulse rounded-xl border border-slate-800/70 bg-slate-900/50"
            />
          ))}
        </div>
      ) : events.length === 0 ? (
        <div className="mt-4 rounded-xl border border-dashed border-slate-800 bg-slate-900/30 p-6 text-center">
          <p className="text-sm font-medium text-slate-300">
            No persisted agent execution events yet
          </p>
          <p className="mt-1 text-xs text-slate-500">
            Run an AI investigation or submit an engineer resolution to record real-time execution telemetry.
          </p>
        </div>
      ) : (
        <ol className="relative mt-5 space-y-4 border-l border-slate-800 pl-6">
          {events.map((event) => {
            const Icon = getStageIcon(event.event_type);
            const hasMeta =
              event.metadata && Object.keys(event.metadata).length > 0;
            const isExpanded = Boolean(expandedIds[event.id]);

            return (
              <li key={event.id} className="relative">
                <span
                  className={`absolute -left-[35px] top-1 flex h-6 w-6 items-center justify-center rounded-full border ${getNodeRingClasses(
                    event.status
                  )}`}
                >
                  <Icon className="h-3.5 w-3.5" />
                </span>

                <div className="rounded-xl border border-slate-800/80 bg-slate-900/55 p-3.5 transition hover:border-slate-700/90">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-medium text-slate-100">
                          {event.event_title}
                        </span>
                        <span
                          className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${getStatusBadgeClasses(
                            event.status
                          )}`}
                        >
                          <StatusGlyph status={event.status} />
                          {event.status}
                        </span>
                        {event.duration_ms !== null && (
                          <span className="rounded-md border border-slate-700/70 bg-slate-950/70 px-1.5 py-0.5 font-mono text-[11px] text-slate-300">
                            {event.duration_ms} ms
                          </span>
                        )}
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-slate-300">
                        {event.description}
                      </p>
                    </div>

                    <div className="flex shrink-0 flex-col items-end gap-1 text-right">
                      <span className="font-mono text-[11px] text-slate-400">
                        {formatTimestamp(event.created_at)}
                      </span>
                      <span className="text-[10px] uppercase tracking-wider text-slate-500">
                        {event.agent_name}
                      </span>
                    </div>
                  </div>

                  {hasMeta && (
                    <div className="mt-2.5">
                      <button
                        type="button"
                        onClick={() => toggleMetadata(event.id)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-cyan-300/90 transition hover:text-cyan-200"
                      >
                        {isExpanded ? (
                          <ChevronDown className="h-3.5 w-3.5" />
                        ) : (
                          <ChevronRight className="h-3.5 w-3.5" />
                        )}
                        {isExpanded ? 'Hide safe metadata' : 'Inspect safe metadata'}
                      </button>

                      {isExpanded && (
                        <pre className="mt-2 overflow-x-auto rounded-lg border border-slate-800 bg-slate-950/90 p-2.5 font-mono text-[11px] text-slate-300">
                          {JSON.stringify(event.metadata, null, 2)}
                        </pre>
                      )}
                    </div>
                  )}
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {hasNext && (
        <div className="mt-4 flex justify-center">
          <button
            type="button"
            onClick={handleLoadMore}
            className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
          >
            Load older events
          </button>
        </div>
      )}
    </section>
  );
}
