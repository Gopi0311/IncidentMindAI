import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  ChevronLeft,
  ChevronRight,
  PlusCircle,
  Search,
  Trash2,
  X,
} from 'lucide-react';
import { deleteIncident, getIncidents } from '../api/client';
import {
  ErrorBanner,
  LoadingState,
  SeverityBadge,
  StatusBadge,
} from '../components/ui/Badges';
import { useOrg } from '../hooks/useOrg';
import type { IncidentListResponse } from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

export function IncidentsPage({ refreshTick }: { refreshTick: number }) {
  const { isAdmin, canWrite } = useOrg();
  const [searchInput, setSearchInput] = useState('');
  const [queryText, setQueryText] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [severityFilter, setSeverityFilter] = useState('');
  const [serviceFilter, setServiceFilter] = useState('');
  const [page, setPage] = useState(1);

  const [data, setData] = useState<IncidentListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [localReload, setLocalReload] = useState(0);

  // Debounce keyword search slightly to avoid spamming API on every keystroke
  useEffect(() => {
    const timer = window.setTimeout(() => {
      setQueryText(searchInput.trim());
      setPage(1);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    const controller = new AbortController();

    getIncidents(
      {
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
        service: serviceFilter.trim() || undefined,
        q: queryText || undefined,
        page,
        per_page: 10,
      },
      controller.signal
    )
      .then((res) => {
        setData(res);
        setError(null);
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') return;
        setError(extractErrorMessage(err, 'Failed to fetch incidents list.'));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });

    return () => controller.abort();
  }, [
    statusFilter,
    severityFilter,
    serviceFilter,
    queryText,
    page,
    refreshTick,
    localReload,
  ]);

  const handleClearFilters = () => {
    setSearchInput('');
    setQueryText('');
    setStatusFilter('');
    setSeverityFilter('');
    setServiceFilter('');
    setPage(1);
  };

  const handleDelete = async (id: number, key: string) => {
    setActionError(null);
    setDeletingId(id);
    try {
      await deleteIncident(id, false);
      setLocalReload((n) => n + 1);
    } catch (err) {
      setActionError(
        extractErrorMessage(err, `Failed to delete incident ${key}.`)
      );
    } finally {
      setDeletingId(null);
    }
  };

  const hasFilters = Boolean(
    queryText || statusFilter || severityFilter || serviceFilter
  );

  return (
    <div className="space-y-5">
      {/* Toolbar */}
      <div className="rounded-xl border border-slate-800 bg-[#0b1324] p-4 sm:p-5 shadow-lg shadow-black/20 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-white">
              All Reported Incidents
            </h2>
            <p className="text-xs text-slate-400">
              Filter by status, severity, service, or search across titles, keys, and logs.
            </p>
          </div>
          <Link
            to="/incidents/new"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs sm:text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white transition-colors self-start sm:self-auto"
          >
            <PlusCircle className="h-4 w-4" />
            New Incident
          </Link>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="relative lg:col-span-2">
            <Search className="h-4 w-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search title, INC-0001, service, or logs..."
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>

          <select
            aria-label="Filter by severity"
            value={severityFilter}
            onChange={(e) => {
              setSeverityFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-slate-200 focus:outline-none focus:border-blue-500"
          >
            <option value="">All Severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-slate-200 focus:outline-none focus:border-blue-500"
          >
            <option value="">All Statuses</option>
            <option value="open">Open</option>
            <option value="investigating">Investigating</option>
            <option value="resolved">Resolved</option>
          </select>

          <div className="flex gap-2">
            <input
              type="text"
              value={serviceFilter}
              onChange={(e) => {
                setServiceFilter(e.target.value);
                setPage(1);
              }}
              placeholder="Service name..."
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
            />
            {hasFilters && (
              <button
                type="button"
                onClick={handleClearFilters}
                title="Clear filters"
                className="px-2.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 cursor-pointer"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>
        </div>
      </div>

      {actionError && (
        <ErrorBanner
          title="Incident action blocked"
          message={actionError}
        />
      )}

      {loading && !data ? (
        <LoadingState message="Loading incidents..." />
      ) : error ? (
        <ErrorBanner
          title="Failed to load incidents"
          message={error}
          onRetry={() => {
            setLoading(true);
            setError(null);
            setLocalReload((n) => n + 1);
          }}
        />
      ) : !data || data.items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-800 bg-[#0b1324] p-10 text-center">
          <p className="text-sm font-medium text-slate-300">
            {hasFilters
              ? 'No incidents match your current search or filter criteria.'
              : 'No incidents found in the database.'}
          </p>
          <div className="mt-4 flex items-center justify-center gap-3">
            {hasFilters && (
              <button
                type="button"
                onClick={handleClearFilters}
                className="px-3.5 py-2 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 cursor-pointer"
              >
                Reset Filters
              </button>
            )}
            {canWrite && (
              <Link
                to="/incidents/new"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white"
              >
                <PlusCircle className="h-3.5 w-3.5" />
                Report Incident
              </Link>
            )}
          </div>
        </div>
      ) : (
        <div className="rounded-xl border border-slate-800 bg-[#0b1324] shadow-lg shadow-black/20 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-800 bg-slate-900/50 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  <th className="py-3 px-4">Key</th>
                  <th className="py-3 px-4">Title</th>
                  <th className="py-3 px-4">Service</th>
                  <th className="py-3 px-4">Environment</th>
                  <th className="py-3 px-4">Severity</th>
                  <th className="py-3 px-4">Status</th>
                  <th className="py-3 px-4">Category</th>
                  <th className="py-3 px-4">Created</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80 text-sm">
                {data.items.map((inc) => (
                  <tr
                    key={inc.id}
                    className="hover:bg-slate-800/40 transition-colors"
                  >
                    <td className="py-3.5 px-4 font-mono text-xs text-blue-300 whitespace-nowrap">
                      <Link to={`/incidents/${inc.id}`} className="hover:underline">
                        {inc.incident_key}
                      </Link>
                    </td>
                    <td className="py-3.5 px-4 font-medium text-white max-w-xs truncate">
                      <Link
                        to={`/incidents/${inc.id}`}
                        className="hover:text-blue-300"
                      >
                        {inc.title}
                      </Link>
                    </td>
                    <td className="py-3.5 px-4 text-slate-300 whitespace-nowrap">
                      {inc.service_name}
                    </td>
                    <td className="py-3.5 px-4 text-xs text-slate-300 capitalize whitespace-nowrap">
                      {inc.environment}
                    </td>
                    <td className="py-3.5 px-4 whitespace-nowrap">
                      <SeverityBadge severity={inc.severity} />
                    </td>
                    <td className="py-3.5 px-4 whitespace-nowrap">
                      <StatusBadge status={inc.status} />
                    </td>
                    <td className="py-3.5 px-4 text-xs text-slate-400 capitalize whitespace-nowrap">
                      {inc.category}
                    </td>
                    <td className="py-3.5 px-4 text-xs text-slate-400 whitespace-nowrap">
                      {formatDateTime(inc.created_at)}
                    </td>
                    <td className="py-3.5 px-4 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-2">
                        <Link
                          to={`/incidents/${inc.id}`}
                          className="px-2.5 py-1 rounded text-xs font-medium bg-blue-500/15 text-blue-300 hover:bg-blue-500/25 border border-blue-500/30"
                        >
                          Inspect
                        </Link>
                        {isAdmin && (
                          <button
                            type="button"
                            disabled={deletingId === inc.id}
                            onClick={() => void handleDelete(inc.id, inc.incident_key)}
                            title={
                              inc.status === 'resolved'
                                ? 'Resolved incidents are protected from deletion'
                                : 'Delete incident'
                            }
                            className="p-1.5 rounded text-slate-400 hover:text-red-300 hover:bg-red-500/15 disabled:opacity-40 cursor-pointer"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="px-4 py-3 border-t border-slate-800 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs text-slate-400">
            <span>
              Showing page{' '}
              <strong className="text-slate-200">{data.pagination.page}</strong> of{' '}
              <strong className="text-slate-200">
                {Math.max(data.pagination.pages, 1)}
              </strong>{' '}
              ({data.pagination.total} total incidents)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={!data.pagination.has_prev}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                Previous
              </button>
              <button
                type="button"
                disabled={!data.pagination.has_next}
                onClick={() => setPage((p) => p + 1)}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-slate-900 border border-slate-700 text-slate-200 hover:bg-slate-800 disabled:opacity-40 disabled:cursor-not-allowed cursor-pointer"
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
