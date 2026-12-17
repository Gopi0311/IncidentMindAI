import { lazy, Suspense, useCallback, useEffect, useState, type FormEvent } from 'react';
import { BrowserRouter, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import { getHealth } from './api/client';
import { ProtectedRoute } from './components/auth/ProtectedRoute';
import { BaseLayout } from './components/layout/BaseLayout';
import { LoadingState } from './components/ui/Badges';
import { AuthProvider } from './context/AuthContext';
import { OrgProvider } from './context/OrgContext';
import { useAuth } from './hooks/useAuth';
import { useOrg } from './hooks/useOrg';
import { LoginPage } from './pages/LoginPage';
import { RegisterPage } from './pages/RegisterPage';
import type { HealthResponse } from './types/incident';
import { extractErrorMessage } from './utils/format';

const AgentsPage = lazy(() =>
  import('./pages/AgentsPage').then((m) => ({ default: m.AgentsPage }))
);
const AgentControlCenterPage = lazy(() =>
  import('./pages/AgentControlCenterPage').then((m) => ({
    default: m.AgentControlCenterPage,
  }))
);
const IncidentAgentPage = lazy(() =>
  import('./pages/IncidentAgentPage').then((m) => ({
    default: m.IncidentAgentPage,
  }))
);
const WhyMemoryMattersPage = lazy(() =>
  import('./pages/WhyMemoryMattersPage').then((m) => ({
    default: m.WhyMemoryMattersPage,
  }))
);
const InvestigationsPage = lazy(() =>
  import('./pages/InvestigationsPage').then((m) => ({
    default: m.InvestigationsPage,
  }))
);
const MemoryCenterPage = lazy(() =>
  import('./pages/MemoryCenterPage').then((m) => ({
    default: m.MemoryCenterPage,
  }))
);
const MemoryIntelligencePage = lazy(() =>
  import('./pages/MemoryIntelligencePage').then((m) => ({
    default: m.MemoryIntelligencePage,
  }))
);
const RunbooksPage = lazy(() =>
  import('./pages/RunbooksPage').then((m) => ({ default: m.RunbooksPage }))
);
const AnalyticsPage = lazy(() =>
  import('./pages/AnalyticsPage').then((m) => ({ default: m.AnalyticsPage }))
);
const OverviewPage = lazy(() =>
  import('./pages/OverviewPage').then((m) => ({ default: m.OverviewPage }))
);
const IncidentsPage = lazy(() =>
  import('./pages/IncidentsPage').then((m) => ({ default: m.IncidentsPage }))
);
const NewIncidentPage = lazy(() =>
  import('./pages/NewIncidentPage').then((m) => ({ default: m.NewIncidentPage }))
);
const IncidentDetailPage = lazy(() =>
  import('./pages/IncidentDetailPage').then((m) => ({
    default: m.IncidentDetailPage,
  }))
);
const SettingsPage = lazy(() =>
  import('./pages/SettingsPage').then((m) => ({ default: m.SettingsPage }))
);
const MonitoringPage = lazy(() =>
  import('./pages/MonitoringPage').then((m) => ({ default: m.MonitoringPage }))
);
const ApprovalCenterPage = lazy(() =>
  import('./pages/ApprovalCenterPage').then((m) => ({
    default: m.ApprovalCenterPage,
  }))
);

function ProtectedConsole() {
  const { user } = useAuth();
  const {
    activeOrg,
    loadingOrgs,
    orgError,
    createFirstOrNewOrg,
  } = useOrg();
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [isCheckingHealth, setIsCheckingHealth] = useState<boolean>(true);
  const [refreshTick, setRefreshTick] = useState<number>(0);

  const [newOrgName, setNewOrgName] = useState('');
  const [creatingOrg, setCreatingOrg] = useState(false);
  const [createOrgErr, setCreateOrgErr] = useState<string | null>(null);

  const handleRefresh = useCallback(() => {
    setIsCheckingHealth(true);
    setHealthError(null);
    setRefreshTick((tick) => tick + 1);
  }, []);

  const handleCreateFirstOrg = async (e: FormEvent) => {
    e.preventDefault();
    if (!newOrgName.trim()) return;
    setCreatingOrg(true);
    setCreateOrgErr(null);
    try {
      await createFirstOrNewOrg(newOrgName.trim());
      setNewOrgName('');
    } catch (err) {
      setCreateOrgErr(
        extractErrorMessage(err, 'Failed to create organization workspace.')
      );
    } finally {
      setCreatingOrg(false);
    }
  };

  useEffect(() => {
    const controller = new AbortController();

    getHealth({ signal: controller.signal })
      .then((data) => {
        setHealth(data);
        setHealthError(null);
      })
      .catch((err: unknown) => {
        if (err instanceof Error && err.name === 'AbortError') {
          return;
        }
        setHealth(null);
        setHealthError(
          extractErrorMessage(err, 'Failed to connect to /api/health')
        );
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsCheckingHealth(false);
        }
      });

    return () => controller.abort();
  }, [refreshTick]);

  return (
    <BaseLayout
      health={health}
      healthError={healthError}
      isCheckingHealth={isCheckingHealth}
      onRefresh={handleRefresh}
      refreshTick={refreshTick}
    >
      <Suspense fallback={<LoadingState message="Loading agent workspace..." />}>
        {loadingOrgs ? (
          <LoadingState message="Loading organization memberships..." />
        ) : !activeOrg ? (
          <div className="max-w-xl mx-auto mt-8 rounded-2xl border border-slate-800 bg-[#0b1324] p-6 sm:p-8 shadow-xl space-y-5">
            <div>
              <h2 className="text-lg font-bold text-white">
                Create or Join an Organization
              </h2>
              <p className="text-xs text-slate-400 mt-1">
                IncidentMind AI isolates all incidents, telemetry, and Hindsight memory
                banks by organization. Create your first organization below as Admin, or
                provide your Supabase User ID to an existing organization administrator.
              </p>
            </div>

            {orgError && (
              <p className="text-xs text-amber-300 rounded-lg border border-amber-500/30 bg-amber-500/10 px-3 py-2">
                {orgError}
              </p>
            )}

            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3 text-xs space-y-1">
              <span className="text-slate-400 block">Your Supabase User ID:</span>
              <code className="font-mono text-cyan-300 break-all">{user?.id}</code>
            </div>

            <form onSubmit={handleCreateFirstOrg} className="space-y-3 text-xs">
              <div>
                <label className="block text-slate-300 mb-1" htmlFor="first-org-name">
                  Organization Name
                </label>
                <input
                  id="first-org-name"
                  type="text"
                  required
                  minLength={2}
                  maxLength={120}
                  placeholder="e.g. Acme SRE Engineering"
                  value={newOrgName}
                  onChange={(e) => setNewOrgName(e.target.value)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-slate-100"
                />
              </div>
              {createOrgErr && <p className="text-red-300">{createOrgErr}</p>}
              <button
                type="submit"
                disabled={creatingOrg}
                className="inline-flex items-center gap-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 px-4 py-2 font-semibold text-white disabled:opacity-50 cursor-pointer"
              >
                {creatingOrg ? 'Creating Workspace...' : 'Create Organization Workspace'}
              </button>
            </form>
          </div>
        ) : (
          <Routes key={activeOrg.id}>
            <Route
              path="/"
              element={<AgentsPage health={health} refreshTick={refreshTick} />}
            />
          <Route
            path="/agents/control"
            element={<AgentControlCenterPage refreshTick={refreshTick} />}
          />
          <Route
            path="/approvals"
            element={<ApprovalCenterPage refreshTick={refreshTick} />}
          />
          <Route
            path="/agent"
            element={
              <IncidentAgentPage health={health} refreshTick={refreshTick} />
            }
          />
          <Route
            path="/monitoring"
            element={<MonitoringPage refreshTick={refreshTick} />}
          />
          <Route path="/why-memory" element={<WhyMemoryMattersPage />} />
          <Route
            path="/investigations"
            element={<InvestigationsPage refreshTick={refreshTick} />}
          />
          <Route
            path="/memory"
            element={
              <MemoryCenterPage health={health} refreshTick={refreshTick} />
            }
          />
          <Route
            path="/memory-intelligence"
            element={
              <MemoryIntelligencePage health={health} refreshTick={refreshTick} />
            }
          />
          <Route
            path="/runbooks"
            element={<RunbooksPage refreshTick={refreshTick} />}
          />
          <Route
            path="/analytics"
            element={<AnalyticsPage refreshTick={refreshTick} />}
          />
          <Route
            path="/dashboard"
            element={<OverviewPage refreshTick={refreshTick} />}
          />
          <Route
            path="/incidents"
            element={<IncidentsPage refreshTick={refreshTick} />}
          />
          <Route path="/incidents/new" element={<NewIncidentPage />} />
          <Route
            path="/incidents/:id"
            element={<IncidentDetailPage refreshTick={refreshTick} />}
          />
          <Route
            path="/settings"
            element={<SettingsPage health={health} healthError={healthError} />}
          />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        )}
      </Suspense>
    </BaseLayout>
  );
}

function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

export function App() {
  return (
    <AuthProvider>
      <OrgProvider>
        <BrowserRouter>
          <ScrollToTop />
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route
              path="/*"
              element={
                <ProtectedRoute>
                  <ProtectedConsole />
                </ProtectedRoute>
              }
            />
          </Routes>
        </BrowserRouter>
      </OrgProvider>
    </AuthProvider>
  );
}

export default App;
