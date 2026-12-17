import { Link } from 'react-router-dom';
import { AlertTriangle, CheckCircle2, Link2, Repeat, ShieldAlert } from 'lucide-react';
import type { ProactivePattern } from '../../types/incident';

export function ProactivePatternBanner({
  pattern,
}: {
  pattern: ProactivePattern;
}) {
  return (
    <section
      aria-label="Proactive recurring pattern detected"
      className="rounded-xl border border-amber-500/45 bg-gradient-to-r from-amber-500/12 via-orange-500/8 to-slate-900/90 p-4 sm:p-5 shadow-lg shadow-amber-950/20 space-y-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-3">
          <div className="h-9 w-9 rounded-lg bg-amber-500/20 border border-amber-500/40 flex items-center justify-center text-amber-300 shrink-0 mt-0.5">
            <Repeat className="h-4 w-4" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h3 className="text-sm font-bold text-amber-200">
                Recurring pattern detected
              </h3>
              <span className="px-2.5 py-0.5 rounded-full bg-amber-500/20 text-amber-200 border border-amber-500/40 text-[11px] font-semibold">
                Matched {pattern.recurrence_count} past verified resolutions
              </span>
            </div>
            <p className="text-xs text-slate-200 mt-1 leading-relaxed">
              Historical verified root cause:{' '}
              <strong className="text-white">{pattern.matched_root_cause}</strong>
            </p>
          </div>
        </div>

        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-950/80 border border-amber-500/35 text-[11px] font-medium text-amber-300">
          <ShieldAlert className="h-3.5 w-3.5" />
          Advisory only · Engineer confirmation required
        </span>
      </div>

      {/* Matching Incident IDs */}
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-amber-300/90">
          Matching Incidents:
        </span>
        {pattern.matching_incidents.map((inc) => (
          <Link
            key={inc.incident_id}
            to={`/incidents/${inc.incident_id}`}
            className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md bg-slate-950/80 border border-cyan-500/35 text-cyan-300 font-mono text-[11px] hover:bg-cyan-500/15"
            title={inc.title}
          >
            <Link2 className="w-3 h-3" />
            {inc.incident_key} ({inc.service_name})
          </Link>
        ))}
      </div>

      {/* Historical Fix(es) That Worked */}
      {pattern.historical_fixes.length > 0 && (
        <div className="rounded-lg border border-slate-800/90 bg-slate-950/75 p-3 space-y-2 text-xs">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400 flex items-center gap-1.5">
            <CheckCircle2 className="h-3.5 w-3.5" />
            Historical Fix That Worked (Verify Before Applying)
          </p>
          <ul className="space-y-1.5">
            {pattern.historical_fixes.slice(0, 3).map((fix, idx) => (
              <li key={idx} className="text-slate-200 leading-relaxed flex items-start gap-2">
                <AlertTriangle className="h-3.5 w-3.5 text-amber-400 shrink-0 mt-0.5" />
                <span>
                  {fix.fix_applied}{' '}
                  {fix.incident_key && (
                    <span className="font-mono text-[11px] text-cyan-300">
                      [{fix.incident_key} · verified by {fix.verified_by}]
                    </span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
