import {
  useCallback,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import {
  createOrganization,
  getOrganizations,
  setActiveOrganizationId,
} from '../api/client';
import { useAuth } from '../hooks/useAuth';
import type { Organization, OrgRole } from '../types/incident';
import { extractErrorMessage } from '../utils/format';
import { OrgContext } from './orgContextStore';

function getStorageKey(userId: string): string {
  return `incidentmind_active_org:${userId}`;
}

export function OrgProvider({ children }: { children: ReactNode }) {
  const { user, loading: authLoading } = useAuth();
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [activeOrgId, setActiveOrgIdState] = useState<number | null>(null);
  const [loadingOrgs, setLoadingOrgs] = useState<boolean>(true);
  const [orgError, setOrgError] = useState<string | null>(null);

  const applySelectedOrg = useCallback(
    (orgs: Organization[], preferredId?: number | null) => {
      if (orgs.length === 0) {
        setActiveOrganizationId(null);
        setActiveOrgIdState(null);
        return;
      }

      const savedRaw = user
        ? window.localStorage.getItem(getStorageKey(user.id))
        : null;
      const savedId = savedRaw ? Number(savedRaw) : null;

      const candidate =
        orgs.find((o) => o.id === preferredId) ??
        orgs.find((o) => o.id === savedId) ??
        orgs[0];

      setActiveOrganizationId(candidate.id);
      setActiveOrgIdState(candidate.id);
      if (user) {
        window.localStorage.setItem(getStorageKey(user.id), String(candidate.id));
      }
    },
    [user]
  );

  const refreshOrganizations = useCallback(async () => {
    if (!user) return;
    setLoadingOrgs(true);
    try {
      const res = await getOrganizations();
      setOrganizations(res.organizations);
      applySelectedOrg(res.organizations, activeOrgId);
      setOrgError(null);
    } catch (err) {
      setOrgError(extractErrorMessage(err, 'Failed to load organizations.'));
    } finally {
      setLoadingOrgs(false);
    }
  }, [activeOrgId, applySelectedOrg, user]);

  useEffect(() => {
    if (authLoading) return undefined;
    if (!user) {
      setActiveOrganizationId(null);
      return undefined;
    }

    const controller = new AbortController();
    async function loadOrgs() {
      try {
        const res = await getOrganizations(controller.signal);
        if (controller.signal.aborted) return;
        setOrganizations(res.organizations);
        applySelectedOrg(res.organizations);
        setOrgError(null);
      } catch (err) {
        if (controller.signal.aborted) return;
        setOrgError(extractErrorMessage(err, 'Failed to load organizations.'));
      } finally {
        if (!controller.signal.aborted) setLoadingOrgs(false);
      }
    }

    void loadOrgs();
    return () => controller.abort();
  }, [applySelectedOrg, authLoading, user]);

  const selectOrganization = useCallback(
    (orgId: number) => {
      const match = organizations.find((o) => o.id === orgId);
      if (!match) return;
      setActiveOrganizationId(match.id);
      setActiveOrgIdState(match.id);
      if (user) {
        window.localStorage.setItem(getStorageKey(user.id), String(match.id));
      }
    },
    [organizations, user]
  );

  const createFirstOrNewOrg = useCallback(
    async (name: string): Promise<Organization> => {
      const created = await createOrganization({ name });
      const res = await getOrganizations();
      setOrganizations(res.organizations);
      applySelectedOrg(res.organizations, created.organization.id);
      setOrgError(null);
      return created.organization;
    },
    [applySelectedOrg]
  );

  const activeOrg =
    organizations.find((o) => o.id === activeOrgId) ?? organizations[0] ?? null;
  const role: OrgRole | null = activeOrg?.role ?? null;
  const isAdmin = role === 'admin';
  const canWrite = role === 'admin' || role === 'engineer';
  const isViewer = role === 'viewer';

  return (
    <OrgContext.Provider
      value={{
        organizations,
        activeOrg,
        activeOrgId: activeOrg?.id ?? null,
        role,
        isAdmin,
        canWrite,
        isViewer,
        loadingOrgs,
        orgError,
        selectOrganization,
        refreshOrganizations,
        createFirstOrNewOrg,
      }}
    >
      {children}
    </OrgContext.Provider>
  );
}
