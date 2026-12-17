import { useEffect, useState, type FormEvent } from 'react';
import {
  Activity,
  Brain,
  Building2,
  Database,
  Loader2,
  LogOut,
  Plus,
  Server,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserPlus,
  Users,
} from 'lucide-react';
import {
  API_BASE_URL,
  addOrgMember,
  getHealth,
  getLegacyUnassigned,
  getOrgMembers,
  migrateUnassignedRecords,
  removeOrgMember,
  updateOrganization,
  updateOrgMember,
} from '../api/client';
import { ErrorBanner, ReachabilityBadge } from '../components/ui/Badges';
import { useOrg } from '../hooks/useOrg';
import { useAuth } from '../hooks/useAuth';
import type {
  HealthResponse,
  LegacyUnassignedResponse,
  OrganizationMembership,
  OrgRole,
} from '../types/incident';
import { extractErrorMessage, formatDateTime } from '../utils/format';

export function SettingsPage({
  health,
  healthError,
}: {
  health: HealthResponse | null;
  healthError: string | null;
}) {
  const { user, isConfigured: supabaseConfigured, signOut } = useAuth();
  const {
    activeOrg,
    activeOrgId,
    role,
    isAdmin,
    refreshOrganizations,
    createFirstOrNewOrg,
  } = useOrg();

  const [probedHealth, setProbedHealth] = useState<HealthResponse | null>(null);
  const [probing, setProbing] = useState(false);
  const [probeError, setProbeError] = useState<string | null>(null);

  const [members, setMembers] = useState<OrganizationMembership[]>([]);
  const [orgNameInput, setOrgNameInput] = useState(activeOrg?.name ?? '');
  const [newOrgInput, setNewOrgInput] = useState('');
  const [memberUserId, setMemberUserId] = useState('');
  const [memberEmail, setMemberEmail] = useState('');
  const [memberRole, setMemberRole] = useState<OrgRole>('engineer');
  const [legacySummary, setLegacySummary] = useState<LegacyUnassignedResponse | null>(null);
  const [orgActionMsg, setOrgActionMsg] = useState<string | null>(null);
  const [orgActionErr, setOrgActionErr] = useState<string | null>(null);
  const [orgReload, setOrgReload] = useState(0);

  useEffect(() => {
    if (!activeOrgId) return undefined;
    const controller = new AbortController();

    async function loadOrgData() {
      try {
        const membersRes = await getOrgMembers(activeOrgId as number, controller.signal);
        if (controller.signal.aborted) return;
        setMembers(membersRes.members);
        if (activeOrg) {
          setOrgNameInput(activeOrg.name);
        }
        if (isAdmin) {
          const leg = await getLegacyUnassigned(activeOrgId as number, controller.signal);
          if (!controller.signal.aborted) setLegacySummary(leg);
        } else {
          setLegacySummary(null);
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        setOrgActionErr(extractErrorMessage(err, 'Failed to load organization details.'));
      }
    }

    void loadOrgData();
    return () => controller.abort();
  }, [activeOrg, activeOrgId, isAdmin, orgReload]);

  const handleRenameOrg = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeOrgId || !orgNameInput.trim()) return;
    setOrgActionErr(null);
    setOrgActionMsg(null);
    try {
      await updateOrganization(activeOrgId, { name: orgNameInput.trim() });
      await refreshOrganizations();
      setOrgActionMsg('Organization name updated.');
    } catch (err) {
      setOrgActionErr(extractErrorMessage(err, 'Failed to rename organization.'));
    }
  };

  const handleToggleSelfApproval = async (nextVal: boolean) => {
    if (!activeOrgId) return;
    setOrgActionErr(null);
    setOrgActionMsg(null);
    try {
      await updateOrganization(activeOrgId, { prevent_self_approval: nextVal });
      await refreshOrganizations();
      setOrgActionMsg(
        nextVal
          ? 'Self-approval blocked: another engineer/admin must approve remediation requests.'
          : 'Self-approval policy disabled for this organization.'
      );
    } catch (err) {
      setOrgActionErr(
        extractErrorMessage(err, 'Failed to update approval policy.')
      );
    }
  };

  const handleCreateAnotherOrg = async (e: FormEvent) => {
    e.preventDefault();
    if (!newOrgInput.trim()) return;
    setOrgActionErr(null);
    setOrgActionMsg(null);
    try {
      const org = await createFirstOrNewOrg(newOrgInput.trim());
      setNewOrgInput('');
      setOrgActionMsg(`Created organization '${org.name}' and switched workspace.`);
    } catch (err) {
      setOrgActionErr(extractErrorMessage(err, 'Failed to create organization.'));
    }
  };

  const handleAddMember = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeOrgId || !memberUserId.trim()) return;
    setOrgActionErr(null);
    setOrgActionMsg(null);
    try {
      await addOrgMember(activeOrgId, {
        user_id: memberUserId.trim(),
        user_email: memberEmail.trim() || undefined,
        role: memberRole,
      });
      setMemberUserId('');
      setMemberEmail('');
      setOrgActionMsg('Organization member added.');
      setOrgReload((n) => n + 1);
    } catch (err) {
      setOrgActionErr(extractErrorMessage(err, 'Failed to add member.'));
    }
  };

  const handleUpdateMember = async (
    membershipId: number,
    patch: { role?: OrgRole; status?: 'active' | 'suspended' }
  ) => {
    if (!activeOrgId) return;
    setOrgActionErr(null);
    setOrgActionMsg(null);
    try {
      await updateOrgMember(activeOrgId, membershipId, patch);
      setOrgActionMsg('Membership updated.');
      setOrgReload((n) => n + 1);
    } catch (err) {
      setOrgActionErr(extractErrorMessage(err, 'Failed to update membership.'));
    }
  };

  const handleRemoveMember = async (membershipId: number) => {
    if (!activeOrgId) return;
    setOrgActionErr(null);
    setOrgActionMsg(null);
    try {
      await removeOrgMember(activeOrgId, membershipId);
      setOrgActionMsg('Member removed from organization.');
      setOrgReload((n) => n + 1);
    } catch (err) {
      setOrgActionErr(extractErrorMessage(err, 'Failed to remove member.'));
    }
  };

  const handleMigrateUnassigned = async () => {
    if (!activeOrgId) return;
    setOrgActionErr(null);
    setOrgActionMsg(null);
    try {
      const res = await migrateUnassignedRecords(activeOrgId);
      setOrgActionMsg(`Assigned ${res.total_migrated} legacy record(s) to ${activeOrg?.name}.`);
      setOrgReload((n) => n + 1);
    } catch (err) {
      setOrgActionErr(extractErrorMessage(err, 'Failed to assign legacy records.'));
    }
  };

  const activeHealth = probedHealth ?? health;

  const handleProbe = async () => {
    setProbing(true);
    setProbeError(null);
    try {
      const data = await getHealth({ probe: true });
      setProbedHealth(data);
    } catch (err) {
      setProbeError(extractErrorMessage(err, 'Live provider probe failed.'));
    } finally {
      setProbing(false);
    }
  };

  return (
    <div className="space-y-6">
      {(healthError || probeError) && (
        <ErrorBanner
          title="Backend connection error"
          message={probeError || healthError || 'Unable to contact Flask backend.'}
        />
      )}

      {/* Backend Connection */}
      <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 sm:p-6 shadow-lg shadow-black/20 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-2.5">
            <Server className="h-5 w-5 text-blue-400" />
            <div>
              <h2 className="text-sm font-semibold text-white">
                Backend API &amp; Storage Connection
              </h2>
              <p className="text-xs text-slate-400">
                API base URL configured via <code>VITE_API_BASE_URL</code>
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={probing}
            onClick={() => void handleProbe()}
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-semibold bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-50 cursor-pointer self-start sm:self-auto"
          >
            {probing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Activity className="h-3.5 w-3.5" />
            )}
            Run Live Provider Probe
          </button>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 text-xs">
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
            <span className="text-slate-400 block">Frontend API Target</span>
            <p className="mt-1.5 font-mono text-blue-300 break-all">{API_BASE_URL}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
            <span className="text-slate-400 block">Service Status</span>
            <p className="mt-1.5 font-semibold text-white">
              {activeHealth
                ? `${activeHealth.service} (${activeHealth.status.toUpperCase()})`
                : 'Unavailable'}
            </p>
            {activeHealth && (
              <p className="mt-1 text-slate-500">
                Checked: {formatDateTime(activeHealth.timestamp)}
              </p>
            )}
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
            <span className="text-slate-400 block">Database</span>
            <div className="mt-1.5 flex items-center gap-2 text-white font-semibold">
              <Database className="h-4 w-4 text-emerald-400" />
              <span>
                {activeHealth
                  ? `${activeHealth.database.engine.toUpperCase()} (${activeHealth.database.status})`
                  : 'Unknown'}
              </span>
            </div>
          </div>
        </div>
      </section>

      {/* AI Provider Status (Never exposing API keys) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-blue-400" />
              <h3 className="text-sm font-semibold text-white">
                Groq AI Inference Provider
              </h3>
            </div>
            {activeHealth && (
              <ReachabilityBadge state={activeHealth.integrations.groq.reachable} />
            )}
          </div>

          <dl className="space-y-2.5 text-xs">
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">Python SDK Installed</dt>
              <dd className="text-slate-200 font-medium">
                {activeHealth?.integrations.groq.sdk_installed ? 'Yes' : 'No'}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">API Key Configured</dt>
              <dd
                className={`font-medium ${
                  activeHealth?.integrations.groq.configured
                    ? 'text-emerald-300'
                    : 'text-amber-300'
                }`}
              >
                {activeHealth?.integrations.groq.configured
                  ? 'Configured (hidden for security)'
                  : 'Missing in backend/.env'}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">Configured Model</dt>
              <dd className="font-mono text-blue-300">
                {activeHealth?.integrations.groq.model || 'Unknown'}
              </dd>
            </div>
          </dl>
        </section>

        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 shadow-lg shadow-black/20 space-y-4">
          <div className="flex items-center justify-between border-b border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <Brain className="h-4 w-4 text-purple-400" />
              <h3 className="text-sm font-semibold text-white">
                Hindsight Cloud Memory Provider
              </h3>
            </div>
            {activeHealth && (
              <ReachabilityBadge
                state={activeHealth.integrations.hindsight.reachable}
              />
            )}
          </div>

          <dl className="space-y-2.5 text-xs">
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">Python SDK Installed</dt>
              <dd className="text-slate-200 font-medium">
                {activeHealth?.integrations.hindsight.sdk_installed ? 'Yes' : 'No'}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">API Key Configured</dt>
              <dd
                className={`font-medium ${
                  activeHealth?.integrations.hindsight.configured
                    ? 'text-emerald-300'
                    : 'text-amber-300'
                }`}
              >
                {activeHealth?.integrations.hindsight.configured
                  ? 'Configured (hidden for security)'
                  : 'Missing in backend/.env'}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">Cloud Endpoint</dt>
              <dd className="font-mono text-slate-300">
                {activeHealth?.integrations.hindsight.base_url || 'Unknown'}
              </dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt className="text-slate-400">Bank Identifier</dt>
              <dd className="font-mono text-blue-300">
                {activeHealth?.integrations.hindsight.bank_id || 'Unknown'}
              </dd>
            </div>
          </dl>
        </section>
      </div>

      {/* Organization Isolation, RBAC Role & Member Management */}
      {activeOrg && (
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 sm:p-6 shadow-lg shadow-black/20 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
            <div className="flex items-center gap-2.5">
              <Building2 className="h-5 w-5 text-cyan-400" />
              <div>
                <h2 className="text-sm font-semibold text-white">
                  Organization Tenant &amp; RBAC Access Control
                </h2>
                <p className="text-xs text-slate-400">
                  Isolated SQL ownership &amp; Hindsight bank (
                  <code className="text-cyan-300">{activeOrg.hindsight_bank_id}</code>)
                </p>
              </div>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-cyan-500/35 bg-cyan-500/10 px-3 py-1 text-xs font-semibold text-cyan-200 uppercase">
              <ShieldCheck className="h-3.5 w-3.5" />
              Your Role: {role}
            </span>
          </div>

          {orgActionErr && (
            <ErrorBanner title="Organization action failed" message={orgActionErr} />
          )}
          {orgActionMsg && (
            <div className="rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
              {orgActionMsg}
            </div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
            <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-3">
              <p className="font-semibold text-white">Organization Settings</p>
              {isAdmin ? (
                <>
                  <form onSubmit={handleRenameOrg} className="flex gap-2">
                    <input
                      type="text"
                      required
                      minLength={2}
                      maxLength={120}
                      value={orgNameInput}
                      onChange={(e) => setOrgNameInput(e.target.value)}
                      className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-100"
                    />
                    <button
                      type="submit"
                      className="rounded-lg bg-cyan-600 hover:bg-cyan-500 px-3 py-1.5 font-semibold text-white cursor-pointer"
                    >
                      Rename
                    </button>
                  </form>
                  <label className="flex items-start gap-2 pt-2 text-slate-300 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(activeOrg?.prevent_self_approval)}
                      onChange={(e) =>
                        void handleToggleSelfApproval(e.target.checked)
                      }
                      className="mt-0.5 rounded border-slate-700"
                    />
                    <span>
                      <strong className="text-white block">
                        Prevent Self-Approval of Remediation Requests
                      </strong>
                      <span className="text-[11px] text-slate-400">
                        Require a second engineer or admin to review remediation approvals.
                      </span>
                    </span>
                  </label>
                </>
              ) : (
                <p className="text-amber-200/90">
                  Admin role required to rename organization settings or manage members.
                </p>
              )}

              <div className="pt-2 border-t border-slate-800/80 space-y-2">
                <p className="text-slate-400">Create Additional Tenant Organization</p>
                <form onSubmit={handleCreateAnotherOrg} className="flex gap-2">
                  <input
                    type="text"
                    placeholder="New organization name"
                    value={newOrgInput}
                    onChange={(e) => setNewOrgInput(e.target.value)}
                    className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-100"
                  />
                  <button
                    type="submit"
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 hover:bg-slate-700 px-3 py-1.5 font-semibold text-slate-100 cursor-pointer"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Create
                  </button>
                </form>
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-2">
              <div className="flex items-center gap-2 font-semibold text-white">
                <Users className="h-4 w-4 text-purple-400" />
                Your Supabase Identity
              </div>
              <p className="text-slate-400">
                Share this <code className="text-slate-200">user_id</code> with another
                organization administrator to receive an invite:
              </p>
              <code className="block rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 font-mono text-[11px] text-cyan-300 break-all">
                {user?.id}
              </code>
            </div>
          </div>

          {/* Member Directory & Admin Controls */}
          <div className="space-y-3 text-xs">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-300">
              Organization Members ({members.length})
            </h3>
            <div className="space-y-2">
              {members.map((m) => (
                <div
                  key={m.id}
                  className="rounded-lg border border-slate-800 bg-slate-950/60 p-3 flex flex-wrap items-center justify-between gap-2"
                >
                  <div>
                    <p className="font-semibold text-slate-100">
                      {m.user_email || m.user_id}
                    </p>
                    <p className="font-mono text-[11px] text-slate-500">
                      {m.user_id} · Status: {m.status}
                    </p>
                  </div>

                  {isAdmin ? (
                    <div className="flex items-center gap-2">
                      <select
                        aria-label={`Role for ${m.user_email || m.user_id}`}
                        value={m.role}
                        onChange={(e) =>
                          void handleUpdateMember(m.id, {
                            role: e.target.value as OrgRole,
                          })
                        }
                        className="rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-xs text-slate-200"
                      >
                        <option value="admin">admin</option>
                        <option value="engineer">engineer</option>
                        <option value="viewer">viewer</option>
                      </select>
                      <button
                        type="button"
                        onClick={() =>
                          void handleUpdateMember(m.id, {
                            status: m.status === 'active' ? 'suspended' : 'active',
                          })
                        }
                        className="rounded-md border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] text-slate-300 hover:bg-slate-800 cursor-pointer"
                      >
                        {m.status === 'active' ? 'Suspend' : 'Activate'}
                      </button>
                      <button
                        type="button"
                        onClick={() => void handleRemoveMember(m.id)}
                        className="rounded-md border border-red-500/35 bg-red-500/10 p-1 text-red-300 hover:bg-red-500/20 cursor-pointer"
                        title="Remove member"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <span className="rounded-full border border-slate-700 bg-slate-900 px-2.5 py-0.5 uppercase text-[10px] text-slate-300">
                      {m.role}
                    </span>
                  )}
                </div>
              ))}
            </div>

            {isAdmin && (
              <form
                onSubmit={handleAddMember}
                className="rounded-xl border border-slate-800 bg-slate-950/60 p-4 space-y-3"
              >
                <p className="font-semibold text-white flex items-center gap-1.5">
                  <UserPlus className="h-3.5 w-3.5 text-emerald-400" />
                  Add Organization Member
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <input
                    type="text"
                    required
                    placeholder="Supabase User ID (sub UUID)"
                    value={memberUserId}
                    onChange={(e) => setMemberUserId(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-100"
                  />
                  <input
                    type="email"
                    placeholder="Member email (optional label)"
                    value={memberEmail}
                    onChange={(e) => setMemberEmail(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-100"
                  />
                  <select
                    value={memberRole}
                    onChange={(e) => setMemberRole(e.target.value as OrgRole)}
                    className="rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-slate-100"
                  >
                    <option value="engineer">engineer (investigate/resolve)</option>
                    <option value="viewer">viewer (read-only)</option>
                    <option value="admin">admin (full access)</option>
                  </select>
                </div>
                <button
                  type="submit"
                  className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 px-3.5 py-1.5 font-semibold text-white cursor-pointer"
                >
                  <UserPlus className="h-3.5 w-3.5" />
                  Add Member
                </button>
              </form>
            )}

            {isAdmin && legacySummary && legacySummary.total_unassigned > 0 && (
              <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <p className="font-semibold text-amber-200">
                    Unassigned Pre-Migration Records Detected ({legacySummary.total_unassigned})
                  </p>
                  <p className="text-amber-100/80 mt-0.5">
                    Existing rows created prior to multi-tenancy have no owner. As Admin, you can explicitly assign them to <strong>{activeOrg.name}</strong>.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleMigrateUnassigned()}
                  className="rounded-lg bg-amber-600 hover:bg-amber-500 px-3 py-1.5 font-semibold text-white cursor-pointer"
                >
                  Assign Legacy Records to This Org
                </button>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Application Info & AI Safety Guardrails */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="rounded-xl border border-slate-800 bg-[#0b1324] p-5 space-y-3 shadow-lg shadow-black/20">
          <h3 className="text-sm font-semibold text-white">
            Application Information
          </h3>
          <dl className="space-y-2 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-400">Project</dt>
              <dd className="text-slate-200 font-medium">
                IncidentMind AI (Hack with Hyderabad 4.0)
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Frontend Stack</dt>
              <dd className="text-slate-200">
                React + Vite + TypeScript + Tailwind CSS + Recharts
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Backend Stack</dt>
              <dd className="text-slate-200">
                Python + Flask + SQLAlchemy + PostgreSQL/SQLite + Groq + Hindsight
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Auth Provider</dt>
              <dd className="text-slate-200">
                Supabase Auth ({supabaseConfigured ? 'Frontend OK' : 'Unconfigured'} ·{' '}
                {activeHealth?.auth?.configured ? 'Backend JWT OK' : 'Backend Unconfigured'})
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-400">Signed-in Engineer</dt>
              <dd className="text-emerald-300 font-medium">
                {user?.email ?? 'Not signed in'}
              </dd>
            </div>
          </dl>
          {user && (
            <div className="pt-2 border-t border-slate-800">
              <button
                type="button"
                onClick={() => void signOut()}
                className="inline-flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 cursor-pointer"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sign Out of Session
              </button>
            </div>
          )}
        </section>

        <section className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-5 space-y-2.5">
          <div className="flex items-center gap-2 text-amber-300">
            <ShieldAlert className="h-4 w-4" />
            <h3 className="text-sm font-semibold text-amber-200">
              AI Safety &amp; Operational Guardrails
            </h3>
          </div>
          <ul className="space-y-1.5 text-xs text-amber-100/90 list-disc pl-4">
            <li>
              Secrets, bearer tokens, passwords, and private keys are redacted before any
              telemetry reaches Groq or Hindsight.
            </li>
            <li>
              AI root causes are ranked hypotheses with bounded confidence (0–100%), never
              treated as confirmed facts.
            </li>
            <li>
              Recommended actions require human engineer review—no automated production
              command execution exists.
            </li>
            <li>
              Only engineer-verified resolutions are retained in Hindsight Cloud memory.
            </li>
          </ul>
        </section>
      </div>
    </div>
  );
}
