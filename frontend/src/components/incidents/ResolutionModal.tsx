import { useState, type FormEvent } from 'react';
import { CheckCircle2, Loader2, ShieldCheck, X } from 'lucide-react';
import type { ResolveIncidentPayload } from '../../types/incident';

interface ResolutionModalProps {
  isOpen: boolean;
  incidentKey: string;
  initialRootCause?: string;
  initialVerifier?: string;
  submitting: boolean;
  error: string | null;
  onClose: () => void;
  onSubmit: (payload: ResolveIncidentPayload) => Promise<void>;
}

export function ResolutionModal({
  isOpen,
  incidentKey,
  initialRootCause = '',
  initialVerifier = '',
  submitting,
  error,
  onClose,
  onSubmit,
}: ResolutionModalProps) {
  const [confirmedRootCause, setConfirmedRootCause] = useState(initialRootCause);
  const [fixApplied, setFixApplied] = useState('');
  const [preventionNotes, setPreventionNotes] = useState('');
  const [verifiedBy, setVerifiedBy] = useState(initialVerifier);
  const [topHypothesisFeedback, setTopHypothesisFeedback] = useState<
    'yes' | 'no' | 'skip'
  >('yes');
  const [localError, setLocalError] = useState<string | null>(null);

  if (!isOpen) return null;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLocalError(null);

    if (confirmedRootCause.trim().length < 5) {
      setLocalError('Confirmed root cause must be at least 5 characters.');
      return;
    }
    if (fixApplied.trim().length < 5) {
      setLocalError('Fix applied must be at least 5 characters.');
      return;
    }
    if (verifiedBy.trim().length < 2) {
      setLocalError('Verified by must be at least 2 characters.');
      return;
    }

    await onSubmit({
      confirmed_root_cause: confirmedRootCause.trim(),
      fix_applied: fixApplied.trim(),
      prevention_notes: preventionNotes.trim() || undefined,
      verified_by: verifiedBy.trim(),
      top_hypothesis_correct:
        topHypothesisFeedback === 'skip'
          ? null
          : topHypothesisFeedback === 'yes',
    });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-xs">
      <div className="w-full max-w-xl rounded-xl border border-slate-700 bg-[#0b1324] shadow-2xl shadow-black/60 overflow-hidden">
        <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="h-5 w-5 text-emerald-400" />
            <div>
              <h2 className="text-sm font-semibold text-white">
                Confirm Verified Resolution ({incidentKey})
              </h2>
              <p className="text-xs text-slate-400">
                Only engineer-verified fixes are persisted to Hindsight Cloud memory.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            className="text-slate-400 hover:text-white p-1 cursor-pointer"
            aria-label="Close resolution modal"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="p-5 space-y-4">
          {(localError || error) && (
            <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-200">
              {localError || error}
            </div>
          )}

          <div>
            <label
              htmlFor="res-root-cause"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Confirmed Root Cause <span className="text-red-400">*</span>
            </label>
            <textarea
              id="res-root-cause"
              required
              rows={3}
              value={confirmedRootCause}
              onChange={(e) => setConfirmedRootCause(e.target.value)}
              placeholder="State the verified cause confirmed by logs, metrics, or traces..."
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
            />
          </div>

          <div>
            <label
              htmlFor="res-fix"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Fix Applied <span className="text-red-400">*</span>
            </label>
            <textarea
              id="res-fix"
              required
              rows={3}
              value={fixApplied}
              onChange={(e) => setFixApplied(e.target.value)}
              placeholder="Describe the exact remediation applied and verified in production/staging..."
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
            />
          </div>

          <div>
            <label
              htmlFor="res-prevention"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Prevention Notes <span className="text-slate-500">(optional)</span>
            </label>
            <textarea
              id="res-prevention"
              rows={2}
              value={preventionNotes}
              onChange={(e) => setPreventionNotes(e.target.value)}
              placeholder="Alerts, runbook updates, or safeguards added to prevent recurrence..."
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
            />
          </div>

          <div>
            <label
              htmlFor="res-verifier"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Verified By <span className="text-red-400">*</span>
            </label>
            <input
              id="res-verifier"
              type="text"
              required
              value={verifiedBy}
              onChange={(e) => setVerifiedBy(e.target.value)}
              placeholder="e.g., gopi.sre"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-emerald-500"
            />
          </div>

          <fieldset className="space-y-2">
            <legend className="block text-xs font-medium text-slate-300">
              Was the AI&apos;s top hypothesis accurate?{' '}
              <span className="text-slate-500">(improves future recall ranking)</span>
            </legend>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
              <button
                type="button"
                onClick={() => setTopHypothesisFeedback('yes')}
                className={`px-3 py-2 rounded-lg border font-medium text-left cursor-pointer transition-colors ${
                  topHypothesisFeedback === 'yes'
                    ? 'bg-emerald-500/15 border-emerald-500/45 text-emerald-200'
                    : 'bg-slate-950 border-slate-800 text-slate-400 hover:text-white'
                }`}
              >
                Yes — Accurate
              </button>
              <button
                type="button"
                onClick={() => setTopHypothesisFeedback('no')}
                className={`px-3 py-2 rounded-lg border font-medium text-left cursor-pointer transition-colors ${
                  topHypothesisFeedback === 'no'
                    ? 'bg-amber-500/15 border-amber-500/45 text-amber-200'
                    : 'bg-slate-950 border-slate-800 text-slate-400 hover:text-white'
                }`}
              >
                No — Missed cause
              </button>
              <button
                type="button"
                onClick={() => setTopHypothesisFeedback('skip')}
                className={`px-3 py-2 rounded-lg border font-medium text-left cursor-pointer transition-colors ${
                  topHypothesisFeedback === 'skip'
                    ? 'bg-slate-800 border-slate-600 text-white'
                    : 'bg-slate-950 border-slate-800 text-slate-400 hover:text-white'
                }`}
              >
                Not evaluated
              </button>
            </div>
          </fieldset>

          <div className="pt-2 flex items-center justify-end gap-3 border-t border-slate-800">
            <button
              type="button"
              onClick={onClose}
              disabled={submitting}
              className="px-4 py-2 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-50 cursor-pointer"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Saving &amp; Syncing...
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Confirm Resolution
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
