export type Severity = 'critical' | 'high' | 'medium' | 'low';
export type IncidentStatus = 'open' | 'investigating' | 'resolved';
export type Environment = 'production' | 'staging' | 'development' | 'qa';
export type ReachabilityState =
  | 'unknown'
  | 'not_configured'
  | 'reachable'
  | 'unreachable';

export interface HealthResponse {
  status: 'ok' | 'degraded';
  service: string;
  timestamp: string;
  database: {
    engine: string;
    status: string;
  };
  auth?: {
    provider: string;
    configured: boolean;
  };
  integrations: {
    groq: {
      sdk_installed: boolean;
      configured: boolean;
      reachable: ReachabilityState;
      model: string;
    };
    hindsight: {
      sdk_installed: boolean;
      configured: boolean;
      reachable: ReachabilityState;
      base_url: string;
      bank_id: string;
    };
  };
}

export interface RootCauseHypothesis {
  cause: string;
  title?: string;
  explanation?: string;
  confidence: number;
  confidence_reasoning?: string;
  supporting_current_evidence?: string[];
  supporting_historical_evidence?: string[];
  evidence_against?: string[];
  validation_steps?: string[];
  evidence: string[];
}

export interface RecommendedAction {
  action: string;
  reason: string;
  risk: 'low' | 'medium' | 'high';
  requires_approval: boolean;
}

export interface ResolutionRelevance {
  relevance_tier: 'high' | 'moderate' | 'low';
  is_applicable: boolean;
  proven_fix_allowed: boolean;
  advisory_status: string;
  rationale: string;
  signals?: {
    same_service: boolean;
    same_environment: boolean;
    same_category: boolean;
    matching_error_signatures: string[];
    matching_symptoms: string[];
    hindsight_relevance_score: number | null;
    engineer_verified: boolean;
  };
}

export interface MemoryRankingInfo {
  rank_position?: number;
  ranking_tier: 'primary' | 'secondary' | 'reference';
  ranking_factors: string[];
  hindsight_score_provided: boolean;
  sort_weight?: number;
  signals_matched?: {
    service: boolean;
    severity: boolean;
    environment: boolean;
    category: boolean;
    error_signatures: string[];
    symptom_terms: string[];
    verified_resolution: boolean;
    feedback_accurate: boolean | null;
  };
}

export interface EvidenceCorrelationReport {
  observed_facts: string[];
  supporting_correlations: string[];
  contradictory_signals: string[];
  inferred_relationships: string[];
  missing_evidence: string[];
}

export interface InvestigationFeedback {
  hypothesis_feedback: Record<string, 'useful' | 'incorrect'>;
  recommendation_feedback: Record<string, 'helpful' | 'not_helpful'>;
  actual_root_cause: string | null;
  updated_by?: string;
  updated_at?: string;
}

export interface SubmitInvestigationFeedbackPayload {
  hypothesis_feedback?: Record<string, 'useful' | 'incorrect'>;
  recommendation_feedback?: Record<string, 'helpful' | 'not_helpful'>;
  actual_root_cause?: string | null;
}

export interface SubmitInvestigationFeedbackResponse {
  investigation: Investigation;
  feedback: InvestigationFeedback;
  retained_in_hindsight: boolean;
}

export interface MemoryExplainability {
  source_incident_id: number | null;
  source_incident_key: string | null;
  source_incident_title: string | null;
  historical_summary?: string | null;
  service_name: string | null;
  environment: string | null;
  category: string | null;
  severity: string | null;
  verification_status: 'engineer_verified' | 'historical_context' | 'unverified';
  historical_root_cause: string | null;
  verified_resolution: string | null;
  prevention_notes: string | null;
  verified_by: string | null;
  stored_in_hindsight: boolean;
  feedback_confirmed_accurate?: boolean | null;
  ranking_boost?: number;
  ranking?: MemoryRankingInfo | null;
  relevance_score: number | null;
  relevance_scores: Record<string, number> | null;
  match_reasons: string[];
  differences_from_current?: string[];
  resolution_relevance?: ResolutionRelevance | null;
  influenced_investigation: boolean | null;
  influence_details: string | null;
}

export interface RecalledMemory {
  id: string | null;
  text: string;
  type: string | null;
  context: string | null;
  document_id: string | null;
  metadata: Record<string, string>;
  tags: string[];
  scores: Record<string, number> | null;
  occurred_start: string | null;
  mentioned_at: string | null;
  explainability?: MemoryExplainability;
}

export interface Investigation {
  id: number;
  incident_id: number;
  model_used: string;
  summary: string;
  root_causes: RootCauseHypothesis[];
  recommended_actions: RecommendedAction[];
  recalled_memories: RecalledMemory[];
  historical_comparison?: {
    similarities?: string[];
    differences?: string[];
    notes?: string;
  } | null;
  why_recommended?: {
    current_signals?: string[];
    historical_incidents_considered?: Array<{
      incident_id: number | null;
      incident_key: string;
      verification_status: string;
      relevance_tier: string;
      applicable: boolean;
      influenced: boolean | null;
    }>;
    verified_resolution_influenced?: boolean;
    missing_evidence?: string[];
    summary?: string;
  } | null;
  confidence_assessment?: {
    evidence_strength: 'strong' | 'moderate' | 'limited';
    calibration_status?: string;
    has_error_logs: boolean;
    independent_observations_count: number;
    relevant_verified_precedents: number;
    contradictory_signals_count: number;
    insufficient_evidence_flags: string[];
    factor_breakdown?: string[];
    top_confidence_reasoning: string;
  } | null;
  evidence_correlation?: EvidenceCorrelationReport | null;
  feedback?: InvestigationFeedback | null;
  missing_evidence?: string[];
  hindsight_status: 'used' | 'unavailable' | 'not_run' | 'skipped';
  memory_enabled?: boolean;
  latency_ms?: number | null;
  created_at: string;
}

export interface Resolution {
  id: number;
  incident_id: number;
  confirmed_root_cause: string;
  fix_applied: string;
  prevention_notes: string | null;
  verified_by: string;
  stored_in_hindsight: boolean;
  hypothesis_accurate?: boolean | null;
  created_at: string;
}

export interface Incident {
  id: number;
  incident_key: string;
  title: string;
  service_name: string;
  environment: Environment;
  severity: Severity;
  category: string;
  symptoms: string;
  error_logs: string | null;
  status: IncidentStatus;
  assigned_to_user_id?: string | null;
  assigned_to_email?: string | null;
  created_at: string;
  resolved_at: string | null;
  resolution_time_minutes: number | null;
}

export interface ProactiveHistoricalFix {
  fix_applied: string;
  incident_id: number | null;
  incident_key: string | null;
  verified_by: string;
  stored_in_hindsight: boolean;
}

export interface ProactivePattern {
  detected: boolean;
  matched_root_cause: string;
  recurrence_count: number;
  services: string[];
  matching_incidents: MemorySourceIncidentRef[];
  historical_fixes: ProactiveHistoricalFix[];
  advisory_only: boolean;
  requires_approval: boolean;
}

export interface IncidentDetail extends Incident {
  investigations: Investigation[];
  resolutions: Resolution[];
  proactive_pattern?: ProactivePattern | null;
}

export interface PaginationMeta {
  page: number;
  per_page: number;
  total: number;
  pages: number;
  has_next: boolean;
  has_prev: boolean;
}

export interface IncidentListResponse {
  items: Incident[];
  pagination: PaginationMeta;
}

export interface IncidentFilters {
  status?: string;
  severity?: string;
  service?: string;
  q?: string;
  page?: number;
  per_page?: number;
}

export interface CreateIncidentPayload {
  title: string;
  service_name: string;
  environment: Environment;
  severity: Severity;
  category: string;
  symptoms: string;
  error_logs?: string;
}

export interface UpdateIncidentPayload {
  title?: string;
  service_name?: string;
  environment?: Environment;
  severity?: Severity;
  category?: string;
  symptoms?: string;
  error_logs?: string | null;
  status?: IncidentStatus;
}

export interface DeleteIncidentResponse {
  deleted: boolean;
  id: number;
  incident_key: string;
}

export interface DashboardStatsResponse {
  total_incidents: number;
  open_incidents: number;
  investigating_incidents: number;
  resolved_incidents: number;
  critical_incidents: number;
  high_severity_incidents: number;
  severity_distribution: Record<Severity, number>;
  incidents_by_service: Array<{
    service_name: string;
    count: number;
  }>;
  average_resolution_time_minutes: number | null;
  recent_incidents: Incident[];
  ai_accuracy_metrics?: {
    evaluated_resolutions: number;
    accurate_count: number;
    ai_accuracy_overall_pct: number | null;
    with_memory_evaluated: number;
    with_memory_accurate: number;
    ai_accuracy_with_memory_pct: number | null;
  };
}

export interface InvestigateResponse {
  investigation: Investigation;
  incident: Incident;
  recalled_memories: RecalledMemory[];
  memory_enabled?: boolean;
  warnings: string[];
  providers: {
    groq: {
      status: string;
      model: string;
    };
    hindsight: {
      status: 'used' | 'unavailable' | 'skipped';
      bank_id: string;
      recalled_count: number;
      error: string | null;
    };
  };
  latency_ms: {
    hindsight: number;
    groq: number;
    total: number;
  };
  limitations: string[];
}

export interface ResolveIncidentPayload {
  confirmed_root_cause: string;
  fix_applied: string;
  prevention_notes?: string;
  verified_by: string;
  top_hypothesis_correct?: boolean | null;
}

export interface ResolveIncidentResponse {
  incident: Incident;
  resolution: Resolution;
  memory_sync: {
    status: 'synced' | 'already_synced' | 'failed';
    stored_in_hindsight: boolean;
    duplicate_prevented: boolean;
    bank_id?: string;
    document_id?: string;
    operation_id?: string | null;
    error: string | null;
  };
}

export interface MemoryRecallPayload {
  query: string;
  service_name?: string;
  environment?: string;
}

export interface MemoryRecallResponse {
  query: string;
  filters: {
    service_name: string | null;
    environment: string | null;
  };
  hindsight_status: 'used' | 'unavailable';
  bank_id: string;
  error: string | null;
  latency_ms: number;
  count: number;
  memories: RecalledMemory[];
}

export interface MemorySourceIncidentRef {
  incident_id: number;
  incident_key: string;
  title: string;
  service_name: string;
  environment: string;
  severity: Severity;
  verified_by: string;
  stored_in_hindsight: boolean;
  resolved_at: string | null;
}

export interface RootCauseGroup {
  group_id: string;
  canonical_root_cause: string;
  fact_source: 'engineer_verified';
  recurrence_count: number;
  services: string[];
  environments: string[];
  categories: string[];
  synced_count: number;
  source_incidents: MemorySourceIncidentRef[];
}

export interface VerifiedResolutionIntelligence {
  id: number;
  incident_id: number;
  incident_key: string | null;
  incident_title: string | null;
  service_name: string | null;
  environment: string | null;
  severity: Severity | null;
  category: string | null;
  confirmed_root_cause: string;
  fix_applied: string;
  prevention_notes: string | null;
  verified_by: string;
  stored_in_hindsight: boolean;
  sync_status: 'synced' | 'pending_or_failed';
  created_at: string | null;
}

export interface RunbookProcedure {
  action: string;
  verified_by: string;
  source_incident_id: number | null;
  source_incident_key: string | null;
  stored_in_hindsight: boolean;
}

export interface RunbookIntelligenceItem {
  runbook_id: string;
  title: string;
  root_cause_pattern: string;
  services: string[];
  verified_occurrences: number;
  procedures: RunbookProcedure[];
  prevention_notes: string[];
  source_incidents: MemorySourceIncidentRef[];
  advisory_only: boolean;
  guaranteed: boolean;
  requires_human_approval: boolean;
  disclaimer: string;
}

export interface MemoryIntelligenceResponse {
  metrics: {
    total_verified_resolutions: number;
    synced_to_hindsight: number;
    pending_or_failed_sync: number;
    unique_root_cause_patterns: number;
    total_investigations: number;
    investigations_with_hindsight: number;
    unverified_ai_hypotheses_count: number;
    hindsight_configured: boolean;
    hindsight_bank_id: string;
  };
  distinction_notice: string;
  root_cause_groups: RootCauseGroup[];
  verified_resolutions: VerifiedResolutionIntelligence[];
  runbook_intelligence: RunbookIntelligenceItem[];
}

export interface LearningCurvePoint {
  date: string;
  cumulative_verified_resolutions: number;
  recurring_root_cause_patterns: number;
  recurring_root_cause_incidents: number;
  mean_resolution_time_minutes: number | null;
  investigations_count: number;
  avg_confidence_pct: number | null;
  pct_citing_verified_fix: number | null;
}

export interface LearningReplayStage {
  stage: number;
  label: string;
  incident_id: number;
  incident_key: string;
  title: string;
  service_name: string;
  environment: Environment;
  severity: Severity;
  prior_verified_memories: number;
  referenced_incident_keys: string[];
  resolution_time_minutes: number | null;
  time_saved_vs_stage1_minutes: number | null;
  confirmed_root_cause: string;
  fix_applied: string;
  stored_in_hindsight: boolean;
  created_at: string | null;
}

export interface LearningCurveResponse {
  summary: {
    total_resolved_incidents: number;
    recurring_root_cause_patterns: number;
    total_investigations: number;
    pct_citing_verified_fix: number | null;
    avg_confidence_with_memory_pct: number | null;
    avg_confidence_without_memory_pct: number | null;
    mean_resolution_time_minutes: number | null;
  };
  timeline: LearningCurvePoint[];
  replay_stages: LearningReplayStage[];
}


export interface DemoScenarioResponse {
  incident: Incident;
  created_live_incident: boolean;
  seed_summary: {
    total_templates: number;
    inserted: number;
    skipped: number;
    retained_in_hindsight: number;
    retried_sync: number;
    failed_sync: number;
  } | null;
}

export type ActivityEventStatus = 'success' | 'running' | 'skipped' | 'failed';

export type ActivityEventType =
  | 'incident_received'
  | 'input_sanitized'
  | 'memory_recall_started'
  | 'memory_recall_completed'
  | 'memory_ranking_completed'
  | 'evidence_correlation_completed'
  | 'groq_analysis_started'
  | 'groq_analysis_completed'
  | 'recommendation_generated'
  | 'engineer_feedback_received'
  | 'resolution_verified'
  | 'memory_retained'
  | 'investigation_failed';

export interface AgentActivityEvent {
  id: number;
  incident_id: number;
  investigation_id: number | null;
  agent_name: string;
  event_type: ActivityEventType;
  event_title: string;
  description: string;
  status: ActivityEventStatus;
  duration_ms: number | null;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface IncidentActivityResponse {
  incident_id: number;
  incident_key: string;
  investigation_id: number | null;
  items: AgentActivityEvent[];
  pagination: PaginationMeta;
}

export interface ObservabilityMetricsResponse {
  total_investigations: number;
  successful_investigations: number;
  failed_investigations: number;
  average_investigation_duration_ms: number | null;
  memory_recall_attempts: number;
  memory_recall_success_count: number;
  memory_recall_skipped_count: number;
  memory_recall_success_rate_pct: number | null;
  groq_analysis_attempts: number;
  groq_analysis_success_count: number;
  groq_success_rate_pct: number | null;
  total_activity_events: number;
  persisted_investigations_count: number;
}

export type LogLevel = 'debug' | 'info' | 'warn' | 'error' | 'critical' | 'fatal';
export type AnomalyStatus = 'active' | 'acknowledged' | 'resolved';

export interface MonitoringConfig {
  id: number;
  monitored_services: string[];
  monitored_environments: Environment[];
  error_spike_threshold: number;
  critical_repeat_threshold: number;
  frequency_threshold: number;
  detection_window_minutes: number;
  auto_create_incident: boolean;
  auto_investigate: boolean;
  updated_by: string | null;
  updated_at: string | null;
}

export interface MonitoringConfigPayload {
  monitored_services?: string[];
  monitored_environments?: Environment[];
  error_spike_threshold?: number;
  critical_repeat_threshold?: number;
  frequency_threshold?: number;
  detection_window_minutes?: number;
  auto_create_incident?: boolean;
  auto_investigate?: boolean;
}

export interface TelemetryEvent {
  id: number;
  service_name: string;
  environment: Environment;
  timestamp: string;
  log_level: LogLevel;
  error_message: string;
  source: string;
  metadata: Record<string, unknown>;
  is_availability_failure: boolean;
  fingerprint: string;
  incident_id: number | null;
  created_at: string;
}

export interface IngestTelemetryPayload {
  service_name: string;
  environment: Environment;
  timestamp?: string;
  log_level: LogLevel;
  error_message: string;
  source: string;
  metadata?: Record<string, unknown>;
}

export interface DetectedAnomaly {
  id: number;
  rule_name: string;
  severity: Severity;
  service_name: string;
  environment: Environment;
  summary: string;
  fingerprint: string;
  status: AnomalyStatus;
  event_count: number;
  window_minutes: number;
  incident_id: number | null;
  incident: {
    id: number;
    incident_key: string;
    title: string;
    status: IncidentStatus;
    severity: Severity;
    latest_investigation_id: number | null;
    investigations_count: number;
    hindsight_status: string | null;
  } | null;
  auto_created_incident: boolean;
  auto_investigation_status: string;
  auto_investigation_detail: string | null;
  telemetry_refs: number[];
  detected_at: string;
  updated_at: string;
}

export interface ServiceHealthItem {
  service_name: string;
  status: 'healthy' | 'degraded' | 'critical' | 'awaiting_telemetry';
  recent_events_in_window: number;
  errors_in_window: number;
  active_alerts: number;
  open_incidents: number;
  last_telemetry_at: string | null;
}

export interface AutoCreatedIncidentItem extends Incident {
  latest_investigation: {
    id: number;
    model_used: string;
    hindsight_status: string;
    created_at: string;
  } | null;
  triggered_rules: string[];
}

export interface MonitoringOverviewResponse {
  config: MonitoringConfig;
  summary: {
    monitored_services_count: number;
    total_telemetry_events: number;
    active_alerts_count: number;
    total_detected_anomalies: number;
    auto_created_incidents_count: number;
  };
  service_health: ServiceHealthItem[];
  recent_telemetry: TelemetryEvent[];
  active_alerts: DetectedAnomaly[];
  detected_anomalies: DetectedAnomaly[];
  auto_created_incidents: AutoCreatedIncidentItem[];
}

export interface IngestTelemetryResponse {
  telemetry: TelemetryEvent;
  monitoring_scope: 'monitored' | 'out_of_scope';
  anomalies_detected: DetectedAnomaly[];
  incident: Incident | null;
  incident_created: boolean;
  incident_deduplicated: boolean;
  auto_investigation: {
    status: string;
    detail: string | null;
    investigation: Investigation | null;
  };
}

export type OrchestrationAgentKey =
  | 'triage'
  | 'memory'
  | 'investigation'
  | 'remediation'
  | 'verification';

export type OrchestrationAgentStatus = 'completed' | 'skipped' | 'failed' | 'running';
export type OrchestrationRunStatus =
  | 'queued'
  | 'running'
  | 'completed'
  | 'partially_completed'
  | 'degraded'
  | 'failed'
  | 'cancelled';

export interface AgentCatalogItem {
  agent_key: string;
  agent_name: string;
  role: string;
  stage_order: number;
  description: string;
  responsibilities: string[];
}

export interface AgentStageExecution {
  agent_key: OrchestrationAgentKey;
  agent_name: string;
  role: string;
  status: OrchestrationAgentStatus;
  duration_ms: number;
  summary: string;
  output: Record<string, unknown>;
  error: string | null;
  retryable: boolean;
}

export interface AgentHandoffItem {
  from_agent: string;
  to_agent: string;
  reason: string;
  payload_keys: string[];
  timestamp: string;
}

export interface AgentOrchestrationRun {
  id: number;
  orchestration_run_id?: number;
  incident_id: number;
  investigation_id: number | null;
  task_id?: string | null;
  status: OrchestrationRunStatus;
  current_stage: string;
  use_memory: boolean;
  triggered_by: string | null;
  error_summary?: string | null;
  total_duration_ms: number | null;
  context_snapshot: Record<string, unknown>;
  agents: AgentStageExecution[];
  handoffs: AgentHandoffItem[];
  queued_at?: string | null;
  started_at?: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface StartOrchestrationResponse {
  orchestration_run_id?: number;
  task_id?: string | null;
  status?: OrchestrationRunStatus;
  queued_at?: string | null;
  orchestration: AgentOrchestrationRun;
  incident: Incident;
  investigation: Investigation | null;
}

export interface RetryOrchestrationAgentResponse {
  orchestration_run_id?: number;
  task_id?: string | null;
  status?: OrchestrationRunStatus;
  queued_at?: string | null;
  orchestration: AgentOrchestrationRun;
  retried_agent: string;
  investigation: Investigation | null;
}

export interface CancelOrchestrationResponse {
  orchestration_run_id: number;
  status: OrchestrationRunStatus;
  orchestration: AgentOrchestrationRun;
}

export type OrgRole = 'admin' | 'engineer' | 'viewer';
export type MembershipStatus = 'active' | 'suspended';

export interface Organization {
  id: number;
  name: string;
  slug: string;
  hindsight_bank_id: string;
  prevent_self_approval?: boolean;
  created_by: string;
  created_at: string;
  role?: OrgRole;
}

export interface OrganizationMembership {
  id: number;
  user_id: string;
  user_email: string | null;
  organization_id: number;
  role: OrgRole;
  status: MembershipStatus;
  created_at: string;
}

export interface LegacyUnassignedResponse {
  organization_id: number;
  unassigned_counts: Record<string, number>;
  total_unassigned: number;
}

export interface MigrateUnassignedResponse {
  organization_id: number;
  migrated_counts: Record<string, number>;
  total_migrated: number;
}

export type ApprovalStatus =
  | 'pending'
  | 'approved'
  | 'rejected'
  | 'changes_requested'
  | 'cancelled';

export interface RemediationApproval {
  id: number;
  organization_id: number;
  incident_id: number;
  incident_key?: string | null;
  incident_title?: string | null;
  incident_service?: string | null;
  incident_severity?: Severity | null;
  incident_environment?: Environment | null;
  orchestration_run_id: number | null;
  recommendation_ref: string;
  recommendation_text: string;
  priority: string;
  expected_impact: string | null;
  potential_risks: string | null;
  requested_by_user_id: string;
  requested_by_email: string | null;
  reviewed_by_user_id: string | null;
  reviewed_by_email: string | null;
  status: ApprovalStatus;
  approval_comments: string | null;
  created_at: string;
  reviewed_at: string | null;
  auto_executable: false;
}

export interface ApprovalsListResponse {
  organization_id: number;
  pending_count: number;
  items: RemediationApproval[];
  pagination: {
    page: number;
    per_page: number;
    total: number;
    pages: number;
    has_next: boolean;
    has_prev: boolean;
  };
}

export interface RequestApprovalPayload {
  recommendation_text: string;
  recommendation_ref?: string;
  priority?: string;
  expected_impact?: string;
  potential_risks?: string;
  orchestration_run_id?: number;
}

export interface ReviewApprovalPayload {
  decision: 'approved' | 'rejected' | 'changes_requested' | 'cancelled';
  approval_comments?: string;
}

export interface IncidentComment {
  id: number;
  organization_id: number;
  incident_id: number;
  user_id: string;
  user_email: string | null;
  message: string;
  created_at: string;
  updated_at: string;
}

export interface IncidentAssignmentHistoryEntry {
  id: number;
  organization_id: number;
  incident_id: number;
  previous_assignee_user_id: string | null;
  previous_assignee_email: string | null;
  new_assignee_user_id: string | null;
  new_assignee_email: string | null;
  assigned_by_user_id: string;
  assigned_by_email: string | null;
  reason: string | null;
  created_at: string;
}

export interface IncidentAssigneeResponse {
  incident_id: number;
  incident_key: string;
  assigned_to_user_id: string | null;
  assigned_to_email: string | null;
  history: IncidentAssignmentHistoryEntry[];
}

export type NotificationType =
  | 'incident_assigned'
  | 'approval_requested'
  | 'approval_accepted'
  | 'approval_rejected'
  | 'approval_changes_requested'
  | 'incident_comment'
  | 'resolution_submitted';

export interface InAppNotification {
  id: number;
  organization_id: number;
  recipient_user_id: string;
  incident_id: number | null;
  approval_id: number | null;
  notification_type: NotificationType;
  title: string;
  message: string;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface NotificationsListResponse {
  organization_id: number;
  unread_count: number;
  items: InAppNotification[];
  pagination: {
    page: number;
    per_page: number;
    total: number;
    pages: number;
    has_next: boolean;
    has_prev: boolean;
  };
}

export interface AuditLogEntry {
  id: number;
  organization_id: number;
  incident_id: number | null;
  actor_user_id: string;
  actor_email: string | null;
  action_type: string;
  resource_type: string;
  resource_id: string | null;
  summary: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface AuditLogsListResponse {
  organization_id: number;
  items: AuditLogEntry[];
  pagination: {
    page: number;
    per_page: number;
    total: number;
    pages: number;
    has_next: boolean;
    has_prev: boolean;
  };
}
