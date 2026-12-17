import {
  ArrowRight,
  Brain,
  CheckCircle2,
  Clock,
  Cpu,
  GitCompare,
  Sparkles,
  X,
} from 'lucide-react';
import type { InvestigateResponse } from '../../types/incident';
import { RiskBadge } from '../ui/Badges';

interface MemoryCompareViewProps {
  withoutMemory: InvestigateResponse;
  withMemory: InvestigateResponse;
  onClose: () => void;
}

function CompareColumn({
  run,
  memoryEnabled,
  baselineConfidence,
}: {
  run: InvestigateResponse;
  memoryEnabled: boolean;
  baselineConfidence?: number;
}) {
  const { investigation, latency_ms, recalled_memories } = run;
  const topCause = investigation.root_causes[0];
  const topAction = investigation.recommended_actions[0];
  const citedKeys = Array.from(
    new Set(
      recalled_memories
        .map((m) => m.explainability?.source_incident_key)
        .filter((k): k is string => Boolean(k))
    )
  );

  const deltaPct =
    memoryEnabled &&
    typeof topCause?.confidence === 'number' &&
    typeof baselineConfidence === 'number'
      ? Math.round((topCause.confidence - baselineConfidence) * 100)
      : null;

  return (
    <div
      className={`rounded-xl border p-5 space-y-4 ${
        memoryEnabled
          ? 'border-cyan-500/45 bg-gradient-to-b from-cyan-950/25 via-slate-900/90 to-slate-950/90 shadow-lg shadow-cyan-950/20'
          : 'border-slate-700/80 bg-slate-900/80'
      }`}
    >
      {/* Header Label */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border ${
              memoryEnabled
                ? 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40'
                : 'bg-slate-800 text-slate-300 border-slate-700'
            }`}
          >
            <Brain className="w-3.5 h-3.5" />
            {memoryEnabled ? 'Memory: ON (Hindsight Recall)' : 'Memory: OFF (Stateless)'}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono text-slate-400">
          <span className="inline-flex items-center gap-1">
            <Clock className="w-3 h-3" />
            {latency_ms.total} ms
          </span>
          <span className="px-2 py-0.5 rounded bg-slate-800/80 text-slate-300">
            {recalled_memories.length} memories
          </span>
        </div>
      </div>

      {/* Metrics Strip */}
      <div className="grid grid-cols-3 gap-2 text-center">
        <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">
            Top Confidence
          </p>
          <p className="mt-1 text-base font-bold text-white">
            {topCause ? `${Math.round(topCause.confidence * 100)}%` : 'N/A'}
            {deltaPct !== null && deltaPct !== 0 && (
              <span
                className={`ml-1.5 text-[11px] font-semibold ${
                  deltaPct > 0 ? 'text-emerald-400' : 'text-amber-400'
                }`}
              >
                ({deltaPct > 0 ? `+${deltaPct}%` : `${deltaPct}%`})
              </span>
            )}
          </p>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">
            Time to Hypothesis
          </p>
          <p className="mt-1 text-base font-bold text-white">
            {latency_ms.total} ms
          </p>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-2.5">
          <p className="text-[10px] uppercase tracking-wider text-slate-400">
            Memories Cited
          </p>
          <p className="mt-1 text-base font-bold text-cyan-300">
            {recalled_memories.length}
          </p>
        </div>
      </div>

      {/* Summary */}
      <div className="space-y-1">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          AI Summary
        </p>
        <p className="text-xs text-slate-200 leading-relaxed">
          {investigation.summary}
        </p>
      </div>

      {/* Hypotheses */}
      <div className="space-y-2">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Root-Cause Hypotheses ({investigation.root_causes.length})
        </p>
        <div className="space-y-2">
          {investigation.root_causes.map((hc, idx) => (
            <div
              key={idx}
              className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-1.5"
            >
              <div className="flex items-start justify-between gap-2">
                <p className="text-xs font-medium text-white leading-snug">
                  {idx + 1}. {hc.cause}
                </p>
                <span className="shrink-0 font-mono text-xs font-semibold text-cyan-300">
                  {Math.round(hc.confidence * 100)}%
                </span>
              </div>
              {hc.evidence.length > 0 && (
                <p className="text-[11px] text-slate-400 leading-snug">
                  Evidence: {hc.evidence[0]}
                </p>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Cited Memories (if any) */}
      {memoryEnabled && (
        <div className="space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-cyan-400">
            Historical Incidents Recalled
          </p>
          {citedKeys.length > 0 ? (
            <div className="flex flex-wrap gap-1.5">
              {citedKeys.map((key) => (
                <span
                  key={key}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 font-mono text-[11px]"
                >
                  <CheckCircle2 className="w-3 h-3" />
                  {key}
                </span>
              ))}
            </div>
          ) : (
            <p className="text-xs text-slate-400">
              {recalled_memories.length > 0
                ? `${recalled_memories.length} historical memory snippet(s) evaluated.`
                : 'No matching historical memories returned by Hindsight.'}
            </p>
          )}
        </div>
      )}

      {/* Primary Recommended Fix */}
      {topAction && (
        <div className="space-y-1.5">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Top Recommended Action (Advisory)
          </p>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 space-y-1.5">
            <div className="flex items-start justify-between gap-2">
              <p className="text-xs font-medium text-emerald-200">
                {topAction.action}
              </p>
              <RiskBadge risk={topAction.risk} />
            </div>
            <p className="text-[11px] text-slate-400">{topAction.reason}</p>
          </div>
        </div>
      )}

      <div className="flex items-center justify-between text-[11px] text-slate-500 pt-1">
        <span className="inline-flex items-center gap-1 font-mono">
          <Cpu className="w-3 h-3" />
          {investigation.model_used}
        </span>
        <span>Hindsight: {run.providers.hindsight.status}</span>
      </div>
    </div>
  );
}

export function MemoryCompareView({
  withoutMemory,
  withMemory,
  onClose,
}: MemoryCompareViewProps) {
  const offConf = withoutMemory.investigation.root_causes[0]?.confidence ?? 0;
  const onConf = withMemory.investigation.root_causes[0]?.confidence ?? 0;
  const confDelta = Math.round((onConf - offConf) * 100);

  const offTopCause = withoutMemory.investigation.root_causes[0]?.cause ?? '';
  const onTopCause = withMemory.investigation.root_causes[0]?.cause ?? '';
  const hypothesisChanged =
    offTopCause.trim().toLowerCase() !== onTopCause.trim().toLowerCase();

  const offTopAction =
    withoutMemory.investigation.recommended_actions[0]?.action ?? '';
  const onTopAction =
    withMemory.investigation.recommended_actions[0]?.action ?? '';
  const fixChanged =
    offTopAction.trim().toLowerCase() !== onTopAction.trim().toLowerCase();

  const citedIncidents = Array.from(
    new Set(
      withMemory.recalled_memories
        .map((m) => m.explainability?.source_incident_key)
        .filter((k): k is string => Boolean(k))
    )
  );

  return (
    <section className="rounded-2xl border border-cyan-500/40 bg-[#081022] p-5 sm:p-6 shadow-2xl shadow-cyan-950/30 space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="inline-flex items-center gap-2 px-2.5 py-0.5 rounded-full bg-cyan-500/15 border border-cyan-500/30 text-cyan-300 text-xs font-medium">
            <GitCompare className="w-3.5 h-3.5" />
            Memory ON vs Memory OFF Side-by-Side Comparison
          </div>
          <h3 className="text-base font-bold text-white">
            How Hindsight Operational Memory Changed This Investigation
          </h3>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-700 bg-slate-900 text-xs text-slate-300 hover:text-white cursor-pointer"
          aria-label="Close memory comparison view"
        >
          <X className="w-3.5 h-3.5" />
          Close Comparison
        </button>
      </div>

      {/* What Changed Highlight Strip */}
      <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-4 space-y-2.5">
        <div className="flex items-center gap-2 text-xs font-semibold text-emerald-300">
          <Sparkles className="w-4 h-4" />
          What Changed Because of Memory
        </div>
        <ul className="grid grid-cols-1 md:grid-cols-2 gap-2 text-xs text-slate-200">
          <li className="flex items-start gap-2">
            <ArrowRight className="w-3.5 h-3.5 text-cyan-400 shrink-0 mt-0.5" />
            <span>
              <strong>Memories Recalled:</strong>{' '}
              {withMemory.recalled_memories.length > 0
                ? `${withMemory.recalled_memories.length} historical memory match(es)${
                    citedIncidents.length > 0
                      ? ` (${citedIncidents.join(', ')})`
                      : ''
                  } vs 0 without memory.`
                : '0 matching memories found in Hindsight bank; both runs used current incident telemetry only.'}
            </span>
          </li>
          <li className="flex items-start gap-2">
            <ArrowRight className="w-3.5 h-3.5 text-cyan-400 shrink-0 mt-0.5" />
            <span>
              <strong>Confidence Shift:</strong>{' '}
              {confDelta === 0
                ? `Top hypothesis confidence remained at ${Math.round(onConf * 100)}%.`
                : `Top hypothesis confidence ${
                    confDelta > 0 ? 'increased' : 'shifted'
                  } by ${confDelta > 0 ? `+${confDelta}` : confDelta} percentage points (${Math.round(
                    offConf * 100
                  )}% -> ${Math.round(onConf * 100)}%).`}
            </span>
          </li>
          <li className="flex items-start gap-2">
            <ArrowRight className="w-3.5 h-3.5 text-cyan-400 shrink-0 mt-0.5" />
            <span>
              <strong>Primary Hypothesis:</strong>{' '}
              {hypothesisChanged
                ? 'Memory updated the top ranked root-cause hypothesis with historical context.'
                : 'Top hypothesis remained consistent; memory provided corroborating evidence.'}
            </span>
          </li>
          <li className="flex items-start gap-2">
            <ArrowRight className="w-3.5 h-3.5 text-cyan-400 shrink-0 mt-0.5" />
            <span>
              <strong>Recommended Remediation:</strong>{' '}
              {fixChanged
                ? 'Memory tailored the top recommended action toward past verified fixes.'
                : 'Recommended action remained consistent across both runs.'}
            </span>
          </li>
        </ul>
      </div>

      {/* Side-by-Side Columns */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <CompareColumn run={withoutMemory} memoryEnabled={false} />
        <CompareColumn
          run={withMemory}
          memoryEnabled={true}
          baselineConfidence={offConf}
        />
      </div>
    </section>
  );
}
