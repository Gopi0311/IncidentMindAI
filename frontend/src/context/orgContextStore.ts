import { createContext } from 'react';
import type { Organization, OrgRole } from '../types/incident';

export interface OrgContextValue {
  organizations: Organization[];
  activeOrg: Organization | null;
  activeOrgId: number | null;
  role: OrgRole | null;
  isAdmin: boolean;
  canWrite: boolean;
  isViewer: boolean;
  loadingOrgs: boolean;
  orgError: string | null;
  selectOrganization: (orgId: number) => void;
  refreshOrganizations: () => Promise<void>;
  createFirstOrNewOrg: (name: string) => Promise<Organization>;
}

export const OrgContext = createContext<OrgContextValue | undefined>(undefined);
