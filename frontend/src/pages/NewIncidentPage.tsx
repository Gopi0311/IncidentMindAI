import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Loader2, Send } from 'lucide-react';
import { createIncident } from '../api/client';
import { ErrorBanner } from '../components/ui/Badges';
import type { Environment, Severity } from '../types/incident';
import { extractErrorMessage } from '../utils/format';

export function NewIncidentPage() {
  const navigate = useNavigate();

  const [title, setTitle] = useState('');
  const [serviceName, setServiceName] = useState('');
  const [environment, setEnvironment] = useState<Environment>('production');
  const [severity, setSeverity] = useState<Severity>('high');
  const [category, setCategory] = useState('application');
  const [symptoms, setSymptoms] = useState('');
  const [errorLogs, setErrorLogs] = useState('');

  const [validationError, setValidationError] = useState<string | null>(null);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [successKey, setSuccessKey] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setValidationError(null);
    setSubmitError(null);

    if (title.trim().length < 3) {
      setValidationError('Incident title must be at least 3 characters long.');
      return;
    }
    if (serviceName.trim().length < 2) {
      setValidationError('Service name must be at least 2 characters long.');
      return;
    }
    if (symptoms.trim().length < 5) {
      setValidationError('Symptoms description must be at least 5 characters long.');
      return;
    }

    setSubmitting(true);
    try {
      const created = await createIncident({
        title: title.trim(),
        service_name: serviceName.trim(),
        environment,
        severity,
        category: category.trim() || 'application',
        symptoms: symptoms.trim(),
        error_logs: errorLogs.trim() || undefined,
      });
      setSuccessKey(created.incident_key);
      window.setTimeout(() => {
        navigate(`/incidents/${created.id}`);
      }, 350);
    } catch (err) {
      setSubmitError(extractErrorMessage(err, 'Failed to create incident.'));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-3xl mx-auto space-y-5">
      <div className="flex items-center justify-between">
        <Link
          to="/incidents"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-slate-200"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Incidents
        </Link>
      </div>

      {validationError && (
        <ErrorBanner title="Validation error" message={validationError} />
      )}
      {submitError && (
        <ErrorBanner title="Could not submit incident" message={submitError} />
      )}
      {successKey && (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 p-4 flex items-center gap-3 text-sm text-emerald-200">
          <CheckCircle2 className="h-5 w-5 text-emerald-400 shrink-0" />
          <span>
            Incident <strong>{successKey}</strong> created! Opening investigation console...
          </span>
        </div>
      )}

      <form
        onSubmit={(e) => void handleSubmit(e)}
        className="rounded-xl border border-slate-800 bg-[#0b1324] p-6 shadow-xl shadow-black/25 space-y-5"
      >
        <div>
          <h2 className="text-base font-semibold text-white">
            Create Operational Incident
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Provide observed symptoms and error logs. Secrets in logs are redacted before AI analysis.
          </p>
        </div>

        <div className="space-y-4">
          <div>
            <label
              htmlFor="inc-title"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Incident Title <span className="text-red-400">*</span>
            </label>
            <input
              id="inc-title"
              type="text"
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g., PostgreSQL connection pool exhaustion on checkout"
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="inc-service"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Service Name <span className="text-red-400">*</span>
              </label>
              <input
                id="inc-service"
                type="text"
                required
                value={serviceName}
                onChange={(e) => setServiceName(e.target.value)}
                placeholder="e.g., payments-api"
                className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
              />
            </div>

            <div>
              <label
                htmlFor="inc-category"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Category
              </label>
              <select
                id="inc-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-blue-500"
              >
                <option value="application">Application</option>
                <option value="database">Database</option>
                <option value="networking">Networking</option>
                <option value="compute">Compute / CPU</option>
                <option value="cache">Cache / Redis</option>
                <option value="deployment">Deployment</option>
                <option value="memory">Memory / OOM</option>
                <option value="security">Security</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label
                htmlFor="inc-env"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Environment
              </label>
              <select
                id="inc-env"
                value={environment}
                onChange={(e) => setEnvironment(e.target.value as Environment)}
                className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-blue-500"
              >
                <option value="production">Production</option>
                <option value="staging">Staging</option>
                <option value="development">Development</option>
                <option value="qa">QA</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="inc-severity"
                className="block text-xs font-medium text-slate-300 mb-1.5"
              >
                Severity <span className="text-red-400">*</span>
              </label>
              <select
                id="inc-severity"
                value={severity}
                onChange={(e) => setSeverity(e.target.value as Severity)}
                className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white focus:outline-none focus:border-blue-500"
              >
                <option value="critical">Critical</option>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </div>
          </div>

          <div>
            <label
              htmlFor="inc-symptoms"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Observed Symptoms <span className="text-red-400">*</span>
            </label>
            <textarea
              id="inc-symptoms"
              required
              rows={3}
              value={symptoms}
              onChange={(e) => setSymptoms(e.target.value)}
              placeholder="Describe customer impact, latency spikes, error rate, and when the issue started..."
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>

          <div>
            <label
              htmlFor="inc-logs"
              className="block text-xs font-medium text-slate-300 mb-1.5"
            >
              Error Logs / Stack Trace <span className="text-slate-500">(optional)</span>
            </label>
            <textarea
              id="inc-logs"
              rows={5}
              value={errorLogs}
              onChange={(e) => setErrorLogs(e.target.value)}
              placeholder="Paste stack trace, HTTP status codes, or Kubernetes events..."
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-950 border border-slate-800 font-mono text-xs text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-blue-500"
            />
          </div>
        </div>

        <div className="pt-2 flex items-center justify-end gap-3 border-t border-slate-800">
          <Link
            to="/incidents"
            className="px-4 py-2 rounded-lg text-sm font-medium bg-slate-800 hover:bg-slate-700 text-slate-300 border border-slate-700"
          >
            Cancel
          </Link>
          <button
            type="submit"
            disabled={submitting}
            className="inline-flex items-center gap-2 px-5 py-2 rounded-lg text-sm font-semibold bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-50 transition-colors cursor-pointer"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Submitting...
              </>
            ) : (
              <>
                <Send className="h-4 w-4" />
                Create Incident
              </>
            )}
          </button>
        </div>
      </form>
    </div>
  );
}
