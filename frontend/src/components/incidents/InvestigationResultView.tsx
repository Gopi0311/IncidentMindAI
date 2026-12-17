import { useState, type FormEvent } from 'react';
import {
  AlertTriangle,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  HelpCircle,
  History,
  Link2,
  ListChecks,
  Loader2,
  Network,
  Scale,
  ShieldCheck,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import { submitInvestigationFeedback } from '../../api/client';
import type {
  InvestigateResponse,
  Investigation,
  InvestigationFeedback,
  Resolution,
} from '../../types/incident';
import { extractErrorMessage, formatDateTime } from '../../utils/format';
import { RiskBadge } from '../ui/Badges';

interface InvestigationResultViewProps {
  investigation: Investigation;
  liveMeta?: InvestigateResponse | null;
  incidentId?: number;
  resolutions?: Resolution[];
  onFeedbackSaved?: () => void;
  onOpenResolveWithRootCause?: (rootCauseText: string) => void;
}

export function InvestigationResultView({
  investigation,
  liveMeta,
  incidentId,
  resolutions,
  onFeedbackSaved,
  onOpenResolveWithRootCause,
}: InvestigationResultViewProps) {
  const warnings = liveMeta?.warnings ?? [];
  const limitations = liveMeta?.limitations ?? [];
  const hindsightError = liveMeta?.providers.hindsight.error;
  const [expandedHypothesisIdx, setExpandedHypothesisIdx] = useState<number | null>(0);
  const [showExplainabilityDetails, setShowExplainabilityDetails] = useState(true);
  const [showComparisonDetails, setShowComparisonDetails] = useState(true);
  const [showCorrelationDetails, setShowCorrelationDetails] = useState(true);

  // Per-investigation feedback state keyed by investigation.id to avoid effect sync issues
  const [feedbackOverride, setFeedbackOverride] = useState<{
    invId: number;
    data: InvestigationFeedback;
  } | null>(null);
  const [savingFeedback, setSavingFeedback] = useState(false);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [feedbackSavedMsg, setFeedbackSavedMsg] = useState<string | null>(null);
  const [rootCauseDraft, setRootCauseDraft] = useState<{
    invId: number;
    text: string;
  } | null>(null);

  const activeFeedback =
    (feedbackOverride?.invId === investigation.id ? feedbackOverride.data : null) ??
    investigation.feedback ??
    null;

  const actualRootCauseInput =
    rootCauseDraft?.invId === investigation.id
      ? rootCauseDraft.text
      : activeFeedback?.actual_root_cause ?? '';

  const why = investigation.why_recommended;
  const comparison = investigation.historical_comparison;
  const confidenceMeta = investigation.confidence_assessment;
  const correlation = investigation.evidence_correlation;

  const handleRateFeedback = async (payload: {
    hypothesis_feedback?: Record<string, 'useful' | 'incorrect'>;
    recommendation_feedback?: Record<string, 'helpful' | 'not_helpful'>;
    actual_root_cause?: string;
  }) => {
    if (!incidentId) return;
    setSavingFeedback(true);
    setFeedbackError(null);
    setFeedbackSavedMsg(null);
    try {
      const res = await submitInvestigationFeedback(
        incidentId,
        investigation.id,
        payload
      );
      setFeedbackOverride({ invId: investigation.id, data: res.feedback });
      setFeedbackSavedMsg(
        'Engineer feedback saved to SQL (unverified AI hypotheses remain excluded from Hindsight memory).'
      );
      onFeedbackSaved?.();
    } catch (err) {
      setFeedbackError(
        extractErrorMessage(err, 'Failed to save investigation feedback.')
      );
    } finally {
      setSavingFeedback(false);
    }
  };

  const handleActualRootCauseSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleaned = actualRootCauseInput.trim();
    if (cleaned.length < 5) {
      setFeedbackError('Actual root cause must be at least 5 characters.');
      return;
    }
    await handleRateFeedback({ actual_root_cause: cleaned });
  };

  return (
    <div className="space-y-6">
      {/* E. Safety Warnings — Prominent Top Advisory */}
      <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 space-y-2">
        <div className="flex items-start gap-3">
          <AlertTriangle className="h-5 w-5 text-amber-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <h3 className="text-sm font-semibold text-amber-200">
              Safety Advisory: AI Hypotheses Require Human Verification
            </h3>
            <p className="text-xs text-amber-100/85 leading-relaxed">
              The findings below are AI-generated hypotheses based on supplied telemetry
              and recalled memories—not confirmed facts. Do not execute changes in
              production without engineer review and validation.
            </p>
          </div>
        </div>

        {(warnings.length > 0 || limitations.length > 0) && (
          <ul className="pl-8 space-y-1 text-xs text-amber-200/90 list-disc">
            {limitations.map((item, idx) => (
              <li key={`lim-${idx}`}>{item}</li>
            ))}
            {warnings.map((item, idx) => (
              <li key={`warn-${idx}`}>{item}</li>
            ))}
          </ul>
        )}
      </div>

      {/* A. Investigation Summary */}
      <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <Sparkles className="h-4 w-4 text-blue-400" />
            <h3 className="text-sm font-semibold text-white">
              A. Investigation Summary
            </h3>
            {investigation.memory_enabled === false ||
            investigation.hindsight_status === 'skipped' ? (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-slate-800 text-slate-300 border border-slate-700">
                <Brain className="h-3 w-3" />
                Memory: OFF
              </span>
            ) : (
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                <Brain className="h-3 w-3" />
                Memory: ON ({investigation.recalled_memories.length} recalled)
              </span>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-slate-900 border border-slate-800 text-slate-300">
              <Cpu className="h-3.5 w-3.5 text-blue-400" />
              {investigation.model_used}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5 text-slate-400" />
              {formatDateTime(investigation.created_at)}
            </span>
            {liveMeta ? (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded bg-blue-500/10 border border-blue-500/30 text-blue-300">
                Latency: {liveMeta.latency_ms.total}ms (Groq {liveMeta.latency_ms.groq}ms · Hindsight{' '}
                {liveMeta.latency_ms.hindsight}ms)
              </span>
            ) : (
              <span className="inline-flex items-center px-2 py-0.5 rounded bg-slate-900 border border-slate-800 text-slate-400">
                Saved run #{investigation.id}
                {typeof investigation.latency_ms === 'number'
                  ? ` · ${investigation.latency_ms}ms`
                  : ''}
              </span>
            )}
          </div>
        </div>
        <p className="text-sm text-slate-200 leading-relaxed">{investigation.summary}</p>
      </section>

      {/* Why Did the Agent Recommend This? (Task 6 Explainability) */}
      {(why || confidenceMeta) && (
        <section className="rounded-xl border border-cyan-500/35 bg-gradient-to-br from-[#0b152a] to-[#0b1324] p-5 shadow-lg shadow-cyan-950/20 space-y-3">
          <button
            type="button"
            onClick={() => setShowExplainabilityDetails((prev) => !prev)}
            className="w-full flex items-center justify-between gap-3 text-left cursor-pointer"
          >
            <div className="flex flex-wrap items-center gap-2">
              <HelpCircle className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-white">
                Why did the agent recommend this?
              </h3>
              {confidenceMeta && (
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-medium border capitalize ${
                    confidenceMeta.evidence_strength === 'strong'
                      ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                      : confidenceMeta.evidence_strength === 'moderate'
                        ? 'bg-blue-500/15 text-blue-300 border-blue-500/35'
                        : 'bg-amber-500/15 text-amber-300 border-amber-500/35'
                  }`}
                >
                  {confidenceMeta.evidence_strength} evidence
                </span>
              )}
              {why?.verified_resolution_influenced && (
                <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                  Influenced by Verified Resolution
                </span>
              )}
            </div>
            {showExplainabilityDetails ? (
              <ChevronUp className="h-4 w-4 text-slate-400 shrink-0" />
            ) : (
              <ChevronDown className="h-4 w-4 text-slate-400 shrink-0" />
            )}
          </button>

          {showExplainabilityDetails && (
            <div className="space-y-3 pt-2 border-t border-slate-800/80 text-xs">
              {why?.summary && (
                <p className="text-slate-200 leading-relaxed">{why.summary}</p>
              )}

              <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-blue-300">
                    Current Incident Signals
                  </p>
                  {why?.current_signals && why.current_signals.length > 0 ? (
                    <ul className="list-disc pl-4 space-y-1 text-slate-300">
                      {why.current_signals.map((sig, i) => (
                        <li key={i}>{sig}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-slate-500">Current symptom telemetry evaluated.</p>
                  )}
                </div>

                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-purple-300">
                    Historical Incidents Considered
                  </p>
                  {why?.historical_incidents_considered &&
                  why.historical_incidents_considered.length > 0 ? (
                    <ul className="space-y-1.5 text-slate-300">
                      {why.historical_incidents_considered.map((h, i) => (
                        <li key={i} className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono text-cyan-300">
                            {h.incident_key}
                          </span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                            {h.verification_status === 'engineer_verified'
                              ? 'verified'
                              : 'unverified'}
                          </span>
                          <span className="text-[10px] text-slate-400">
                            ({h.relevance_tier} match)
                          </span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-slate-400">
                      None — no relevant historical incident memories matched.
                    </p>
                  )}
                </div>

                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1.5">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                    What Evidence Is Still Missing
                  </p>
                  {why?.missing_evidence && why.missing_evidence.length > 0 ? (
                    <ul className="list-disc pl-4 space-y-1 text-amber-200/90">
                      {why.missing_evidence.map((gap, i) => (
                        <li key={i}>{gap}</li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-emerald-300/90">
                      Current telemetry and verified historical context cover core signals; confirm via validation steps below.
                    </p>
                  )}
                </div>
              </div>

              {confidenceMeta && (
                <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-cyan-300">
                      Adaptive Confidence Assessment
                    </p>
                    {confidenceMeta.calibration_status && (
                      <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 font-mono text-[10px]">
                        {confidenceMeta.calibration_status}
                      </span>
                    )}
                  </div>
                  <p className="text-slate-200">{confidenceMeta.top_confidence_reasoning}</p>
                  {confidenceMeta.factor_breakdown &&
                    confidenceMeta.factor_breakdown.length > 0 && (
                      <ul className="list-disc pl-4 space-y-0.5 text-slate-400">
                        {confidenceMeta.factor_breakdown.map((f, fIdx) => (
                          <li key={fIdx}>{f}</li>
                        ))}
                      </ul>
                    )}
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Evidence Correlation Engine Matrix (Observed Facts vs AI Inferences) */}
      {correlation && (
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-3">
          <button
            type="button"
            onClick={() => setShowCorrelationDetails((prev) => !prev)}
            className="w-full flex items-center justify-between gap-2 text-left cursor-pointer"
          >
            <div className="flex items-center gap-2">
              <Network className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-white">
                Evidence Correlation View (Observed Facts vs. Inferred Hypotheses)
              </h3>
            </div>
            {showCorrelationDetails ? (
              <ChevronUp className="h-4 w-4 text-slate-400 shrink-0" />
            ) : (
              <ChevronDown className="h-4 w-4 text-slate-400 shrink-0" />
            )}
          </button>

          {showCorrelationDetails && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-slate-800/80 text-xs">
              <div className="rounded-lg border border-slate-800 bg-slate-950/70 p-3 space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-blue-300">
                  Observed Facts (Supplied Telemetry)
                </p>
                <ul className="list-disc pl-4 space-y-1 text-slate-300">
                  {correlation.observed_facts.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>

              <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-3 space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                  Supporting Historical Correlations
                </p>
                {correlation.supporting_correlations.length > 0 ? (
                  <ul className="list-disc pl-4 space-y-1 text-slate-200">
                    {correlation.supporting_correlations.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-slate-500">
                    No corroborating historical correlations detected.
                  </p>
                )}
              </div>

              <div className="rounded-lg border border-amber-500/25 bg-amber-500/5 p-3 space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                  Contradictory Signals &amp; Differences
                </p>
                {correlation.contradictory_signals.length > 0 ? (
                  <ul className="list-disc pl-4 space-y-1 text-amber-100/90">
                    {correlation.contradictory_signals.map((item, i) => (
                      <li key={i}>{item}</li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-slate-500">No contradictory signals flagged.</p>
                )}
              </div>

              <div className="rounded-lg border border-purple-500/25 bg-purple-500/5 p-3 space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-purple-300">
                  Inferred Relationships (AI Hypotheses — Unverified)
                </p>
                <ul className="list-disc pl-4 space-y-1 text-purple-200/90">
                  {correlation.inferred_relationships.map((item, i) => (
                    <li key={i}>{item}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </section>
      )}

      {/* Historical Context Comparison: Similarities vs Differences */}
      {comparison &&
        ((comparison.similarities?.length ?? 0) > 0 ||
          (comparison.differences?.length ?? 0) > 0 ||
          comparison.notes) && (
          <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-3">
            <button
              type="button"
              onClick={() => setShowComparisonDetails((prev) => !prev)}
              className="w-full flex items-center justify-between gap-2 text-left cursor-pointer"
            >
              <div className="flex items-center gap-2">
                <Scale className="h-4 w-4 text-purple-400" />
                <h3 className="text-sm font-semibold text-white">
                  Current vs. Historical Incident Comparison
                </h3>
              </div>
              {showComparisonDetails ? (
                <ChevronUp className="h-4 w-4 text-slate-400 shrink-0" />
              ) : (
                <ChevronDown className="h-4 w-4 text-slate-400 shrink-0" />
              )}
            </button>

            {showComparisonDetails && (
              <div className="space-y-3 pt-2 border-t border-slate-800/80 text-xs">
                {comparison.notes && (
                  <p className="text-slate-300 leading-relaxed">{comparison.notes}</p>
                )}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                  <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/5 p-3 space-y-1.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                      Similarities
                    </p>
                    {comparison.similarities && comparison.similarities.length > 0 ? (
                      <ul className="list-disc pl-4 space-y-1 text-slate-200">
                        {comparison.similarities.map((item, idx) => (
                          <li key={idx}>{item}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-slate-500">No strong historical similarities detected.</p>
                    )}
                  </div>

                  <div className="rounded-lg border border-amber-500/25 bg-amber-500/5 p-3 space-y-1.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                      Differences &amp; Caveats
                    </p>
                    {comparison.differences && comparison.differences.length > 0 ? (
                      <ul className="list-disc pl-4 space-y-1 text-amber-100/90">
                        {comparison.differences.map((item, idx) => (
                          <li key={idx}>{item}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-slate-500">No structural differences flagged.</p>
                    )}
                  </div>
                </div>
              </div>
            )}
          </section>
        )}

      {/* B. Root Cause Hypotheses */}
      <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <History className="h-4 w-4 text-orange-400" />
            <h3 className="text-sm font-semibold text-white">
              B. Root Cause Hypotheses (Unconfirmed)
            </h3>
          </div>
          <span className="text-xs text-slate-400">
            {investigation.root_causes.length} hypothesis
            {investigation.root_causes.length === 1 ? '' : 'es'}
          </span>
        </div>

        <div className="space-y-3">
          {investigation.root_causes.map((rc, idx) => {
            const pct = Math.round(Math.max(0, Math.min(1, rc.confidence)) * 100);
            const isExpanded = expandedHypothesisIdx === idx;
            const currentEv = rc.supporting_current_evidence?.length
              ? rc.supporting_current_evidence
              : rc.evidence;
            const historicalEv = rc.supporting_historical_evidence ?? [];
            const againstEv = rc.evidence_against ?? [];
            const validationSteps = rc.validation_steps ?? [];

            return (
              <div
                key={idx}
                className="rounded-lg border border-slate-800 bg-slate-950/70 p-4 space-y-3"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="flex items-start gap-2.5">
                    <span className="text-xs font-mono px-2 py-0.5 rounded bg-slate-800 text-slate-300 shrink-0 mt-0.5">
                      H{idx + 1}
                    </span>
                    <div>
                      <p className="text-sm font-medium text-white">
                        {rc.title || rc.cause}
                      </p>
                      {rc.explanation && (
                        <p className="text-xs text-slate-300 mt-1 leading-relaxed">
                          {rc.explanation}
                        </p>
                      )}
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <span className="text-xs font-semibold text-blue-300">
                      {pct}% confidence
                    </span>
                    {incidentId && (
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={savingFeedback}
                          aria-label={`Mark hypothesis ${idx + 1} useful`}
                          onClick={() =>
                            void handleRateFeedback({
                              hypothesis_feedback: { [String(idx)]: 'useful' },
                            })
                          }
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] border cursor-pointer disabled:opacity-50 ${
                            activeFeedback?.hypothesis_feedback?.[String(idx)] === 'useful'
                              ? 'bg-emerald-500/20 text-emerald-200 border-emerald-500/45'
                              : 'bg-slate-900 text-slate-400 border-slate-700 hover:text-white'
                          }`}
                        >
                          <ThumbsUp className="h-3 w-3" />
                          Useful
                        </button>
                        <button
                          type="button"
                          disabled={savingFeedback}
                          aria-label={`Mark hypothesis ${idx + 1} incorrect`}
                          onClick={() =>
                            void handleRateFeedback({
                              hypothesis_feedback: { [String(idx)]: 'incorrect' },
                            })
                          }
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] border cursor-pointer disabled:opacity-50 ${
                            activeFeedback?.hypothesis_feedback?.[String(idx)] === 'incorrect'
                              ? 'bg-red-500/20 text-red-200 border-red-500/45'
                              : 'bg-slate-900 text-slate-400 border-slate-700 hover:text-white'
                          }`}
                        >
                          <ThumbsDown className="h-3 w-3" />
                          Incorrect
                        </button>
                      </div>
                    )}
                  </div>
                </div>

                <div className="w-full h-1.5 bg-slate-800 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full ${
                      pct >= 75
                        ? 'bg-orange-400'
                        : pct >= 50
                          ? 'bg-blue-400'
                          : 'bg-slate-400'
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>

                {rc.confidence_reasoning && (
                  <p className="text-xs text-blue-200/85 bg-blue-500/5 border border-blue-500/20 rounded-md px-3 py-2">
                    <strong className="text-blue-300">Confidence reasoning:</strong>{' '}
                    {rc.confidence_reasoning}
                  </p>
                )}

                <button
                  type="button"
                  onClick={() => setExpandedHypothesisIdx(isExpanded ? null : idx)}
                  className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200 cursor-pointer"
                >
                  {isExpanded ? (
                    <>
                      Hide Evidence &amp; Validation Steps
                      <ChevronUp className="h-3.5 w-3.5" />
                    </>
                  ) : (
                    <>
                      Inspect Evidence ({currentEv.length + historicalEv.length}), Caveats (
                      {againstEv.length}) &amp; Validation Steps ({validationSteps.length})
                      <ChevronDown className="h-3.5 w-3.5" />
                    </>
                  )}
                </button>

                {isExpanded && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-slate-800/80 text-xs">
                    <div className="space-y-1.5">
                      <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Supporting Current Evidence
                      </p>
                      <ul className="space-y-1 text-slate-300 list-disc pl-4">
                        {currentEv.map((ev, evIdx) => (
                          <li key={evIdx}>{ev}</li>
                        ))}
                      </ul>
                    </div>

                    {historicalEv.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-purple-300">
                          Supporting Historical Evidence
                        </p>
                        <ul className="space-y-1 text-purple-200/90 list-disc pl-4">
                          {historicalEv.map((ev, evIdx) => (
                            <li key={evIdx}>{ev}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {againstEv.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">
                          Evidence Against / Caveats
                        </p>
                        <ul className="space-y-1 text-amber-200/90 list-disc pl-4">
                          {againstEv.map((ev, evIdx) => (
                            <li key={evIdx}>{ev}</li>
                          ))}
                        </ul>
                      </div>
                    )}

                    {validationSteps.length > 0 && (
                      <div className="space-y-1.5">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-300">
                          Recommended Validation Steps (Read-Only)
                        </p>
                        <ul className="space-y-1 text-emerald-200/90 list-disc pl-4">
                          {validationSteps.map((step, sIdx) => (
                            <li key={sIdx}>{step}</li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </section>

      {/* C. Historical Memory (Hindsight) */}
      <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <Brain className="h-4 w-4 text-purple-400" />
            <h3 className="text-sm font-semibold text-white">
              C. Historical Memory (Hindsight Cloud)
            </h3>
          </div>
          <span
            className={`px-2.5 py-0.5 rounded-full text-xs font-medium border ${
              investigation.hindsight_status === 'used'
                ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/35'
                : 'bg-amber-500/15 text-amber-300 border-amber-500/35'
            }`}
          >
            {investigation.hindsight_status === 'used'
              ? `Recalled ${investigation.recalled_memories.length} memor${
                  investigation.recalled_memories.length === 1 ? 'y' : 'ies'
                }`
              : 'Hindsight Unavailable'}
          </span>
        </div>

        {investigation.hindsight_status !== 'used' ? (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-200">
            <p className="font-semibold">Historical memory recall was unavailable</p>
            <p className="mt-1 text-amber-200/85">
              {hindsightError ||
                'Hindsight Cloud could not be reached or credentials are not configured. Analysis proceeded without historical incident context.'}
            </p>
          </div>
        ) : investigation.recalled_memories.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-800 p-5 text-center text-xs text-slate-400">
            No matching historical incidents or verified fixes were found in Hindsight for
            this incident signature yet. Confirm a resolution below to teach IncidentMind AI
            for future occurrences.
          </div>
        ) : (
          <div className="space-y-3">
            {investigation.recalled_memories.map((mem, idx) => {
              const exp = mem.explainability;
              return (
                <div
                  key={mem.id ?? `mem-${idx}`}
                  className="rounded-lg border border-slate-800 bg-slate-950/70 p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-400">
                    <div className="flex flex-wrap items-center gap-2">
                      {exp?.verification_status === 'engineer_verified' ? (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-medium">
                          <CheckCircle2 className="w-3 h-3" />
                          Engineer-Verified Memory
                        </span>
                      ) : mem.type ? (
                        <span className="px-2 py-0.5 rounded bg-purple-500/15 text-purple-300 border border-purple-500/30 capitalize">
                          {mem.type}
                        </span>
                      ) : null}

                      {exp?.source_incident_key &&
                        (exp.source_incident_id ? (
                          <Link
                            to={`/incidents/${exp.source_incident_id}`}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-cyan-500/10 text-cyan-300 border border-cyan-500/30 font-mono hover:bg-cyan-500/20"
                          >
                            <Link2 className="w-3 h-3" />
                            {exp.source_incident_key}
                          </Link>
                        ) : (
                          <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-mono">
                            {exp.source_incident_key}
                          </span>
                        ))}

                      {typeof exp?.relevance_score === 'number' && (
                        <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200 font-mono">
                          Hindsight score: {(exp.relevance_score * 100).toFixed(0)}%
                        </span>
                      )}

                      {exp?.ranking && (
                        <span className="px-2 py-0.5 rounded bg-purple-500/15 text-purple-200 border border-purple-500/30 font-mono capitalize">
                          Rank #{exp.ranking.rank_position ?? idx + 1} ({exp.ranking.ranking_tier})
                        </span>
                      )}

                      {exp?.feedback_confirmed_accurate === true && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 font-medium">
                          Ranked Higher (Feedback Accurate)
                        </span>
                      )}

                      {exp?.influenced_investigation === true && (
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-blue-500/15 text-blue-300 border border-blue-500/30">
                          <Sparkles className="w-3 h-3" />
                          Influenced this analysis
                        </span>
                      )}
                      {exp?.influenced_investigation === false && (
                        <span className="px-2 py-0.5 rounded bg-slate-800/80 text-slate-400 border border-slate-700">
                          Context Reviewed (Not Cited)
                        </span>
                      )}

                      {mem.document_id && (
                        <span className="font-mono text-slate-500">
                          doc: {mem.document_id}
                        </span>
                      )}
                    </div>
                    {mem.mentioned_at && <span>{formatDateTime(mem.mentioned_at)}</span>}
                  </div>

                  {exp && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3 rounded-lg border border-slate-800/80 bg-slate-900/50 p-3 text-xs">
                      <div className="space-y-1">
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                          Why It Matched
                        </p>
                        <ul className="space-y-1 text-slate-300 list-disc list-inside">
                          {exp.match_reasons.map((reason, rIdx) => (
                            <li key={rIdx}>{reason}</li>
                          ))}
                        </ul>
                        {exp.ranking?.ranking_factors &&
                          exp.ranking.ranking_factors.length > 0 && (
                            <div className="pt-1">
                              <p className="text-[11px] font-semibold uppercase tracking-wider text-purple-300">
                                Ranking Explanation
                              </p>
                              <ul className="space-y-0.5 text-[11px] text-purple-200/85 list-disc list-inside">
                                {exp.ranking.ranking_factors.map((rf, rfIdx) => (
                                  <li key={rfIdx}>{rf}</li>
                                ))}
                              </ul>
                            </div>
                          )}
                        {exp.influence_details && (
                          <p className="text-[11px] text-blue-300/90 pt-1">
                            Investigation impact: {exp.influence_details}
                          </p>
                        )}
                        {exp.differences_from_current &&
                          exp.differences_from_current.length > 0 && (
                            <p className="text-[11px] text-amber-300/90 pt-1">
                              Differences: {exp.differences_from_current.join(' · ')}
                            </p>
                          )}
                      </div>
                      <div className="space-y-2">
                        {exp.resolution_relevance && (
                          <div>
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-cyan-400">
                              Applicability ({exp.resolution_relevance.relevance_tier})
                            </p>
                            <p className="text-slate-300">
                              {exp.resolution_relevance.rationale}
                            </p>
                          </div>
                        )}
                        {exp.historical_root_cause && (
                          <div>
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                              Historical Confirmed Root Cause
                            </p>
                            <p className="text-slate-200">{exp.historical_root_cause}</p>
                          </div>
                        )}
                        {exp.verified_resolution && (
                          <div>
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-400">
                              Verified Resolution Applied
                            </p>
                            <p className="text-emerald-200/90">{exp.verified_resolution}</p>
                          </div>
                        )}
                      </div>
                    </div>
                  )}

                  <pre className="whitespace-pre-wrap font-sans text-xs text-slate-300 leading-relaxed">
                    {mem.text}
                  </pre>

                  {mem.tags.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {mem.tags.map((tag) => (
                        <span
                          key={tag}
                          className="px-2 py-0.5 rounded text-[10px] bg-slate-800 text-slate-300"
                        >
                          #{tag}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* D. Recommended Actions */}
      <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
        <div className="flex items-center justify-between border-b border-slate-800 pb-3">
          <div className="flex items-center gap-2">
            <ListChecks className="h-4 w-4 text-emerald-400" />
            <h3 className="text-sm font-semibold text-white">
              D. Recommended Actions (Human Review Only)
            </h3>
          </div>
          <span className="text-xs text-slate-400">Manual execution only</span>
        </div>

        <div className="space-y-3">
          {investigation.recommended_actions.map((item, idx) => (
            <div
              key={idx}
              className="rounded-lg border border-slate-800 bg-slate-950/70 p-4 space-y-2"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <p className="text-sm font-medium text-white">
                  {idx + 1}. {item.action}
                </p>
                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <RiskBadge risk={item.risk} />
                  {item.requires_approval && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-blue-500/15 text-blue-300 border border-blue-500/35">
                      <ShieldCheck className="h-3 w-3" />
                      Human Approval Required
                    </span>
                  )}
                  {incidentId && (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        disabled={savingFeedback}
                        aria-label={`Mark recommendation ${idx + 1} helpful`}
                        onClick={() =>
                          void handleRateFeedback({
                            recommendation_feedback: { [String(idx)]: 'helpful' },
                          })
                        }
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] border cursor-pointer disabled:opacity-50 ${
                          activeFeedback?.recommendation_feedback?.[String(idx)] === 'helpful'
                            ? 'bg-emerald-500/20 text-emerald-200 border-emerald-500/45'
                            : 'bg-slate-900 text-slate-400 border-slate-700 hover:text-white'
                        }`}
                      >
                        <ThumbsUp className="h-3 w-3" />
                        Helpful
                      </button>
                      <button
                        type="button"
                        disabled={savingFeedback}
                        aria-label={`Mark recommendation ${idx + 1} not helpful`}
                        onClick={() =>
                          void handleRateFeedback({
                            recommendation_feedback: { [String(idx)]: 'not_helpful' },
                          })
                        }
                        className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] border cursor-pointer disabled:opacity-50 ${
                          activeFeedback?.recommendation_feedback?.[String(idx)] ===
                          'not_helpful'
                            ? 'bg-amber-500/20 text-amber-200 border-amber-500/45'
                            : 'bg-slate-900 text-slate-400 border-slate-700 hover:text-white'
                        }`}
                      >
                        <ThumbsDown className="h-3 w-3" />
                        Not Helpful
                      </button>
                    </div>
                  )}
                </div>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">{item.reason}</p>
            </div>
          ))}
        </div>
      </section>

      {/* E. Engineer Feedback & Verified Learning Loop Status */}
      {incidentId && (
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
              <h3 className="text-sm font-semibold text-white">
                Engineer Feedback &amp; Verified Learning Status
              </h3>
            </div>
            {resolutions && resolutions.some((r) => r.stored_in_hindsight) ? (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/35">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Verified Outcome Retained in Hindsight
              </span>
            ) : resolutions && resolutions.length > 0 ? (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-amber-500/15 text-amber-300 border border-amber-500/35">
                Verified in SQL (Hindsight Sync Pending)
              </span>
            ) : (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-800 text-slate-300 border border-slate-700">
                Unverified AI Run (Not Stored in Hindsight)
              </span>
            )}
          </div>

          {feedbackError && (
            <div className="rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-200">
              {feedbackError}
            </div>
          )}
          {feedbackSavedMsg && (
            <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
              {feedbackSavedMsg}
            </div>
          )}

          <form
            onSubmit={(e) => void handleActualRootCauseSubmit(e)}
            className="space-y-3 text-xs"
          >
            <div>
              <label
                htmlFor={`actual-rc-${investigation.id}`}
                className="block font-medium text-slate-300 mb-1"
              >
                Actual Root Cause Discovered (saved in SQL audit trail)
              </label>
              <textarea
                id={`actual-rc-${investigation.id}`}
                rows={2}
                value={actualRootCauseInput}
                onChange={(e) =>
                  setRootCauseDraft({
                    invId: investigation.id,
                    text: e.target.value,
                  })
                }
                placeholder="Record the actual root cause found during triage..."
                className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-xs text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
              />
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <button
                type="submit"
                disabled={savingFeedback}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 disabled:opacity-50 cursor-pointer"
              >
                {savingFeedback && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Save Actual Root Cause Feedback
              </button>

              {onOpenResolveWithRootCause && (
                <button
                  type="button"
                  onClick={() =>
                    onOpenResolveWithRootCause(
                      actualRootCauseInput.trim() ||
                        investigation.root_causes[0]?.cause ||
                        ''
                    )
                  }
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg font-semibold bg-emerald-600 hover:bg-emerald-500 text-white cursor-pointer"
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  Confirm &amp; Store Verified Resolution in Hindsight
                </button>
              )}
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
