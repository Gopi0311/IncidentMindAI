import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  Bot,
  Brain,
  CheckCircle2,
  Cpu,
  FileText,
  Lightbulb,
  Loader2,
  Play,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { getDashboardStats, runDemoScenario } from '../api/client';
import { ErrorBanner } from '../components/ui/Badges';
import type { DashboardStatsResponse, HealthResponse } from '../types/incident';
import { extractErrorMessage, formatMinutes } from '../utils/format';

type AgentStatus = 'Active' | 'Ready' | 'Needs Configuration';

function deriveIncidentAgentStatus(health: HealthResponse | null): {
  status: AgentStatus;
  detail: string;
  badgeClass: string;
  dotClass: string;
} {
  if (!health || health.status !== 'ok') {
    return {
      status: 'Needs Configuration',
      detail: 'Backend API unavailable or degraded',
      badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
      dotClass: 'bg-amber-400',
    };
  }
  const groqOk = health.integrations.groq.configured;
  const hsOk = health.integrations.hindsight.configured;

  if (groqOk && hsOk) {
    return {
      status: 'Active',
      detail: 'Groq AI + Hindsight Cloud Memory active',
      badgeClass: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
      dotClass: 'bg-emerald-400 animate-pulse',
    };
  }
  if (groqOk) {
    return {
      status: 'Ready',
      detail: 'Groq AI ready (Hindsight key missing)',
      badgeClass: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/40',
      dotClass: 'bg-cyan-400',
    };
  }
  return {
    status: 'Needs Configuration',
    detail: 'Set GROQ_API_KEY in backend/.env',
    badgeClass: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
    dotClass: 'bg-amber-400',
  };
}

export function AgentsPage({
  health,
  refreshTick,
}: {
  health: HealthResponse | null;
  refreshTick: number;
}) {
  const navigate = useNavigate();
  const [stats, setStats] = useState<DashboardStatsResponse | null>(null);
  const [runningDemo, setRunningDemo] = useState(false);
  const [demoError, setDemoError] = useState<string | null>(null);

  const handleRunDemoScenario = async () => {
    setRunningDemo(true);
    setDemoError(null);
    try {
      const result = await runDemoScenario();
      navigate(`/agent?incidentId=${result.incident.id}`);
    } catch (err) {
      setDemoError(
        extractErrorMessage(err, 'Failed to launch the 60-second demo scenario.')
      );
    } finally {
      setRunningDemo(false);
    }
  };

  useEffect(() => {
    const controller = new AbortController();
    getDashboardStats(controller.signal)
      .then(setStats)
      .catch(() => {
        // Non-fatal on landing page; live agent status remains available from /health
      });
    return () => controller.abort();
  }, [refreshTick]);

  const agentState = deriveIncidentAgentStatus(health);

  return (
    <div className="space-y-8">
      {/* Platform Hero */}
      <section className="relative overflow-hidden rounded-3xl border border-slate-800/90 bg-gradient-to-br from-[#0b1328] via-[#081022] to-[#0c1428] p-6 sm:p-8 lg:p-10 shadow-2xl shadow-black/40">
        <div className="pointer-events-none absolute -top-24 -right-24 h-64 w-64 rounded-full bg-cyan-500/10 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-24 -left-16 h-64 w-64 rounded-full bg-violet-500/10 blur-3xl" />

        <div className="relative flex flex-col lg:flex-row lg:items-center justify-between gap-6">
          <div className="max-w-2xl space-y-4">
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium bg-cyan-500/10 text-cyan-300 border border-cyan-500/30">
              <Sparkles className="h-3.5 w-3.5" />
              Enterprise AI Agent Platform
            </div>

            <h2 className="text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight text-white">
              Autonomous Incident Triage with{' '}
              <span className="bg-gradient-to-r from-cyan-300 via-blue-400 to-violet-400 bg-clip-text text-transparent">
                Persistent Memory
              </span>
            </h2>

            <p className="text-sm sm:text-base text-slate-300 leading-relaxed">
              IncidentMind AI deploys specialized engineering agents that sanitize
              production telemetry, recall verified historical resolutions from Hindsight
              Cloud, and synthesize ranked root-cause hypotheses with human-in-the-loop
              approval.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link
                to="/agent"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-slate-950 shadow-lg shadow-cyan-950/50 transition-all"
              >
                <Bot className="h-4 w-4" />
                Open Incident Response Agent
                <ArrowRight className="h-4 w-4" />
              </Link>
              <button
                type="button"
                disabled={runningDemo}
                onClick={() => void handleRunDemoScenario()}
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white shadow-lg shadow-emerald-950/40 transition-colors cursor-pointer"
              >
                {runningDemo ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Preparing Demo...
                  </>
                ) : (
                  <>
                    <Play className="h-4 w-4" />
                    Run demo scenario
                  </>
                )}
              </button>
              <Link
                to="/why-memory"
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium bg-slate-900/90 hover:bg-slate-800 text-slate-200 border border-slate-700/80 transition-colors"
              >
                <Lightbulb className="h-4 w-4 text-amber-300" />
                Why Memory Matters
              </Link>
            </div>
            {demoError && (
              <div className="pt-2">
                <ErrorBanner title="Demo scenario failed" message={demoError} />
              </div>
            )}
          </div>

          {/* Live Platform Telemetry Pill Grid (strictly from /dashboard/stats) */}
          <div className="grid grid-cols-2 gap-3 shrink-0 lg:w-72">
            <div className="rounded-2xl border border-slate-800/90 bg-slate-950/70 p-4">
              <span className="text-[11px] text-slate-400 block">Open Queue</span>
              <span className="mt-1 text-2xl font-bold text-white block">
                {stats ? stats.open_incidents + stats.investigating_incidents : '—'}
              </span>
            </div>
            <div className="rounded-2xl border border-slate-800/90 bg-slate-950/70 p-4">
              <span className="text-[11px] text-slate-400 block">Resolved</span>
              <span className="mt-1 text-2xl font-bold text-emerald-300 block">
                {stats ? stats.resolved_incidents : '—'}
              </span>
            </div>
            <div className="rounded-2xl border border-slate-800/90 bg-slate-950/70 p-4">
              <span className="text-[11px] text-slate-400 block">Critical</span>
              <span className="mt-1 text-2xl font-bold text-red-300 block">
                {stats ? stats.critical_incidents : '—'}
              </span>
            </div>
            <div className="rounded-2xl border border-slate-800/90 bg-slate-950/70 p-4">
              <span className="text-[11px] text-slate-400 block">Avg MTTR</span>
              <span className="mt-1 text-2xl font-bold text-cyan-300 block">
                {stats ? formatMinutes(stats.average_resolution_time_minutes) : '—'}
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* Featured Agent + Supporting Platform Modules */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-base font-semibold text-white">Available AI Agents</h3>
            <p className="text-xs text-slate-400">
              Select an agent workspace to investigate live incidents or inspect memory
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Primary Featured Agent: Incident Response Agent */}
          <div className="lg:col-span-2 agent-card agent-card-glow p-6 flex flex-col justify-between gap-6 border-cyan-500/30 bg-gradient-to-br from-[#0c162d]/95 to-[#091020]/95">
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex items-center gap-3.5">
                  <div className="h-12 w-12 rounded-2xl bg-gradient-to-br from-cyan-500/25 to-blue-600/25 border border-cyan-400/40 flex items-center justify-center text-cyan-300 shadow-lg shadow-cyan-950/40">
                    <Bot className="h-6 w-6" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <h4 className="text-lg font-bold text-white">
                        Incident Response Agent
                      </h4>
                      <span className="px-2 py-0.5 rounded text-[10px] font-semibold uppercase tracking-wider bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                        Primary Agent
                      </span>
                    </div>
                    <p className="text-xs text-slate-400 mt-0.5">{agentState.detail}</p>
                  </div>
                </div>

                <span
                  className={`inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-semibold border ${agentState.badgeClass}`}
                >
                  <span className={`h-2 w-2 rounded-full ${agentState.dotClass}`} />
                  {agentState.status}
                </span>
              </div>

              <p className="text-sm text-slate-300 leading-relaxed">
                Analyzes application errors, stack traces, and service telemetry using Groq
                inference while recalling engineer-verified fixes from Hindsight Cloud.
                Outputs ranked hypotheses with confidence scores and approval-gated
                remediation steps.
              </p>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                <CapabilityItem
                  icon={<ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />}
                  text="Redacts secrets, JWTs & passwords before LLM calls"
                />
                <CapabilityItem
                  icon={<Brain className="h-3.5 w-3.5 text-purple-400" />}
                  text="Recalls verified past resolutions via Hindsight Cloud"
                />
                <CapabilityItem
                  icon={<Cpu className="h-3.5 w-3.5 text-cyan-400" />}
                  text={`Groq inference (${health?.integrations.groq.model ?? 'configured model'})`}
                />
                <CapabilityItem
                  icon={<CheckCircle2 className="h-3.5 w-3.5 text-blue-400" />}
                  text="Mandatory engineer verification before memory retention"
                />
              </div>
            </div>

            <div className="pt-4 border-t border-slate-800/80 flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs text-slate-400 font-mono">
                Bank: {health?.integrations.hindsight.bank_id ?? 'incidentmind-incidents'}
              </div>
              <Link
                to="/agent"
                className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-cyan-500 hover:bg-cyan-400 text-slate-950 transition-colors"
              >
                Open Agent
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>

          {/* Right Column: Planned Future Agents (honestly labelled) */}
          <div className="space-y-4">
            <div className="agent-card p-5 space-y-3 opacity-90">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="h-9 w-9 rounded-xl bg-violet-500/15 border border-violet-500/30 flex items-center justify-center text-violet-300">
                    <FileText className="h-4 w-4" />
                  </div>
                  <div>
                    <h4 className="text-sm font-semibold text-white">
                      Post-Mortem Agent
                    </h4>
                    <span className="text-[11px] text-slate-400">
                      Planned Extension
                    </span>
                  </div>
                </div>
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-slate-800 text-slate-400 border border-slate-700">
                  Roadmap
                </span>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Will compile timelines and action items from verified resolutions. Today,
                verified post-mortem learnings are captured inside the Incident Response
                Agent.
              </p>
              <Link
                to="/runbooks"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-300 hover:text-cyan-200"
              >
                <BookOpen className="h-3.5 w-3.5" />
                View Learned Runbooks →
              </Link>
            </div>

            <div className="agent-card p-5 space-y-3 opacity-90">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="h-9 w-9 rounded-xl bg-amber-500/15 border border-amber-500/30 flex items-center justify-center text-amber-300">
                    <ShieldAlert className="h-4 w-4" />
                  </div>
                  <div>
                    <h4 className="text-sm font-semibold text-white">
                      Triage &amp; Memory Audit
                    </h4>
                    <span className="text-[11px] text-slate-400">
                      Active Supporting Views
                    </span>
                  </div>
                </div>
                <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-blue-500/15 text-blue-300 border border-blue-500/30">
                  Available
                </span>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Inspect past investigation runs, recalled Hindsight memories, and
                resolution sync statuses across your services.
              </p>
              <div className="flex flex-wrap gap-3 text-xs font-medium">
                <Link to="/investigations" className="text-cyan-300 hover:text-cyan-200">
                  Investigations →
                </Link>
                <Link to="/memory" className="text-purple-300 hover:text-purple-200">
                  Memory Center →
                </Link>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}

function CapabilityItem({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <div className="flex items-center gap-2 rounded-lg border border-slate-800/80 bg-slate-950/50 px-3 py-2 text-slate-300">
      <span className="shrink-0">{icon}</span>
      <span>{text}</span>
    </div>
  );
}
