import { useEffect, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertTriangle,
  BellRing,
  Bot,
  CheckCircle2,
  Loader2,
  Radio,
  RefreshCw,
  Save,
  Send,
  Server,
  ShieldAlert,
  SlidersHorizontal,
} from 'lucide-react';
import {
  getMonitoringOverview,
  ingestTelemetry,
  updateAnomalyStatus,
  updateMonitoringConfig,
} from '../api/client';
import {
  ErrorBanner,
  LoadingState,
  SeverityBadge,
  StatusBadge,
} from '../components/ui/Badges';
import { useOrg } from '../hooks/useOrg';
import type {
  Environment,
  IngestTelemetryResponse,
  LogLevel,
  MonitoringOverviewResponse,
} from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

const ENVIRONMENTS: Environment[] = ['production', 'staging', 'development', 'qa'];
const LOG_LEVELS: LogLevel[] = ['info', 'warn', 'error', 'critical', 'fatal'];

function getServiceBadge(
  status: MonitoringOverviewResponse['service_health'][number]['status']
): string {
  switch (status) {
    case 'critical':
      return 'border-red-500/40 bg-red-500/15 text-red-300';
    case 'degraded':
      return 'border-amber-500/40 bg-amber-500/15 text-amber-300';
    case 'healthy':
      return 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300';
    case 'awaiting_telemetry':
      return 'border-slate-700 bg-slate-900 text-slate-400';
  }
}

export function MonitoringPage({ refreshTick }: { refreshTick: number }) {
  const { isAdmin, canWrite, role } = useOrg();
  const [overview, setOverview] = useState<MonitoringOverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [livePoll, setLivePoll] = useState(false);
  const [localReload, setLocalReload] = useState(0);

  // Configuration form state
  const [servicesInput, setServicesInput] = useState('');
  const [selectedEnvs, setSelectedEnvs] = useState<Environment[]>([
    'production',
    'staging',
  ]);
  const [errorSpikeThreshold, setErrorSpikeThreshold] = useState(5);
  const [criticalRepeatThreshold, setCriticalRepeatThreshold] = useState(3);
  const [frequencyThreshold, setFrequencyThreshold] = useState(8);
  const [windowMinutes, setWindowMinutes] = useState(15);
  const [autoCreateIncident, setAutoCreateIncident] = useState(true);
  const [autoInvestigate, setAutoInvestigate] = useState(false);
  const [savingConfig, setSavingConfig] = useState(false);
  const [configNotice, setConfigNotice] = useState<string | null>(null);
  const [configError, setConfigError] = useState<string | null>(null);

  // Telemetry ingestion submission form (authorized interactive test / emitter)
  const [telService, setTelService] = useState('checkout-api');
  const [telEnv, setTelEnv] = useState<Environment>('production');
  const [telLevel, setTelLevel] = useState<LogLevel>('error');
  const [telSource, setTelSource] = useState('k8s-pod-monitor');
  const [telMessage, setTelMessage] = useState('');
  const [ingesting, setIngesting] = useState(false);
  const [ingestResult, setIngestResult] = useState<IngestTelemetryResponse | null>(null);
  const [ingestError, setIngestError] = useState<string | null>(null);

  // Initial load & refresh
  useEffect(() => {
    const controller = new AbortController();

    async function fetchOverview() {
      try {
        const data = await getMonitoringOverview({}, controller.signal);
        if (controller.signal.aborted) return;
        setOverview(data);
        setServicesInput(data.config.monitored_services.join(', '));
        setSelectedEnvs(data.config.monitored_environments);
        setErrorSpikeThreshold(data.config.error_spike_threshold);
        setCriticalRepeatThreshold(data.config.critical_repeat_threshold);
        setFrequencyThreshold(data.config.frequency_threshold);
        setWindowMinutes(data.config.detection_window_minutes);
        setAutoCreateIncident(data.config.auto_create_incident);
        setAutoInvestigate(data.config.auto_investigate);
        setError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(extractErrorMessage(err, 'Failed to load live monitoring overview.'));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }

    void fetchOverview();
    return () => controller.abort();
  }, [refreshTick, localReload]);

  // Optional lightweight polling timer (only when enabled by user)
  useEffect(() => {
    if (!livePoll) return undefined;
    let currentController: AbortController | null = null;
    const timer = window.setInterval(() => {
      currentController?.abort();
      const ctrl = new AbortController();
      currentController = ctrl;
      getMonitoringOverview({}, ctrl.signal)
        .then((data) => {
          if (ctrl.signal.aborted) return;
          setOverview(data);
          setError(null);
        })
        .catch((err) => {
          if (ctrl.signal.aborted) return;
          setError(extractErrorMessage(err, 'Live monitoring refresh failed.'));
        });
    }, 4000);

    return () => {
      window.clearInterval(timer);
      currentController?.abort();
    };
  }, [livePoll]);

  const handleToggleEnv = (env: Environment) => {
    setSelectedEnvs((prev) => {
      if (prev.includes(env)) {
        return prev.length > 1 ? prev.filter((e) => e !== env) : prev;
      }
      return [...prev, env];
    });
  };

  const handleSaveConfig = async (e: FormEvent) => {
    e.preventDefault();
    setSavingConfig(true);
    setConfigError(null);
    setConfigNotice(null);

    const parsedServices = servicesInput
      .split(',')
      .map((s) => s.trim())
      .filter((s) => s.length > 0);

    try {
      await updateMonitoringConfig({
        monitored_services: parsedServices,
        monitored_environments: selectedEnvs,
        error_spike_threshold: errorSpikeThreshold,
        critical_repeat_threshold: criticalRepeatThreshold,
        frequency_threshold: frequencyThreshold,
        detection_window_minutes: windowMinutes,
        auto_create_incident: autoCreateIncident,
        auto_investigate: autoInvestigate,
      });
      setConfigNotice('Monitoring configuration saved and active immediately.');
      setLocalReload((n) => n + 1);
    } catch (err) {
      setConfigError(
        extractErrorMessage(err, 'Failed to update monitoring configuration.')
      );
    } finally {
      setSavingConfig(false);
    }
  };

  const handleSendTelemetry = async (e: FormEvent) => {
    e.preventDefault();
    if (!telMessage.trim()) {
      setIngestError('Enter an error or log message to ingest.');
      return;
    }
    setIngesting(true);
    setIngestError(null);

    try {
      const res = await ingestTelemetry({
        service_name: telService.trim(),
        environment: telEnv,
        log_level: telLevel,
        source: telSource.trim(),
        error_message: telMessage.trim(),
      });
      setIngestResult(res);
      setTelMessage('');
      setLocalReload((n) => n + 1);
    } catch (err) {
      setIngestError(extractErrorMessage(err, 'Telemetry ingestion failed.'));
    } finally {
      setIngesting(false);
    }
  };

  const handleAnomalyAction = async (
    anomalyId: number,
    nextStatus: 'acknowledged' | 'resolved'
  ) => {
    try {
      await updateAnomalyStatus(anomalyId, nextStatus);
      setLocalReload((n) => n + 1);
    } catch (err) {
      setError(extractErrorMessage(err, 'Failed to update alert status.'));
    }
  };

  if (loading && !overview) {
    return <LoadingState message="Loading live telemetry and detection state..." />;
  }

  return (
    <div className="space-y-6">
      {!canWrite && (
        <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
          Read-only access (<strong>{role}</strong>): Live monitoring visibility enabled. Telemetry ingestion and alert acknowledgement require Engineer or Admin role.
        </div>
      )}
      {error && (
        <ErrorBanner
          title="Monitoring unavailable"
          message={error}
          onRetry={() => setLocalReload((n) => n + 1)}
        />
      )}

      {/* Header controls */}
      <div className="agent-card p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-cyan-500/25">
        <div className="flex items-start gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-cyan-500/35 bg-cyan-500/15 text-cyan-300 shrink-0">
            <Radio className="h-5 w-5" />
          </span>
          <div>
            <h2 className="text-base font-semibold text-white">
              Live Telemetry &amp; Automated Incident Detection
            </h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Deterministic threshold &amp; availability rules with deduplicated incident
              creation, secret redaction, and guarded Groq triage. Resolutions always
              require human verification.
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          <button
            type="button"
            onClick={() => setLivePoll((p) => !p)}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold cursor-pointer transition ${
              livePoll
                ? 'border-cyan-500/45 bg-cyan-500/15 text-cyan-200'
                : 'border-slate-700 bg-slate-900 text-slate-300 hover:bg-slate-800'
            }`}
          >
            <Activity className={`h-3.5 w-3.5 ${livePoll ? 'animate-pulse' : ''}`} />
            {livePoll ? 'Auto-Refresh: ON (4s)' : 'Auto-Refresh: OFF'}
          </button>

          <button
            type="button"
            onClick={() => setLocalReload((n) => n + 1)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs font-semibold text-slate-200 hover:bg-slate-800 cursor-pointer"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh
          </button>
        </div>
      </div>

      {/* KPI Strip */}
      {overview && (
        <div className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className="agent-card p-4">
            <span className="text-[11px] text-slate-400">Monitored Services</span>
            <p className="mt-1 text-2xl font-bold text-white">
              {overview.summary.monitored_services_count}
            </p>
          </div>
          <div className="agent-card p-4">
            <span className="text-[11px] text-slate-400">Telemetry Events</span>
            <p className="mt-1 text-2xl font-bold text-cyan-300">
              {overview.summary.total_telemetry_events}
            </p>
          </div>
          <div className="agent-card p-4 border-red-500/25">
            <span className="text-[11px] text-slate-400">Active Alerts</span>
            <p className="mt-1 text-2xl font-bold text-red-300">
              {overview.summary.active_alerts_count}
            </p>
          </div>
          <div className="agent-card p-4 border-amber-500/25">
            <span className="text-[11px] text-slate-400">Detected Anomalies</span>
            <p className="mt-1 text-2xl font-bold text-amber-300">
              {overview.summary.total_detected_anomalies}
            </p>
          </div>
          <div className="agent-card p-4 border-emerald-500/25 col-span-2 lg:col-span-1">
            <span className="text-[11px] text-slate-400">Auto-Created Incidents</span>
            <p className="mt-1 text-2xl font-bold text-emerald-300">
              {overview.summary.auto_created_incidents_count}
            </p>
          </div>
        </div>
      )}

      {/* Service Health */}
      {overview && (
        <section className="agent-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Server className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-white">Service Health</h3>
            </div>
            <span className="text-xs text-slate-400">
              Window: {overview.config.detection_window_minutes} min
            </span>
          </div>

          {overview.service_health.length === 0 ? (
            <p className="text-xs text-slate-400 py-4 text-center">
              No telemetry received yet and no explicit service filter set. Ingest a
              telemetry event below or configure monitored services to track live health.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3">
              {overview.service_health.map((svc) => (
                <div
                  key={svc.service_name}
                  className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-white font-mono">
                      {svc.service_name}
                    </span>
                    <span
                      className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold capitalize ${getServiceBadge(
                        svc.status
                      )}`}
                    >
                      {svc.status.replace('_', ' ')}
                    </span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-[11px] text-slate-400">
                    <div>
                      Events: <strong className="text-slate-200">{svc.recent_events_in_window}</strong>
                    </div>
                    <div>
                      Errors: <strong className="text-slate-200">{svc.errors_in_window}</strong>
                    </div>
                    <div>
                      Alerts: <strong className="text-slate-200">{svc.active_alerts}</strong>
                    </div>
                  </div>
                  <p className="text-[11px] text-slate-500">
                    Last telemetry:{' '}
                    {svc.last_telemetry_at ? formatDateTime(svc.last_telemetry_at) : 'None yet'}
                  </p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Active Alerts & Detected Anomalies */}
      {overview && (
        <section className="agent-card p-5 space-y-4 border-amber-500/25">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <BellRing className="h-4 w-4 text-amber-400" />
              <h3 className="text-sm font-semibold text-white">
                Active Alerts &amp; Detected Anomalies
              </h3>
            </div>
            <span className="text-xs text-slate-400">
              {overview.active_alerts.length} active · {overview.detected_anomalies.length} total
            </span>
          </div>

          {overview.detected_anomalies.length === 0 ? (
            <p className="text-xs text-slate-400 py-4 text-center">
              No anomalies detected yet across monitored telemetry.
            </p>
          ) : (
            <div className="space-y-3">
              {overview.detected_anomalies.map((anom) => (
                <div
                  key={anom.id}
                  className="rounded-xl border border-slate-800 bg-slate-950/75 p-4 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <SeverityBadge severity={anom.severity} />
                      <span className="font-mono text-xs font-semibold text-white">
                        {anom.rule_name}
                      </span>
                      <span className="text-xs text-slate-400">
                        {anom.service_name} ({anom.environment})
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[11px] font-medium capitalize ${
                          anom.status === 'active'
                            ? 'border-red-500/35 bg-red-500/10 text-red-300'
                            : anom.status === 'acknowledged'
                            ? 'border-amber-500/35 bg-amber-500/10 text-amber-300'
                            : 'border-emerald-500/35 bg-emerald-500/10 text-emerald-300'
                        }`}
                      >
                        {anom.status}
                      </span>
                    </div>

                    <div className="flex items-center gap-2 text-xs">
                      {anom.status === 'active' && (
                        <button
                          type="button"
                          onClick={() => void handleAnomalyAction(anom.id, 'acknowledged')}
                          className="rounded-lg border border-amber-500/35 bg-amber-500/10 px-2.5 py-1 text-[11px] font-medium text-amber-200 hover:bg-amber-500/20 cursor-pointer"
                        >
                          Acknowledge
                        </button>
                      )}
                      {anom.status !== 'resolved' && (
                        <button
                          type="button"
                          onClick={() => void handleAnomalyAction(anom.id, 'resolved')}
                          className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-medium text-emerald-200 hover:bg-emerald-500/20 cursor-pointer"
                        >
                          Mark Alert Resolved
                        </button>
                      )}
                    </div>
                  </div>

                  <p className="text-xs text-slate-300">{anom.summary}</p>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400 pt-1">
                    <div className="flex flex-wrap items-center gap-3">
                      <span>Detected: {formatDateTime(anom.detected_at)}</span>
                      <span>
                        Auto-AI status:{' '}
                        <strong className="text-cyan-300">
                          {anom.auto_investigation_status}
                        </strong>
                      </span>
                      {anom.telemetry_refs.length > 0 && (
                        <span>Telemetry IDs: {anom.telemetry_refs.join(', ')}</span>
                      )}
                    </div>

                    {anom.incident && (
                      <div className="flex items-center gap-2">
                        <Link
                          to={`/incidents/${anom.incident.id}`}
                          className="text-cyan-300 hover:text-cyan-200 font-semibold"
                        >
                          {anom.incident.incident_key} ({anom.incident.status})
                        </Link>
                        <Link
                          to={`/agent?incidentId=${anom.incident.id}`}
                          className="inline-flex items-center gap-1 rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-cyan-200 hover:bg-cyan-500/20"
                        >
                          <Bot className="h-3 w-3" />
                          Inspect in Agent
                        </Link>
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Automatically Created Incidents + Investigation Status */}
      {overview && (
        <section className="agent-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <ShieldAlert className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-white">
                Automatically Created Incidents &amp; AI Investigation Status
              </h3>
            </div>
            <span className="text-xs text-slate-400">
              {overview.auto_created_incidents.length} incident(s)
            </span>
          </div>

          {overview.auto_created_incidents.length === 0 ? (
            <p className="text-xs text-slate-400 py-3 text-center">
              No incidents have been auto-created by monitoring rules yet.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400">
                  <tr>
                    <th className="py-2 pr-3">Incident</th>
                    <th className="py-2 pr-3">Service / Env</th>
                    <th className="py-2 pr-3">Severity</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Detection Rules</th>
                    <th className="py-2">AI Investigation</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {overview.auto_created_incidents.map((inc) => (
                    <tr key={inc.id} className="hover:bg-slate-900/40">
                      <td className="py-2.5 pr-3">
                        <Link
                          to={`/incidents/${inc.id}`}
                          className="font-semibold text-cyan-300 hover:text-cyan-200"
                        >
                          {inc.incident_key}
                        </Link>
                        <p className="text-slate-300 truncate max-w-xs">{inc.title}</p>
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-300">
                        {inc.service_name} ({inc.environment})
                      </td>
                      <td className="py-2.5 pr-3">
                        <SeverityBadge severity={inc.severity} />
                      </td>
                      <td className="py-2.5 pr-3">
                        <StatusBadge status={inc.status} />
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-[11px] text-slate-300">
                        {inc.triggered_rules.join(', ')}
                      </td>
                      <td className="py-2.5">
                        {inc.latest_investigation ? (
                          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300">
                            <CheckCircle2 className="h-3 w-3" />
                            Run #{inc.latest_investigation.id} ({inc.latest_investigation.model_used})
                          </span>
                        ) : (
                          <span className="text-slate-400">Awaiting investigation</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        {/* Send Telemetry Event (Authorized Endpoint Tester / Emitter) */}
        <section className="agent-card p-5 space-y-4">
          <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
            <Send className="h-4 w-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-white">
              Ingest Telemetry Event
            </h3>
          </div>

          <form onSubmit={handleSendTelemetry} className="space-y-3 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="tel-service">
                  Service Name
                </label>
                <input
                  id="tel-service"
                  type="text"
                  required
                  value={telService}
                  onChange={(e) => setTelService(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="tel-source">
                  Telemetry Source
                </label>
                <input
                  id="tel-source"
                  type="text"
                  required
                  value={telSource}
                  onChange={(e) => setTelSource(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                />
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="tel-env">
                  Environment
                </label>
                <select
                  id="tel-env"
                  value={telEnv}
                  onChange={(e) => setTelEnv(e.target.value as Environment)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                >
                  {ENVIRONMENTS.map((env) => (
                    <option key={env} value={env}>
                      {env}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="tel-level">
                  Log Level
                </label>
                <select
                  id="tel-level"
                  value={telLevel}
                  onChange={(e) => setTelLevel(e.target.value as LogLevel)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                >
                  {LOG_LEVELS.map((lvl) => (
                    <option key={lvl} value={lvl}>
                      {lvl.toUpperCase()}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label className="block text-slate-400 mb-1" htmlFor="tel-message">
                Error / Log Message
              </label>
              <textarea
                id="tel-message"
                rows={3}
                required
                placeholder="e.g. HTTP 502 Bad Gateway from upstream payment gateway (timeout 30s)"
                value={telMessage}
                onChange={(e) => setTelMessage(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
              />
            </div>

            {ingestError && (
              <p className="text-red-300 flex items-center gap-1.5">
                <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
                {ingestError}
              </p>
            )}

            {ingestResult && (
              <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-3 text-cyan-100 space-y-1">
                <p>
                  Ingested telemetry <strong>#{ingestResult.telemetry.id}</strong> (scope:{' '}
                  <code>{ingestResult.monitoring_scope}</code>, anomalies:{' '}
                  <strong>{ingestResult.anomalies_detected.length}</strong>).
                </p>
                {ingestResult.incident && (
                  <p>
                    Incident{' '}
                    <Link
                      to={`/incidents/${ingestResult.incident.id}`}
                      className="underline font-semibold"
                    >
                      {ingestResult.incident.incident_key}
                    </Link>{' '}
                    ({ingestResult.incident_created ? 'newly created' : 'deduplicated active'}).{' '}
                    Auto-AI: <code>{ingestResult.auto_investigation.status}</code>
                  </p>
                )}
              </div>
            )}

            <button
              type="submit"
              disabled={ingesting || !canWrite}
              className="inline-flex items-center gap-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 px-4 py-2 font-semibold text-white disabled:opacity-50 cursor-pointer"
            >
              {ingesting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Send className="h-3.5 w-3.5" />
              )}
              Ingest &amp; Evaluate Rules
            </button>
          </form>
        </section>

        {/* Monitoring Configuration Form */}
        <section className="agent-card p-5 space-y-4">
          <div className="flex items-center gap-2 border-b border-slate-800 pb-3">
            <SlidersHorizontal className="h-4 w-4 text-purple-400" />
            <h3 className="text-sm font-semibold text-white">
              Monitoring &amp; Detection Configuration
            </h3>
          </div>

          <form onSubmit={handleSaveConfig} className="space-y-3 text-xs">
            <div>
              <label className="block text-slate-400 mb-1" htmlFor="cfg-services">
                Monitored Services (comma-separated, leave blank for all services)
              </label>
              <input
                id="cfg-services"
                type="text"
                placeholder="checkout-api, auth-service, payments-worker"
                value={servicesInput}
                onChange={(e) => setServicesInput(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
              />
            </div>

            <div>
              <span className="block text-slate-400 mb-1.5">Monitored Environments</span>
              <div className="flex flex-wrap gap-2">
                {ENVIRONMENTS.map((env) => {
                  const active = selectedEnvs.includes(env);
                  return (
                    <button
                      key={env}
                      type="button"
                      onClick={() => handleToggleEnv(env)}
                      className={`rounded-lg border px-2.5 py-1 font-medium cursor-pointer transition ${
                        active
                          ? 'border-purple-500/45 bg-purple-500/20 text-purple-200'
                          : 'border-slate-700 bg-slate-950 text-slate-400 hover:text-slate-200'
                      }`}
                    >
                      {env}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="cfg-spike">
                  Error Spike
                </label>
                <input
                  id="cfg-spike"
                  type="number"
                  min={1}
                  max={10000}
                  value={errorSpikeThreshold}
                  onChange={(e) => setErrorSpikeThreshold(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="cfg-crit">
                  Critical Repeat
                </label>
                <input
                  id="cfg-crit"
                  type="number"
                  min={1}
                  max={10000}
                  value={criticalRepeatThreshold}
                  onChange={(e) => setCriticalRepeatThreshold(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="cfg-freq">
                  Frequency Limit
                </label>
                <input
                  id="cfg-freq"
                  type="number"
                  min={1}
                  max={10000}
                  value={frequencyThreshold}
                  onChange={(e) => setFrequencyThreshold(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1" htmlFor="cfg-window">
                  Window (min)
                </label>
                <input
                  id="cfg-window"
                  type="number"
                  min={1}
                  max={1440}
                  value={windowMinutes}
                  onChange={(e) => setWindowMinutes(Number(e.target.value))}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-slate-100"
                />
              </div>
            </div>

            <div className="space-y-2 pt-1">
              <label className="flex items-center gap-2.5 text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoCreateIncident}
                  onChange={(e) => setAutoCreateIncident(e.target.checked)}
                  className="rounded border-slate-700"
                />
                <span>Automatically create deduplicated incidents on anomaly trigger</span>
              </label>

              <label className="flex items-center gap-2.5 text-slate-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={autoInvestigate}
                  onChange={(e) => setAutoInvestigate(e.target.checked)}
                  className="rounded border-slate-700"
                />
                <span>
                  Automatically run Groq AI investigation for eligible critical/high
                  incidents (resolutions remain engineer-verified only)
                </span>
              </label>
            </div>

            {!isAdmin && (
              <p className="text-amber-200/90">
                Admin role required to update organization monitoring thresholds.
              </p>
            )}
            {configError && <p className="text-red-300">{configError}</p>}
            {configNotice && <p className="text-emerald-300">{configNotice}</p>}

            <button
              type="submit"
              disabled={savingConfig || !isAdmin}
              className="inline-flex items-center gap-2 rounded-xl bg-purple-600 hover:bg-purple-500 px-4 py-2 font-semibold text-white disabled:opacity-50 cursor-pointer"
            >
              {savingConfig ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Save className="h-3.5 w-3.5" />
              )}
              Save Monitoring Settings
            </button>
          </form>
        </section>
      </div>

      {/* Recent Telemetry Stream */}
      {overview && (
        <section className="agent-card p-5 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-white">
                Recent Sanitized Telemetry Stream
              </h3>
            </div>
            <span className="text-xs text-slate-400">
              Showing latest {overview.recent_telemetry.length} event(s)
            </span>
          </div>

          {overview.recent_telemetry.length === 0 ? (
            <p className="text-xs text-slate-400 py-4 text-center">
              No telemetry events recorded yet.
            </p>
          ) : (
            <div className="space-y-2">
              {overview.recent_telemetry.map((ev) => (
                <div
                  key={ev.id}
                  className="rounded-xl border border-slate-800/80 bg-slate-950/70 p-3 flex flex-wrap items-start justify-between gap-2 text-xs"
                >
                  <div className="space-y-1 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] font-bold uppercase ${
                          ev.log_level === 'critical' || ev.log_level === 'fatal'
                            ? 'bg-red-500/20 text-red-300'
                            : ev.log_level === 'error'
                            ? 'bg-orange-500/20 text-orange-300'
                            : ev.log_level === 'warn'
                            ? 'bg-amber-500/20 text-amber-300'
                            : 'bg-slate-800 text-slate-300'
                        }`}
                      >
                        {ev.log_level}
                      </span>
                      <span className="font-mono font-semibold text-slate-100">
                        {ev.service_name}
                      </span>
                      <span className="text-slate-400">({ev.environment})</span>
                      <span className="text-slate-500">via {ev.source}</span>
                      {ev.is_availability_failure && (
                        <span className="rounded-full border border-red-500/35 bg-red-500/10 px-2 py-0.5 text-[10px] text-red-300">
                          Availability Failure Signal
                        </span>
                      )}
                    </div>
                    <p className="font-mono text-[11px] text-slate-300 break-words">
                      {ev.error_message}
                    </p>
                  </div>

                  <div className="flex flex-col items-end gap-1 shrink-0 text-[11px] text-slate-500">
                    <span className="font-mono">{formatDateTime(ev.timestamp)}</span>
                    {ev.incident_id && (
                      <Link
                        to={`/incidents/${ev.incident_id}`}
                        className="text-cyan-300 hover:text-cyan-200 font-medium"
                      >
                        Linked Incident #{ev.incident_id}
                      </Link>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}
