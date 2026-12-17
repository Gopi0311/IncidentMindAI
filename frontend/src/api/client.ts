import { AUTH_EXPIRED_EVENT } from '../context/AuthContext';
import { supabase } from '../lib/supabase';
import type {
  AgentCatalogItem,
  AgentOrchestrationRun,
  ApprovalsListResponse,
  AuditLogsListResponse,
  CancelOrchestrationResponse,
  CreateIncidentPayload,
  DashboardStatsResponse,
  DeleteIncidentResponse,
  DemoScenarioResponse,
  DetectedAnomaly,
  HealthResponse,
  InAppNotification,
  Incident,
  IncidentActivityResponse,
  IncidentAssigneeResponse,
  IncidentAssignmentHistoryEntry,
  IncidentComment,
  IncidentDetail,
  IncidentFilters,
  IncidentListResponse,
  IngestTelemetryPayload,
  IngestTelemetryResponse,
  InvestigateResponse,
  LearningCurveResponse,
  LegacyUnassignedResponse,
  MemoryIntelligenceResponse,
  MemoryRecallPayload,
  MemoryRecallResponse,
  MigrateUnassignedResponse,
  MonitoringConfig,
  MonitoringConfigPayload,
  MonitoringOverviewResponse,
  NotificationsListResponse,
  ObservabilityMetricsResponse,
  Organization,
  OrganizationMembership,
  OrgRole,
  RemediationApproval,
  RequestApprovalPayload,
  ResolveIncidentPayload,
  ResolveIncidentResponse,
  RetryOrchestrationAgentResponse,
  ReviewApprovalPayload,
  StartOrchestrationResponse,
  SubmitInvestigationFeedbackPayload,
  SubmitInvestigationFeedbackResponse,
  UpdateIncidentPayload,
} from '../types/incident';

const DEFAULT_TIMEOUT_MS = 15000;
const AI_INVESTIGATION_TIMEOUT_MS = 45000;

let activeOrganizationId: number | null = null;

export function setActiveOrganizationId(orgId: number | null): void {
  activeOrganizationId = orgId;
}

export function getActiveOrganizationId(): number | null {
  return activeOrganizationId;
}

export const API_BASE_URL =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)
    ?.trim()
    .replace(/\/+$/, '') || '/api';

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(message: string, status = 0, code = 'network_error') {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.code = code;
  }
}

interface BackendErrorBody {
  error?: {
    code?: string;
    message?: string;
  };
}

async function getAccessToken(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

async function refreshAccessToken(): Promise<string | null> {
  if (!supabase) return null;
  const { data, error } = await supabase.auth.refreshSession();
  if (error) return null;
  return data.session?.access_token ?? null;
}

async function executeFetch<T>(
  path: string,
  options: {
    method: string;
    body?: unknown;
    timeoutMs: number;
    signal?: AbortSignal;
    token: string | null;
  }
): Promise<T> {
  const { method, body, timeoutMs, signal, token } = options;

  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  const forwardAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      controller.abort();
    } else {
      signal.addEventListener('abort', forwardAbort, { once: true });
    }
  }

  const headers: Record<string, string> = {};
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  if (activeOrganizationId !== null) {
    headers['X-Organization-Id'] = String(activeOrganizationId);
  }

  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal,
    });

    const contentType = response.headers.get('content-type') || '';
    const isJson = contentType.includes('application/json');
    const parsed = isJson ? ((await response.json()) as unknown) : null;

    if (!response.ok) {
      const errBody = parsed as BackendErrorBody | null;
      const msg =
        errBody?.error?.message ||
        `Request failed with HTTP ${response.status} ${response.statusText}`;
      const code = errBody?.error?.code || 'http_error';
      throw new ApiClientError(msg, response.status, code);
    }

    return parsed as T;
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err instanceof Error && err.name === 'AbortError') {
      if (signal?.aborted) {
        throw err;
      }
      throw new ApiClientError(
        `Request timed out after ${Math.round(timeoutMs / 1000)}s.`,
        408,
        'timeout'
      );
    }
    throw new ApiClientError(
      'Unable to reach the IncidentMind Flask backend. Verify the API server is running.',
      0,
      'connection_error'
    );
  } finally {
    window.clearTimeout(timer);
    if (signal) {
      signal.removeEventListener('abort', forwardAbort);
    }
  }
}

async function notifyAndSignOut(message: string): Promise<void> {
  // Never destroy a valid user session when the backend itself is misconfigured
  if (message.toLowerCase().includes('not configured on the server')) {
    return;
  }
  window.dispatchEvent(
    new CustomEvent(AUTH_EXPIRED_EVENT, { detail: { message } })
  );
  await supabase?.auth.signOut();
}

async function requestJson<T>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    timeoutMs?: number;
    signal?: AbortSignal;
    requireAuth?: boolean;
  } = {}
): Promise<T> {
  const {
    method = 'GET',
    body,
    timeoutMs = DEFAULT_TIMEOUT_MS,
    signal,
    requireAuth = true,
  } = options;

  const token = requireAuth ? await getAccessToken() : null;

  try {
    return await executeFetch<T>(path, {
      method,
      body,
      timeoutMs,
      signal,
      token,
    });
  } catch (err) {
    if (
      requireAuth &&
      err instanceof ApiClientError &&
      err.status === 401
    ) {
      if (err.message.toLowerCase().includes('not configured on the server')) {
        throw err;
      }
      const refreshed = await refreshAccessToken();
      if (refreshed) {
        try {
          return await executeFetch<T>(path, {
            method,
            body,
            timeoutMs,
            signal,
            token: refreshed,
          });
        } catch (retryErr) {
          if (retryErr instanceof ApiClientError && retryErr.status === 401) {
            await notifyAndSignOut(retryErr.message);
          }
          throw retryErr;
        }
      }
      await notifyAndSignOut(err.message);
    }
    throw err;
  }
}

export function getHealth(
  options: { probe?: boolean; signal?: AbortSignal } = {}
): Promise<HealthResponse> {
  const query = options.probe ? '?probe=true' : '';
  return requestJson<HealthResponse>(`/health${query}`, {
    signal: options.signal,
    timeoutMs: options.probe ? 12000 : 8000,
    requireAuth: Boolean(options.probe),
  });
}

export function getCurrentUser(signal?: AbortSignal): Promise<{
  id: string;
  email: string | null;
  role: string | null;
}> {
  return requestJson('/auth/me', { signal });
}

export function getDashboardStats(
  signal?: AbortSignal
): Promise<DashboardStatsResponse> {
  return requestJson<DashboardStatsResponse>('/dashboard/stats', { signal });
}

export function getIncidents(
  filters: IncidentFilters = {},
  signal?: AbortSignal
): Promise<IncidentListResponse> {
  const params = new URLSearchParams();
  if (filters.status) params.set('status', filters.status);
  if (filters.severity) params.set('severity', filters.severity);
  if (filters.service) params.set('service', filters.service);
  if (filters.q) params.set('q', filters.q);
  if (filters.page) params.set('page', String(filters.page));
  if (filters.per_page) params.set('per_page', String(filters.per_page));

  const query = params.toString();
  return requestJson<IncidentListResponse>(
    `/incidents${query ? `?${query}` : ''}`,
    { signal }
  );
}

export function createIncident(
  payload: CreateIncidentPayload
): Promise<Incident> {
  return requestJson<Incident>('/incidents', {
    method: 'POST',
    body: payload,
  });
}

export function getIncidentDetail(
  id: number | string,
  signal?: AbortSignal
): Promise<IncidentDetail> {
  return requestJson<IncidentDetail>(`/incidents/${id}`, { signal });
}

export function updateIncident(
  id: number | string,
  payload: UpdateIncidentPayload
): Promise<Incident> {
  return requestJson<Incident>(`/incidents/${id}`, {
    method: 'PATCH',
    body: payload,
  });
}

export function deleteIncident(
  id: number | string,
  force = false
): Promise<DeleteIncidentResponse> {
  const query = force ? '?force=true' : '';
  return requestJson<DeleteIncidentResponse>(`/incidents/${id}${query}`, {
    method: 'DELETE',
  });
}

export function investigateIncident(
  id: number | string,
  options?: { use_memory?: boolean }
): Promise<InvestigateResponse> {
  return requestJson<InvestigateResponse>(`/incidents/${id}/investigate`, {
    method: 'POST',
    body: options !== undefined ? options : undefined,
    timeoutMs: AI_INVESTIGATION_TIMEOUT_MS,
  });
}

export function resolveIncident(
  id: number | string,
  payload: ResolveIncidentPayload
): Promise<ResolveIncidentResponse> {
  return requestJson<ResolveIncidentResponse>(`/incidents/${id}/resolve`, {
    method: 'POST',
    body: payload,
    timeoutMs: 25000,
  });
}

export function recallMemories(
  payload: MemoryRecallPayload
): Promise<MemoryRecallResponse> {
  return requestJson<MemoryRecallResponse>('/memory/recall', {
    method: 'POST',
    body: payload,
    timeoutMs: 20000,
  });
}

export function getMemoryIntelligence(
  signal?: AbortSignal
): Promise<MemoryIntelligenceResponse> {
  return requestJson<MemoryIntelligenceResponse>('/memory/intelligence', {
    signal,
  });
}

export function getLearningCurve(
  signal?: AbortSignal
): Promise<LearningCurveResponse> {
  return requestJson<LearningCurveResponse>('/dashboard/learning-curve', {
    signal,
  });
}

export function runDemoScenario(): Promise<DemoScenarioResponse> {
  return requestJson<DemoScenarioResponse>('/demo/scenario', {
    method: 'POST',
    timeoutMs: 60000,
  });
}

export function submitInvestigationFeedback(
  incidentId: number | string,
  investigationId: number | string,
  payload: SubmitInvestigationFeedbackPayload
): Promise<SubmitInvestigationFeedbackResponse> {
  return requestJson<SubmitInvestigationFeedbackResponse>(
    `/incidents/${incidentId}/investigations/${investigationId}/feedback`,
    {
      method: 'POST',
      body: payload,
    }
  );
}

export function getIncidentActivity(
  incidentId: number | string,
  options: { page?: number; per_page?: number; signal?: AbortSignal } = {}
): Promise<IncidentActivityResponse> {
  const params = new URLSearchParams();
  if (options.page) params.set('page', String(options.page));
  if (options.per_page) params.set('per_page', String(options.per_page));
  const query = params.toString();
  return requestJson<IncidentActivityResponse>(
    `/incidents/${incidentId}/activity${query ? `?${query}` : ''}`,
    { signal: options.signal }
  );
}

export function getInvestigationActivity(
  incidentId: number | string,
  investigationId: number | string,
  options: { page?: number; per_page?: number; signal?: AbortSignal } = {}
): Promise<IncidentActivityResponse> {
  const params = new URLSearchParams();
  if (options.page) params.set('page', String(options.page));
  if (options.per_page) params.set('per_page', String(options.per_page));
  const query = params.toString();
  return requestJson<IncidentActivityResponse>(
    `/incidents/${incidentId}/investigations/${investigationId}/activity${query ? `?${query}` : ''}`,
    { signal: options.signal }
  );
}

export function getObservabilityMetrics(
  signal?: AbortSignal
): Promise<ObservabilityMetricsResponse> {
  return requestJson<ObservabilityMetricsResponse>('/dashboard/observability', {
    signal,
  });
}

export function getMonitoringOverview(
  filters: { service?: string; environment?: string; limit?: number } = {},
  signal?: AbortSignal
): Promise<MonitoringOverviewResponse> {
  const params = new URLSearchParams();
  if (filters.service) params.set('service', filters.service);
  if (filters.environment) params.set('environment', filters.environment);
  if (filters.limit) params.set('limit', String(filters.limit));
  const query = params.toString();
  return requestJson<MonitoringOverviewResponse>(
    `/monitoring/overview${query ? `?${query}` : ''}`,
    { signal }
  );
}

export function ingestTelemetry(
  payload: IngestTelemetryPayload
): Promise<IngestTelemetryResponse> {
  return requestJson<IngestTelemetryResponse>('/monitoring/telemetry', {
    method: 'POST',
    body: payload,
    timeoutMs: AI_INVESTIGATION_TIMEOUT_MS,
  });
}

export function updateMonitoringConfig(
  payload: MonitoringConfigPayload
): Promise<MonitoringConfig> {
  return requestJson<MonitoringConfig>('/monitoring/config', {
    method: 'PATCH',
    body: payload,
  });
}

export function updateAnomalyStatus(
  anomalyId: number | string,
  status: 'active' | 'acknowledged' | 'resolved'
): Promise<DetectedAnomaly> {
  return requestJson<DetectedAnomaly>(`/monitoring/alerts/${anomalyId}`, {
    method: 'PATCH',
    body: { status },
  });
}

export function getAgentCatalog(
  signal?: AbortSignal
): Promise<{ agents: AgentCatalogItem[] }> {
  return requestJson<{ agents: AgentCatalogItem[] }>('/agents/catalog', {
    signal,
  });
}

export function startOrchestration(
  incidentId: number | string,
  options: { use_memory?: boolean; force?: boolean } = {}
): Promise<StartOrchestrationResponse> {
  return requestJson<StartOrchestrationResponse>(
    `/incidents/${incidentId}/orchestrate`,
    {
      method: 'POST',
      body: options,
      timeoutMs: AI_INVESTIGATION_TIMEOUT_MS,
    }
  );
}

export function listIncidentOrchestrations(
  incidentId: number | string,
  signal?: AbortSignal
): Promise<{
  incident_id: number;
  incident_key: string;
  runs: AgentOrchestrationRun[];
}> {
  return requestJson(`/incidents/${incidentId}/orchestrations`, { signal });
}

export function getOrchestrationRun(
  incidentId: number | string,
  runId: number | string,
  signal?: AbortSignal
): Promise<{
  orchestration: AgentOrchestrationRun;
}> {
  return requestJson(`/incidents/${incidentId}/orchestrations/${runId}`, {
    signal,
  });
}

export function cancelOrchestration(
  incidentId: number | string,
  runId: number | string
): Promise<CancelOrchestrationResponse> {
  return requestJson<CancelOrchestrationResponse>(
    `/incidents/${incidentId}/orchestrations/${runId}/cancel`,
    {
      method: 'POST',
    }
  );
}

export function retryOrchestrationAgent(
  incidentId: number | string,
  runId: number | string,
  agentKey: string
): Promise<RetryOrchestrationAgentResponse> {
  return requestJson<RetryOrchestrationAgentResponse>(
    `/incidents/${incidentId}/orchestrations/${runId}/agents/${agentKey}/retry`,
    {
      method: 'POST',
      timeoutMs: AI_INVESTIGATION_TIMEOUT_MS,
    }
  );
}

export function getOrganizations(
  signal?: AbortSignal
): Promise<{ organizations: Organization[] }> {
  return requestJson<{ organizations: Organization[] }>('/organizations', {
    signal,
  });
}

export function createOrganization(payload: {
  name: string;
  slug?: string;
}): Promise<{ organization: Organization; membership: OrganizationMembership }> {
  return requestJson('/organizations', {
    method: 'POST',
    body: payload,
  });
}

export function updateOrganization(
  orgId: number,
  payload: { name?: string; prevent_self_approval?: boolean }
): Promise<{ organization: Organization }> {
  return requestJson(`/organizations/${orgId}`, {
    method: 'PATCH',
    body: payload,
  });
}

export function getOrgMembers(
  orgId: number,
  signal?: AbortSignal
): Promise<{ organization_id: number; members: OrganizationMembership[] }> {
  return requestJson(`/organizations/${orgId}/members`, { signal });
}

export function addOrgMember(
  orgId: number,
  payload: { user_id: string; user_email?: string; role: OrgRole }
): Promise<{ membership: OrganizationMembership }> {
  return requestJson(`/organizations/${orgId}/members`, {
    method: 'POST',
    body: payload,
  });
}

export function updateOrgMember(
  orgId: number,
  membershipId: number,
  payload: { role?: OrgRole; status?: 'active' | 'suspended' }
): Promise<{ membership: OrganizationMembership }> {
  return requestJson(`/organizations/${orgId}/members/${membershipId}`, {
    method: 'PATCH',
    body: payload,
  });
}

export function removeOrgMember(
  orgId: number,
  membershipId: number
): Promise<{ deleted: boolean; id: number }> {
  return requestJson(`/organizations/${orgId}/members/${membershipId}`, {
    method: 'DELETE',
  });
}

export function getLegacyUnassigned(
  orgId: number,
  signal?: AbortSignal
): Promise<LegacyUnassignedResponse> {
  return requestJson<LegacyUnassignedResponse>(
    `/organizations/${orgId}/legacy-unassigned`,
    { signal }
  );
}

export function migrateUnassignedRecords(
  orgId: number
): Promise<MigrateUnassignedResponse> {
  return requestJson<MigrateUnassignedResponse>(
    `/organizations/${orgId}/migrate-unassigned`,
    { method: 'POST' }
  );
}

export function getApprovals(
  params: { status?: string; incident_id?: number; page?: number; per_page?: number } = {},
  signal?: AbortSignal
): Promise<ApprovalsListResponse> {
  const qs = new URLSearchParams();
  if (params.status) qs.set('status', params.status);
  if (params.incident_id !== undefined) qs.set('incident_id', String(params.incident_id));
  if (params.page !== undefined) qs.set('page', String(params.page));
  if (params.per_page !== undefined) qs.set('per_page', String(params.per_page));
  const query = qs.toString() ? `?${qs.toString()}` : '';
  return requestJson<ApprovalsListResponse>(`/approvals${query}`, { signal });
}

export function getIncidentApprovals(
  incidentId: number | string,
  signal?: AbortSignal
): Promise<ApprovalsListResponse> {
  return requestJson<ApprovalsListResponse>(`/incidents/${incidentId}/approvals`, {
    signal,
  });
}

export function requestRemediationApproval(
  incidentId: number | string,
  payload: RequestApprovalPayload
): Promise<{ approval: RemediationApproval }> {
  return requestJson<{ approval: RemediationApproval }>(
    `/incidents/${incidentId}/approvals`,
    {
      method: 'POST',
      body: payload,
    }
  );
}

export function reviewRemediationApproval(
  approvalId: number | string,
  payload: ReviewApprovalPayload
): Promise<{ approval: RemediationApproval }> {
  return requestJson<{ approval: RemediationApproval }>(
    `/approvals/${approvalId}/decision`,
    {
      method: 'POST',
      body: payload,
    }
  );
}

export function getIncidentComments(
  incidentId: number | string,
  signal?: AbortSignal
): Promise<{ incident_id: number; items: IncidentComment[] }> {
  return requestJson(`/incidents/${incidentId}/comments`, { signal });
}

export function createIncidentComment(
  incidentId: number | string,
  message: string
): Promise<{ comment: IncidentComment }> {
  return requestJson(`/incidents/${incidentId}/comments`, {
    method: 'POST',
    body: { message },
  });
}

export function updateIncidentComment(
  incidentId: number | string,
  commentId: number | string,
  message: string
): Promise<{ comment: IncidentComment }> {
  return requestJson(`/incidents/${incidentId}/comments/${commentId}`, {
    method: 'PATCH',
    body: { message },
  });
}

export function deleteIncidentComment(
  incidentId: number | string,
  commentId: number | string
): Promise<{ deleted: boolean; comment_id: number }> {
  return requestJson(`/incidents/${incidentId}/comments/${commentId}`, {
    method: 'DELETE',
  });
}

export function getIncidentAssignee(
  incidentId: number | string,
  signal?: AbortSignal
): Promise<IncidentAssigneeResponse> {
  return requestJson<IncidentAssigneeResponse>(`/incidents/${incidentId}/assignee`, {
    signal,
  });
}

export function assignIncident(
  incidentId: number | string,
  payload: { assignee_user_id: string | null; reason?: string }
): Promise<{ incident: Incident; assignment: IncidentAssignmentHistoryEntry }> {
  return requestJson(`/incidents/${incidentId}/assignee`, {
    method: 'PATCH',
    body: payload,
  });
}

export function getNotifications(
  params: { unread_only?: boolean; page?: number; per_page?: number } = {},
  signal?: AbortSignal
): Promise<NotificationsListResponse> {
  const qs = new URLSearchParams();
  if (params.unread_only) qs.set('unread_only', 'true');
  if (params.page !== undefined) qs.set('page', String(params.page));
  if (params.per_page !== undefined) qs.set('per_page', String(params.per_page));
  const query = qs.toString() ? `?${qs.toString()}` : '';
  return requestJson<NotificationsListResponse>(`/notifications${query}`, { signal });
}

export function markNotificationRead(
  notificationId: number | string
): Promise<{ notification: InAppNotification }> {
  return requestJson(`/notifications/${notificationId}/read`, { method: 'POST' });
}

export function markAllNotificationsRead(): Promise<{ marked_read: number }> {
  return requestJson('/notifications/read-all', { method: 'POST' });
}

export function getAuditLogs(
  params: { incident_id?: number; action_type?: string; page?: number; per_page?: number } = {},
  signal?: AbortSignal
): Promise<AuditLogsListResponse> {
  const qs = new URLSearchParams();
  if (params.incident_id !== undefined) qs.set('incident_id', String(params.incident_id));
  if (params.action_type) qs.set('action_type', params.action_type);
  if (params.page !== undefined) qs.set('page', String(params.page));
  if (params.per_page !== undefined) qs.set('per_page', String(params.per_page));
  const query = qs.toString() ? `?${qs.toString()}` : '';
  return requestJson<AuditLogsListResponse>(`/audit-logs${query}`, { signal });
}
