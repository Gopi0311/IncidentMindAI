import { Link } from 'react-router-dom';
import {
  ArrowRight,
  BookOpen,
  Bot,
  Brain,
  CheckCircle2,
  Clock,
  FileCheck2,
  GitBranch,
  History,
  Quote,
  Sparkles,
  XCircle,
} from 'lucide-react';

const SIX_PILLARS = [
  {
    icon: History,
    title: 'Remembers Past Incidents',
    desc: 'Retains structured context about service failures, environments, and symptom signatures across outages.',
  },
  {
    icon: GitBranch,
    title: 'Remembers Root Causes',
    desc: 'Captures verified underlying causes—never unconfirmed guesses—so teams avoid repeating blind investigations.',
  },
  {
    icon: CheckCircle2,
    title: 'Recalls Resolution Steps',
    desc: 'Retrieves exact fixes that actually restored production health when similar symptoms reappear.',
  },
  {
    icon: BookOpen,
    title: 'Identifies Which Runbooks Worked',
    desc: 'Surfaces proven remediation procedures validated by engineers rather than stale wiki pages.',
  },
  {
    icon: FileCheck2,
    title: 'Learns From Verified Post-Mortems',
    desc: 'Stores prevention notes and post-mortem learnings directly inside Hindsight Cloud memory banks.',
  },
  {
    icon: Clock,
    title: 'Resolves Recurring Incidents Faster',
    desc: 'Reduces mean time to resolution (MTTR) by grounding AI reasoning in real organizational memory.',
  },
];

export function WhyMemoryMattersPage() {
  return (
    <div className="space-y-8">
      {/* Prominent Business Case Hero Quote */}
      <section className="relative overflow-hidden rounded-3xl border border-purple-500/35 bg-gradient-to-br from-[#121232] via-[#0b1224] to-[#081726] p-6 sm:p-10 shadow-2xl shadow-black/40">
        <div className="pointer-events-none absolute -top-20 right-0 h-72 w-72 rounded-full bg-purple-500/15 blur-3xl" />
        <div className="relative max-w-4xl space-y-5">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium bg-purple-500/15 text-purple-200 border border-purple-500/35">
            <Brain className="h-3.5 w-3.5" />
            The Case for Persistent Agent Memory
          </div>

          <blockquote className="flex items-start gap-4">
            <Quote className="h-8 w-8 text-cyan-400 shrink-0 mt-1 opacity-80" />
            <p className="text-xl sm:text-2xl lg:text-3xl font-bold tracking-tight text-white leading-snug">
              &ldquo;When production is down, every minute counts. An agent that recalls
              exactly how similar incidents were resolved before is invaluable.&rdquo;
            </p>
          </blockquote>

          <p className="text-sm sm:text-base text-slate-300 leading-relaxed max-w-3xl">
            Generic AI chatbots forget everything once a ticket closes. IncidentMind AI
            pairs fast Groq reasoning with <strong>Hindsight Cloud</strong> so every
            verified fix compounds your engineering team&apos;s operational intelligence.
          </p>

          <div className="flex flex-wrap gap-3 pt-1">
            <Link
              to="/agent"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-slate-950"
            >
              <Bot className="h-4 w-4" />
              Try Incident Response Agent
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              to="/memory"
              className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium bg-slate-900 hover:bg-slate-800 text-slate-200 border border-slate-700"
            >
              <Brain className="h-4 w-4 text-purple-300" />
              Inspect Memory Center
            </Link>
          </div>
        </div>
      </section>

      {/* Six Core Memory Capabilities */}
      <section className="space-y-4">
        <div>
          <h2 className="text-base font-semibold text-white">
            What Persistent Operational Memory Delivers
          </h2>
          <p className="text-xs text-slate-400">
            Built strictly around engineer-verified resolutions—never unconfirmed guesses
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {SIX_PILLARS.map(({ icon: Icon, title, desc }) => (
            <div key={title} className="agent-card agent-card-glow p-5 space-y-2.5">
              <div className="h-9 w-9 rounded-xl bg-cyan-500/15 border border-cyan-500/30 flex items-center justify-center text-cyan-300">
                <Icon className="h-4 w-4" />
              </div>
              <h3 className="text-sm font-semibold text-white">{title}</h3>
              <p className="text-xs text-slate-400 leading-relaxed">{desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Visual Comparison: Without Memory vs With IncidentMind Memory */}
      <section className="space-y-4">
        <div>
          <h2 className="text-base font-semibold text-white">
            Without Memory vs. With IncidentMind Memory
          </h2>
          <p className="text-xs text-slate-400">
            How Hindsight Cloud changes what happens when a recurring outage hits
          </p>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          {/* Without Memory */}
          <div className="rounded-2xl border border-red-500/30 bg-gradient-to-b from-red-950/20 to-[#0b1222] p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-red-500/20 pb-3">
              <div className="flex items-center gap-2.5">
                <XCircle className="h-5 w-5 text-red-400" />
                <h3 className="text-base font-semibold text-red-200">
                  Without Memory (Stateless AI)
                </h3>
              </div>
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-red-500/15 text-red-300 border border-red-500/30">
                Repeats Work
              </span>
            </div>

            <ol className="space-y-3 text-xs text-slate-300">
              <li className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
                <strong className="text-slate-100 block">1. Generic Troubleshooting</strong>
                Treats every outage as brand new, offering broad textbook guesses with no
                knowledge of your services.
              </li>
              <li className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
                <strong className="text-slate-100 block">2. Lost Tribal Knowledge</strong>
                Last month&apos;s verified fix sits buried in old Slack threads or closed
                tickets while on-call engineers scramble.
              </li>
              <li className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
                <strong className="text-slate-100 block">3. Longer Downtime</strong>
                Engineers re-test dead ends and stale runbooks before rediscovering the
                actual root cause.
              </li>
            </ol>
          </div>

          {/* With IncidentMind Memory */}
          <div className="rounded-2xl border border-emerald-500/35 bg-gradient-to-b from-emerald-950/20 to-[#0b1222] p-6 space-y-4 shadow-lg shadow-emerald-950/20">
            <div className="flex items-center justify-between border-b border-emerald-500/20 pb-3">
              <div className="flex items-center gap-2.5">
                <Sparkles className="h-5 w-5 text-emerald-400" />
                <h3 className="text-base font-semibold text-emerald-200">
                  With IncidentMind Memory (Hindsight Cloud)
                </h3>
              </div>
              <span className="px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
                Compounding Speed
              </span>
            </div>

            <ol className="space-y-3 text-xs text-slate-200">
              <li className="rounded-xl border border-emerald-500/25 bg-slate-950/60 p-3.5">
                <strong className="text-emerald-200 block">
                  1. Instant Historical Recall
                </strong>
                Before calling Groq, the agent queries Hindsight Cloud with service,
                environment, symptoms, and sanitized error signatures.
              </li>
              <li className="rounded-xl border border-emerald-500/25 bg-slate-950/60 p-3.5">
                <strong className="text-emerald-200 block">
                  2. Evidence-Backed Hypotheses
                </strong>
                Groq cites the recalled verified incident directly in its ranked root-cause
                hypotheses alongside current log evidence.
              </li>
              <li className="rounded-xl border border-emerald-500/25 bg-slate-950/60 p-3.5">
                <strong className="text-emerald-200 block">
                  3. Verified Learning Loop
                </strong>
                Only after an engineer confirms the real root cause and fix is the lesson
                retained in Hindsight—keeping memory clean and trustworthy.
              </li>
            </ol>
          </div>
        </div>
      </section>
    </div>
  );
}
