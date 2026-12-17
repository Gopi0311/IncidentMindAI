import { AlertTriangle, CheckCircle2, Loader2, RefreshCw } from 'lucide-react';
import type { IncidentStatus, ReachabilityState, Severity } from '../../types/incident';

const SEVERITY_STYLES: Record<Severity, string> = {
  critical: 'bg-red-500/15 text-red-300 border-red-500/40',
  high: 'bg-orange-500/15 text-orange-300 border-orange-500/40',
  medium: 'bg-amber-500/15 text-amber-300 border-amber-500/35',
  low: 'bg-slate-500/15 text-slate-300 border-slate-500/35',
};

const STATUS_STYLES: Record<IncidentStatus, string> = {
  open: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  investigating: 'bg-blue-500/15 text-blue-300 border-blue-500/40',
  resolved: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
};

const RISK_STYLES: Record<'low' | 'medium' | 'high', string> = {
  low: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35',
  medium: 'bg-orange-500/15 text-orange-300 border-orange-500/35',
  high: 'bg-red-500/15 text-red-300 border-red-500/35',
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border capitalize ${SEVERITY_STYLES[severity]}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          severity === 'critical'
            ? 'bg-red-400'
            : severity === 'high'
              ? 'bg-orange-400'
              : severity === 'medium'
                ? 'bg-amber-400'
                : 'bg-slate-400'
        }`}
      />
      {severity}
    </span>
  );
}

export function StatusBadge({ status }: { status: IncidentStatus }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border capitalize ${STATUS_STYLES[status]}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          status === 'resolved'
            ? 'bg-emerald-400'
            : status === 'investigating'
              ? 'bg-blue-400 animate-pulse'
              : 'bg-amber-400'
        }`}
      />
      {status}
    </span>
  );
}

export function RiskBadge({ risk }: { risk: 'low' | 'medium' | 'high' }) {
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-[11px] font-semibold uppercase tracking-wide border ${RISK_STYLES[risk]}`}
    >
      {risk} risk
    </span>
  );
}

export function ReachabilityBadge({ state }: { state: ReachabilityState }) {
  const styles: Record<ReachabilityState, string> = {
    reachable: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
    unknown: 'bg-blue-500/15 text-blue-300 border-blue-500/40',
    not_configured: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
    unreachable: 'bg-red-500/15 text-red-300 border-red-500/40',
  };
  const labels: Record<ReachabilityState, string> = {
    reachable: 'Reachable',
    unknown: 'Configured (Not Probed)',
    not_configured: 'Not Configured',
    unreachable: 'Unreachable',
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${styles[state]}`}
    >
      {state === 'reachable' && <CheckCircle2 className="h-3.5 w-3.5" />}
      {labels[state]}
    </span>
  );
}

export function LoadingState({ message = 'Loading operational data...' }: { message?: string }) {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-live="polite"
      className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 sm:p-8 space-y-5 shadow-lg shadow-black/20"
    >
      <div className="flex items-center justify-center gap-3 text-center">
        <Loader2 className="h-5 w-5 text-cyan-400 animate-spin shrink-0" />
        <p className="text-sm font-medium text-slate-300">{message}</p>
      </div>
      <div className="space-y-3 animate-pulse">
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="h-16 rounded-lg bg-slate-800/70" />
          <div className="h-16 rounded-lg bg-slate-800/70" />
          <div className="h-16 rounded-lg bg-slate-800/70" />
        </div>
        <div className="h-24 rounded-lg bg-slate-800/50" />
      </div>
    </div>
  );
}

export function ErrorBanner({
  title = 'Unable to load data',
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="rounded-xl border border-red-500/35 bg-red-500/10 p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
      <div className="flex items-start gap-3">
        <AlertTriangle className="h-5 w-5 text-red-400 shrink-0 mt-0.5" />
        <div>
          <p className="text-sm font-semibold text-red-200">{title}</p>
          <p className="text-xs sm:text-sm text-red-300/90 mt-0.5">{message}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-red-500/20 hover:bg-red-500/30 text-red-100 border border-red-400/40 transition-colors cursor-pointer self-start sm:self-center shrink-0"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Retry
        </button>
      )}
    </div>
  );
}
