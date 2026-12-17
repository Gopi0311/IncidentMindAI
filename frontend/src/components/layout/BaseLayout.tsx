import { useState, type ReactNode } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  Brain,
  Building2,
  CheckSquare,
  LayoutDashboard,
  Lightbulb,
  LogOut,
  Menu,
  Network,
  PanelLeftClose,
  PanelLeftOpen,
  Radio,
  RefreshCw,
  SearchCode,
  Settings,
  ShieldAlert,
  Sparkles,
  UserCheck,
  Workflow,
  X,
} from 'lucide-react';
import { useAuth } from '../../hooks/useAuth';
import { useOrg } from '../../hooks/useOrg';
import type { HealthResponse, OrgRole } from '../../types/incident';
import { NotificationBell } from './NotificationBell';

interface BaseLayoutProps {
  children: ReactNode;
  health: HealthResponse | null;
  healthError: string | null;
  isCheckingHealth: boolean;
  onRefresh: () => void;
  refreshTick?: number;
}

const commandNavItems = [
  { to: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/incidents', label: 'Incidents', icon: ShieldAlert, end: false },
  { to: '/agents/control', label: 'Agent Control', icon: Workflow, end: true },
  { to: '/agent', label: 'Incident Agent', icon: Sparkles, end: true },
  { to: '/approvals', label: 'Approval Center', icon: CheckSquare, end: true },
  { to: '/monitoring', label: 'Live Monitoring', icon: Radio, end: true },
];

const intelligenceNavItems = [
  { to: '/', label: 'AI Agents', icon: Bot, end: true },
  { to: '/investigations', label: 'Investigations', icon: SearchCode, end: true },
  { to: '/memory', label: 'Memory Center', icon: Brain, end: true },
  { to: '/memory-intelligence', label: 'Memory Intelligence', icon: Network, end: true },
  { to: '/why-memory', label: 'Why Memory Matters', icon: Lightbulb, end: true },
  { to: '/runbooks', label: 'Runbooks', icon: BookOpen, end: true },
];

const governanceNavItems = [
  { to: '/analytics', label: 'Analytics', icon: BarChart3, end: true },
  { to: '/settings', label: 'Settings', icon: Settings, end: true },
];

function getPageHeading(pathname: string): { title: string; subtitle: string } {
  if (pathname === '/') {
    return {
      title: 'AI Agents Catalog',
      subtitle: 'Autonomous SRE intelligence powered by Groq and Hindsight Cloud',
    };
  }
  if (pathname === '/agents/control') {
    return {
      title: 'Agent Control Center',
      subtitle: 'Multi-agent orchestration pipeline, scoped handoffs, status inspection, and recovery',
    };
  }
  if (pathname === '/approvals') {
    return {
      title: 'Approval Center',
      subtitle: 'Human-in-the-loop remediation review, self-approval policies, and sign-off audit',
    };
  }
  if (pathname === '/agent') {
    return {
      title: 'Incident Response Agent',
      subtitle: 'Interactive triage, historical memory recall, and engineer-verified resolution',
    };
  }
  if (pathname === '/monitoring') {
    return {
      title: 'Live Incident Monitoring',
      subtitle: 'Telemetry ingestion, deterministic anomaly rules, and guarded auto-investigation',
    };
  }
  if (pathname === '/why-memory') {
    return {
      title: 'Why Memory Matters',
      subtitle: 'How persistent operational memory transforms incident response speed',
    };
  }
  if (pathname === '/investigations') {
    return {
      title: 'AI Investigations',
      subtitle: 'Audit history of root-cause hypotheses and recalled Hindsight references',
    };
  }
  if (pathname === '/memory') {
    return {
      title: 'Memory Center',
      subtitle: 'Hindsight Cloud status, verified resolutions, and recalled incident context',
    };
  }
  if (pathname === '/memory-intelligence') {
    return {
      title: 'Memory Intelligence Engine',
      subtitle: 'Natural-language Hindsight recall, recurring root causes, and verified runbook intelligence',
    };
  }
  if (pathname === '/runbooks') {
    return {
      title: 'Verified Runbooks',
      subtitle: 'Actionable remediation procedures learned from confirmed resolutions',
    };
  }
  if (pathname === '/analytics') {
    return {
      title: 'Agent & Incident Analytics',
      subtitle: 'Real-time operational trends, AI latency, and memory sync metrics',
    };
  }
  if (pathname === '/dashboard') {
    return {
      title: 'Operations Dashboard',
      subtitle: 'Secondary KPI overview and live incident queue summary',
    };
  }
  if (pathname === '/incidents/new') {
    return {
      title: 'Submit Incident Telemetry',
      subtitle: 'Log symptoms and stack traces for AI agent triage',
    };
  }
  if (pathname.startsWith('/incidents/')) {
    return {
      title: 'Incident Investigation Detail',
      subtitle: 'Deep-dive AI hypotheses, recalled memory, and resolution sign-off',
    };
  }
  if (pathname === '/incidents') {
    return {
      title: 'Incident Queue',
      subtitle: 'Search, filter, and manage active and resolved incidents',
    };
  }
  if (pathname === '/settings') {
    return {
      title: 'Platform Settings',
      subtitle: 'Supabase Auth, Groq inference, Hindsight Cloud, and backend health',
    };
  }
  return {
    title: 'IncidentMind AI',
    subtitle: 'Enterprise AI Agent Platform',
  };
}

export function BaseLayout({
  children,
  health,
  healthError,
  isCheckingHealth,
  onRefresh,
  refreshTick = 0,
}: BaseLayoutProps) {
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const { pathname } = useLocation();
  const { user, signOut } = useAuth();
  const { organizations, activeOrg, activeOrgId, role, isViewer, selectOrganization } =
    useOrg();
  const heading = getPageHeading(pathname);

  const roleBadgeClass = (r: OrgRole | null) => {
    switch (r) {
      case 'admin':
        return 'border-purple-500/40 bg-purple-500/15 text-purple-200';
      case 'engineer':
        return 'border-cyan-500/40 bg-cyan-500/15 text-cyan-200';
      case 'viewer':
        return 'border-slate-600 bg-slate-800 text-slate-300';
      default:
        return 'border-amber-500/40 bg-amber-500/15 text-amber-200';
    }
  };

  const isBackendHealthy = health?.status === 'ok';
  const agentReady = Boolean(health?.integrations.groq.configured);

  const renderNavLink = (item: {
    to: string;
    label: string;
    icon: typeof Bot;
    end: boolean;
  }) => {
    const Icon = item.icon;
    return (
      <NavLink
        key={item.to}
        to={item.to}
        end={item.end}
        title={sidebarCollapsed ? item.label : undefined}
        onClick={() => setMobileNavOpen(false)}
        className={({ isActive }) => {
          const customActive =
            item.to === '/incidents'
              ? pathname === '/incidents' || pathname.startsWith('/incidents/')
              : isActive;

          return `group relative flex items-center ${
            sidebarCollapsed ? 'lg:justify-center lg:px-2' : 'gap-3 px-3'
          } py-2 rounded-lg text-[13px] font-medium transition-colors duration-150 ${
            customActive
              ? 'bg-sky-500/12 text-sky-200 border border-sky-500/30'
              : 'text-slate-400 hover:text-slate-100 hover:bg-slate-800/45 border border-transparent'
          }`;
        }}
      >
        <Icon className="h-4 w-4 shrink-0" />
        <span className={`truncate ${sidebarCollapsed ? 'lg:hidden' : ''}`}>
          {item.label}
        </span>
      </NavLink>
    );
  };

  return (
    <div className="min-h-screen bg-[#030712] text-slate-100 flex agent-grid-bg">
      {mobileNavOpen && (
        <div
          className="fixed inset-0 z-30 bg-slate-950/80 backdrop-blur-xs lg:hidden"
          onClick={() => setMobileNavOpen(false)}
        />
      )}

      {/* Persistent Agent Platform Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-68 bg-[#080f1e]/95 backdrop-blur-xl border-r border-slate-800/80 flex flex-col transition-all duration-200 lg:sticky lg:top-0 lg:h-screen lg:translate-x-0 ${
          sidebarCollapsed ? 'lg:w-[74px]' : 'lg:w-64'
        } ${mobileNavOpen ? 'translate-x-0' : '-translate-x-full'}`}
      >
        <div
          className={`h-16 flex items-center justify-between border-b border-slate-800/80 shrink-0 ${
            sidebarCollapsed ? 'px-4 lg:px-3 lg:justify-center' : 'px-4'
          }`}
        >
          <div className={`flex items-center gap-2.5 ${sidebarCollapsed ? 'lg:hidden' : ''}`}>
            <div className="h-8 w-8 rounded-lg bg-sky-500/15 border border-sky-400/35 flex items-center justify-center text-sky-300 shrink-0">
              <Activity className="h-4 w-4" />
            </div>
            <div>
              <span className="font-semibold text-sm tracking-tight text-white block leading-tight">
                IncidentMind AI
              </span>
              <span className="text-[10px] text-sky-300/80 font-medium uppercase tracking-wider block">
                Enterprise AIOps
              </span>
            </div>
          </div>
          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setSidebarCollapsed((c) => !c)}
              className="hidden lg:inline-flex text-slate-400 hover:text-white p-1.5 rounded-lg hover:bg-slate-800/60 transition-colors cursor-pointer"
              title={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
              aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen className="h-4 w-4" />
              ) : (
                <PanelLeftClose className="h-4 w-4" />
              )}
            </button>
            <button
              type="button"
              className="lg:hidden text-slate-400 hover:text-white p-1"
              onClick={() => setMobileNavOpen(false)}
              aria-label="Close navigation"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-4 overflow-y-auto">
          {organizations.length > 0 && !sidebarCollapsed && (
            <div className="rounded-lg border border-slate-800/90 bg-slate-950/70 p-2.5 space-y-1.5">
              <div className="flex items-center justify-between gap-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                <span className="inline-flex items-center gap-1">
                  <Building2 className="h-3 w-3 text-sky-400" />
                  Organization
                </span>
                {role && (
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${roleBadgeClass(
                      role
                    )}`}
                  >
                    {role}
                  </span>
                )}
              </div>
              <select
                aria-label="Select Active Organization"
                value={activeOrgId ?? ''}
                onChange={(e) => selectOrganization(Number(e.target.value))}
                className="w-full rounded-md border border-slate-700/80 bg-slate-900 px-2.5 py-1.5 text-xs font-medium text-slate-100"
              >
                {organizations.map((org) => (
                  <option key={org.id} value={org.id}>
                    {org.name} ({org.role})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div>
            {!sidebarCollapsed && (
              <p className="px-3 mb-1.5 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                Command &amp; Response
              </p>
            )}
            <div className="space-y-0.5">{commandNavItems.map(renderNavLink)}</div>
          </div>

          <div>
            {!sidebarCollapsed && (
              <p className="px-3 mb-1.5 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                AI &amp; Memory
              </p>
            )}
            <div className="space-y-0.5">{intelligenceNavItems.map(renderNavLink)}</div>
          </div>

          <div>
            {!sidebarCollapsed && (
              <p className="px-3 mb-1.5 text-[10px] font-semibold uppercase tracking-widest text-slate-500">
                Governance
              </p>
            )}
            <div className="space-y-0.5">{governanceNavItems.map(renderNavLink)}</div>
          </div>
        </nav>

        <div className="p-3 border-t border-slate-800/80 text-xs space-y-2 shrink-0 bg-[#050914]/70">
          {!sidebarCollapsed && (
            <>
              <div className="flex items-center justify-between text-slate-400">
                <span>Response Agent</span>
                <span
                  className={
                    agentReady
                      ? 'text-sky-300 font-medium'
                      : 'text-amber-400 font-medium'
                  }
                >
                  {health ? (agentReady ? 'Ready' : 'Needs Setup') : 'Checking'}
                </span>
              </div>
              <div className="flex items-center justify-between text-slate-400">
                <span>Hindsight Memory</span>
                <span
                  className={
                    health?.integrations.hindsight.configured
                      ? 'text-emerald-400 font-medium'
                      : 'text-amber-400 font-medium'
                  }
                >
                  {health
                    ? health.integrations.hindsight.configured
                      ? 'Connected'
                      : 'Key Missing'
                    : 'Checking'}
                </span>
              </div>
            </>
          )}
          {user && (
            <div className={`${sidebarCollapsed ? '' : 'pt-2 mt-1 border-t border-slate-800/80'} space-y-2`}>
              {!sidebarCollapsed && (
                <div className="flex items-center gap-2 text-slate-300 truncate">
                  <UserCheck className="h-3.5 w-3.5 text-emerald-400 shrink-0" />
                  <span className="truncate" title={user.email ?? user.id}>
                    {user.email ?? user.id}
                  </span>
                </div>
              )}
              <button
                type="button"
                title="Sign Out"
                onClick={() => void signOut()}
                className="w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800/80 hover:bg-slate-700 text-slate-200 border border-slate-700 transition-colors cursor-pointer"
              >
                <LogOut className="h-3.5 w-3.5 shrink-0" />
                {!sidebarCollapsed && <span>Sign Out</span>}
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="sticky top-0 z-20 min-h-16 px-4 sm:px-6 py-3 border-b border-slate-800/80 bg-[#070d1d]/85 backdrop-blur-xl flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              className="lg:hidden p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 shrink-0"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Open navigation"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="min-w-0">
              <h1 className="text-sm sm:text-base font-semibold text-white truncate">
                {heading.title}
              </h1>
              <p className="text-xs text-slate-400 truncate hidden sm:block">
                {heading.subtitle}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3 shrink-0">
            <NotificationBell refreshTick={refreshTick} />
            {activeOrg && (
              <div className="hidden md:flex items-center gap-2 rounded-full border border-slate-700/80 bg-slate-900/90 px-3 py-1 text-xs">
                <Building2 className="h-3.5 w-3.5 text-cyan-400" />
                <span className="font-medium text-slate-200 max-w-[140px] truncate">
                  {activeOrg.name}
                </span>
                {isViewer && (
                  <span className="rounded-full bg-slate-800 px-2 py-0.5 text-[10px] font-semibold text-slate-300">
                    Read-Only
                  </span>
                )}
              </div>
            )}

            <div
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full text-xs font-medium border ${
                isBackendHealthy
                  ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/35'
                  : healthError
                    ? 'bg-red-500/10 text-red-300 border-red-500/35'
                    : 'bg-slate-800 text-slate-300 border-slate-700'
              }`}
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  isBackendHealthy
                    ? 'bg-emerald-400'
                    : healthError
                      ? 'bg-red-400'
                      : 'bg-amber-400 animate-pulse'
                }`}
              />
              <span className="hidden sm:inline">
                {isCheckingHealth
                  ? 'Checking API...'
                  : isBackendHealthy
                    ? 'Platform Online'
                    : 'Backend Offline'}
              </span>
              <span className="sm:hidden">
                {isCheckingHealth ? '...' : isBackendHealthy ? 'Online' : 'Offline'}
              </span>
            </div>

            <button
              type="button"
              onClick={onRefresh}
              disabled={isCheckingHealth}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800/80 hover:bg-slate-700 text-slate-200 border border-slate-700 disabled:opacity-50 transition-colors cursor-pointer"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${isCheckingHealth ? 'animate-spin' : ''}`}
              />
              <span>Refresh</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-7xl w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
