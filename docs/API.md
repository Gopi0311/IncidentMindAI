# IncidentMind AI — REST API Documentation (Milestone 3)

Base URL (local development): `http://127.0.0.1:5000/api`  
Frontend Vite Proxy: `/api/*` -> `http://127.0.0.1:5000/api/*`

---

## Environment Setup

Copy `backend/.env.example` to `backend/.env` and configure your credentials locally (never commit `.env`):

```dotenv
GROQ_API_KEY=your-groq-key
GROQ_MODEL=llama-3.3-70b-versatile
GROQ_TIMEOUT_SECONDS=30

HINDSIGHT_API_KEY=your-hindsight-cloud-key
HINDSIGHT_BASE_URL=https://api.hindsight.ai
HINDSIGHT_BANK_ID=incidentmind-incidents
HINDSIGHT_TIMEOUT_SECONDS=15
```

---

## 1. Health Check

### `GET /api/health`

Returns live service readiness, SQLite connection health, and Groq/Hindsight Cloud status (`sdk_installed`, `configured`, `reachable`).

* By default, `reachable` is `"unknown"` (when configured) or `"not_configured"` (when credentials are missing) so health checks never block on external network calls.
* Pass `?probe=true` to execute a lightweight live check (`reachable` | `unreachable`).

**Response (`200 OK`):**
```json
{
  "status": "ok",
  "service": "incidentmind-backend",
  "timestamp": "2026-12-16T03:00:00+00:00",
  "database": {
    "engine": "sqlite",
    "status": "ok"
  },
  "integrations": {
    "groq": {
      "sdk_installed": true,
      "configured": true,
      "reachable": "unknown",
      "model": "llama-3.3-70b-versatile"
    },
    "hindsight": {
      "sdk_installed": true,
      "configured": true,
      "reachable": "unknown",
      "base_url": "https://api.hindsight.ai",
      "bank_id": "incidentmind-incidents"
    }
  }
}
```

**Error Response (`503 Service Unavailable`):** returned when the SQLite `SELECT 1` probe fails (`"status": "degraded"`).

---

## 2. Incidents CRUD API

### `GET /api/incidents`

Lists incidents ordered newest-first (`created_at DESC, id DESC`) with optional filtering and pagination.

**Query Parameters:**
* `status` *(optional)*: `open` | `investigating` | `resolved`
* `severity` *(optional)*: `critical` | `high` | `medium` | `low`
* `service` *(optional, alias `service_name`)*: case-insensitive partial match on `service_name`
* `q` *(optional, alias `search`)*: case-insensitive search across `incident_key`, `title`, `service_name`, `category`, `symptoms`, and `error_logs`
* `page` *(optional, default `1`)*: page number (`>= 1`)
* `per_page` *(optional, default `10`, max `100`)*: items per page

**Response (`200 OK`):**
```json
{
  "items": [
    {
      "id": 1,
      "incident_key": "INC-0001",
      "title": "[SYNTHETIC SAMPLE] Database connection pool exhaustion on checkout",
      "service_name": "payments-api",
      "environment": "production",
      "severity": "critical",
      "category": "database",
      "symptoms": "Checkout requests fail with 500 Internal Server Error after 30s timeout.",
      "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached",
      "status": "open",
      "created_at": "2026-12-16T02:10:00+00:00",
      "resolved_at": null,
      "resolution_time_minutes": null
    }
  ],
  "pagination": {
    "page": 1,
    "per_page": 10,
    "total": 1,
    "pages": 1,
    "has_next": false,
    "has_prev": false
  }
}
```

---

### `POST /api/incidents`

Creates a new incident and automatically assigns a sequential `incident_key` (`INC-0001`, `INC-0002`, ...).

**Request JSON:**
```json
{
  "title": "Database connection pool exhaustion on checkout",
  "service_name": "payments-api",
  "environment": "production",
  "severity": "critical",
  "category": "database",
  "symptoms": "Checkout API returns 500 errors and DB connections stay pinned at 100%.",
  "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit reached"
}
```

* Required fields: `title` (min 3 chars), `service_name` (min 2 chars), `severity` (`critical|high|medium|low`), `symptoms` (min 5 chars).
* Optional fields: `environment` (`production|staging|development|qa`, default `production`), `category` (default `application`), `error_logs`, `status` (`open|investigating|resolved`, default `open`).

**Response (`201 Created`):**
```json
{
  "id": 1,
  "incident_key": "INC-0001",
  "title": "Database connection pool exhaustion on checkout",
  "service_name": "payments-api",
  "environment": "production",
  "severity": "critical",
  "category": "database",
  "symptoms": "Checkout API returns 500 errors and DB connections stay pinned at 100%.",
  "error_logs": "sqlalchemy.exc.TimeoutError: QueuePool limit reached",
  "status": "open",
  "created_at": "2026-12-16T02:12:00+00:00",
  "resolved_at": null,
  "resolution_time_minutes": null
}
```

---

### `GET /api/incidents/<id>`

Retrieves a single incident by numeric `id`, including its linked `investigations` and `resolutions` arrays.

---

### `PATCH /api/incidents/<id>`

Partially updates an incident. Transitioning `status` to `resolved` automatically populates `resolved_at`; reopening to `open` or `investigating` clears `resolved_at`.

---

### `DELETE /api/incidents/<id>`

Deletes an open or investigating incident. Resolved incidents are protected from accidental deletion and return `409 Conflict` unless `?force=true` is explicitly passed.

---

## 3. AI Investigation & Memory Resolution API

### `POST /api/incidents/<id>/investigate`

Runs the real AI incident investigation workflow:
1. Loads and validates the incident from SQLite.
2. Redacts obvious secrets (API keys, bearer tokens, passwords, private keys) from symptoms and logs.
3. Queries Hindsight Cloud (`recall`) for similar historical incidents and verified resolutions.
4. Sends the sanitized incident and recalled memories to Groq (`chat.completions.create`) for structured JSON root-cause analysis.
5. Validates the JSON schema (`confidence` in `[0.0, 1.0]`, `requires_approval: true`) and persists a new `Investigation` row.

*No request body is required.*

**Response (`200 OK`):**
```json
{
  "investigation": {
    "id": 1,
    "incident_id": 1,
    "model_used": "llama-3.3-70b-versatile",
    "summary": "Checkout requests are failing due to exhausted PostgreSQL pool connections.",
    "root_causes": [
      {
        "cause": "Long-running or leaked database sessions exhausting QueuePool capacity",
        "confidence": 0.78,
        "evidence": [
          "Supplied error log: QueuePool limit of size 20 overflow 10 reached",
          "Recalled memory: INC-0001 resolved by closing idle transactions"
        ]
      }
    ],
    "recommended_actions": [
      {
        "action": "Inspect pg_stat_activity for idle-in-transaction connections",
        "reason": "Confirms whether sessions are leaking or blocked on locks",
        "risk": "low",
        "requires_approval": true
      }
    ],
    "recalled_memories": [
      {
        "id": "mem-123",
        "text": "[ENGINEER-VERIFIED INCIDENT RESOLUTION]...",
        "type": "experience"
      }
    ],
    "hindsight_status": "used",
    "created_at": "2026-12-16T03:05:00+00:00"
  },
  "incident": {
    "id": 1,
    "incident_key": "INC-0001",
    "status": "investigating"
  },
  "recalled_memories": [],
  "warnings": [
    "Hypotheses require verification against live database metrics."
  ],
  "providers": {
    "groq": {
      "status": "ok",
      "model": "llama-3.3-70b-versatile"
    },
    "hindsight": {
      "status": "used",
      "bank_id": "incidentmind-incidents",
      "recalled_count": 1,
      "error": null
    }
  },
  "latency_ms": {
    "hindsight": 140,
    "groq": 620,
    "total": 775
  },
  "limitations": []
}
```

**Provider Failure Behavior:**
* **If Hindsight Cloud is unconfigured or unreachable:** Investigation **continues** using Groq without historical memories. `providers.hindsight.status` is `"unavailable"`, `investigation.hindsight_status` is `"unavailable"`, and `limitations` explains the missing historical context.
* **If Groq is unconfigured, rate-limited, or unreachable (`503 Service Unavailable`):** Returns `provider_unavailable` and **does not save** any fake `Investigation` record.
* **If Groq returns malformed or invalid JSON (`502 Bad Gateway`):** Returns `upstream_provider_error` and **does not save** any invalid `Investigation` record.

---

### `POST /api/incidents/<id>/investigations/<investigation_id>/feedback`

Protected (`@require_auth`, rate-limited via `RATELIMIT_RESOLVE`). Persists engineer feedback (`hypothesis_feedback`, `recommendation_feedback`, and optional `actual_root_cause`) in SQL only (`retained_in_hindsight: false`)—unverified AI hypotheses are never retained in Hindsight Cloud.

### `POST /api/incidents/<id>/resolve`

Records an engineer-verified resolution, marks the incident `resolved` (`resolved_at` populated), and retains the sanitized verified resolution in Hindsight Cloud. Unverified AI guesses and raw error logs are never retained.

**Request JSON:**
```json
{
  "confirmed_root_cause": "Unclosed SQLAlchemy sessions inside retry loop exhausted QueuePool.",
  "fix_applied": "Wrapped session scope in context manager and set pool_pre_ping=True.",
  "prevention_notes": "Add connection pool saturation alert at 80% utilization.",
  "verified_by": "gopi.sre"
}
```

* Required fields: `confirmed_root_cause` (min 5 chars), `fix_applied` (min 5 chars), `verified_by` (min 2 chars).
* Optional fields: `prevention_notes`.

**Response (`200 OK` — Hindsight sync succeeded):**
```json
{
  "incident": {
    "id": 1,
    "incident_key": "INC-0001",
    "status": "resolved",
    "resolved_at": "2026-12-16T03:15:00+00:00"
  },
  "resolution": {
    "id": 1,
    "incident_id": 1,
    "confirmed_root_cause": "Unclosed SQLAlchemy sessions inside retry loop exhausted QueuePool.",
    "fix_applied": "Wrapped session scope in context manager and set pool_pre_ping=True.",
    "prevention_notes": "Add connection pool saturation alert at 80% utilization.",
    "verified_by": "gopi.sre",
    "stored_in_hindsight": true,
    "created_at": "2026-12-16T03:15:00+00:00"
  },
  "memory_sync": {
    "status": "synced",
    "stored_in_hindsight": true,
    "duplicate_prevented": false,
    "bank_id": "incidentmind-incidents",
    "document_id": "incidentmind-inc-0001-resolution-1",
    "operation_id": "op-123",
    "error": null
  }
}
```

**Hindsight Failure & Idempotency Behavior:**
* **If Hindsight retention fails:** The `Resolution` and `resolved` incident status remain safely committed in SQLite (`stored_in_hindsight: false`), and `memory_sync` reports `"status": "failed"` with the reason.
* **If an identical resolution is submitted again:** If `stored_in_hindsight` is already `true`, duplicate retention is prevented (`"status": "already_synced"`, `"duplicate_prevented": true`). If a prior attempt had `stored_in_hindsight: false`, the existing `Resolution` row is reused and retention is retried.

---

## 4. Dashboard Statistics API

### `GET /api/dashboard/stats`

Dynamically aggregates real SQLite values—no hardcoded metrics (`total_incidents`, `open_incidents`, `investigating_incidents`, `resolved_incidents`, `critical_incidents`, `high_severity_incidents`, `severity_distribution`, `incidents_by_service`, `average_resolution_time_minutes`, `recent_incidents`).

---

## 5. Memory Intelligence API (Protected)

All endpoints below require a valid Supabase Bearer JWT (`401 Unauthorized` if missing/invalid).

### `POST /api/memory/recall`

Rate-limited (`RATELIMIT_MEMORY_RECALL`, default `20 per minute`). Searches Hindsight Cloud using natural language and attaches factual explainability metadata (`match_reasons`, `source_incident_key`, `source_incident_id`, `historical_root_cause`, `verified_resolution`, and Hindsight `relevance_score`). Never fabricates memories if Hindsight Cloud is unavailable.

**Request JSON:**
```json
{
  "query": "PostgreSQL connection pool exhausted in payment-service",
  "service_name": "payment-service",
  "environment": "staging"
}
```

* `query` (required, string, 3–500 chars; secrets redacted before sending to Hindsight)
* `service_name` (optional, string)
* `environment` (optional, string)

### `GET / POST /api/memory/search`

Protected alias (`@require_auth`, rate-limited via `RATELIMIT_MEMORY_RECALL`) supporting both query parameters (`?q=...&service=...&environment=...`) and POST JSON (`{ query, service_name?, environment? }`) over the configured Hindsight memory bank.

### `GET /api/memory/intelligence`

Returns real SQL + Hindsight intelligence strictly separating engineer-verified facts from unverified AI hypotheses:
* `metrics`: Total verified resolutions, Hindsight sync counts, memory-assisted investigations count, unverified AI hypotheses count.
* `root_cause_groups`: Recurring confirmed root causes clustered strictly from `Resolution` records with `recurrence_count` and linked `source_incidents`.
* `verified_resolutions`: Comparable list of engineer-confirmed fixes and `stored_in_hindsight` sync statuses.
* `runbook_intelligence`: Advisory remediation procedures derived strictly from verified resolutions (`advisory_only: true`, `guaranteed: false`, `requires_human_approval: true`).

---

## 5A. Agent Activity & Execution Observability (Phase 6.4)

### `GET /api/incidents/<id>/activity`

Protected (`@require_auth`, rate-limited via `RATELIMIT_DEFAULT`). Returns paginated chronological execution events (`AgentActivityEvent`) persisted for the given incident. Supports `?page=1&per_page=50`. All metadata keys matching credentials/tokens/passwords and secret patterns are sanitized before storage.

**Supported `event_type` values:**
`incident_received`, `input_sanitized`, `memory_recall_started`, `memory_recall_completed`, `memory_ranking_completed`, `evidence_correlation_completed`, `groq_analysis_started`, `groq_analysis_completed`, `recommendation_generated`, `engineer_feedback_received`, `resolution_verified`, `memory_retained`, `investigation_failed`.

### `GET /api/incidents/<id>/investigations/<investigation_id>/activity`

Protected (`@require_auth`, rate-limited via `RATELIMIT_DEFAULT`). Verifies that `investigation_id` belongs to `incident_id` (`404 Not Found` otherwise) and returns chronological events scoped strictly to that investigation run (`?page=1&per_page=50`). Designed for lightweight interval polling while an active investigation is in progress.

### `GET /api/dashboard/observability`

Protected (`@require_auth`). Returns real execution observability metrics computed directly from persisted `AgentActivityEvent` rows (never fabricated):
* `total_investigations`, `successful_investigations`, `failed_investigations`
* `average_investigation_duration_ms` (`null` when no runs exist)
* `memory_recall_attempts`, `memory_recall_success_count`, `memory_recall_skipped_count`, `memory_recall_success_rate_pct`
* `groq_analysis_attempts`, `groq_analysis_success_count`, `groq_success_rate_pct`
* `total_activity_events`, `persisted_investigations_count`

---

## 5B. Live Monitoring & Automated Detection (Phase 6.5)

All monitoring routes require `@require_auth` and enforce configurable rate limits.

### `POST /api/monitoring/telemetry`

Rate-limited via `RATELIMIT_TELEMETRY` (default `60 per minute`). Validates and sanitizes incoming telemetry (`service_name`, `environment`, `timestamp`, `log_level`, `error_message`, `source`, optional `metadata`), evaluates deterministic threshold and availability rules within `detection_window_minutes`, deduplicates active incidents for the same problem, records `AgentActivityEvent` entries, and optionally triggers Groq investigation for eligible uninvestigated critical/high incidents (never verifying resolutions automatically).

### `GET /api/monitoring/overview`

Returns persisted service health, recent sanitized telemetry events, active alerts (`DetectedAnomaly`), all detected anomalies, and automatically created incidents alongside latest investigation status. Supports optional `?service=...&environment=...&limit=30`.

### `GET / PATCH /api/monitoring/config`

Reads or updates persisted monitoring thresholds and scope (`monitored_services`, `monitored_environments`, `error_spike_threshold`, `critical_repeat_threshold`, `frequency_threshold`, `detection_window_minutes`, `auto_create_incident`, `auto_investigate`).

### `PATCH /api/monitoring/alerts/<id>`

Allows authorized engineers to update a detected anomaly alert status (`active`, `acknowledged`, `resolved`) without bypassing engineer verification on linked incidents.

---

## 5C. Multi-Agent Orchestration (Phase 6.6 + Phase 6.8 Async Workers)

All multi-agent routes require `@require_auth`, `@require_organization`, and verify incident-orchestration ownership. See [ASYNC_ARCHITECTURE.md](ASYNC_ARCHITECTURE.md) for Celery/Redis worker architecture, execution states, and separate local startup commands.

### `GET /api/agents/catalog`

Returns metadata and responsibilities for `orchestrator`, `triage`, `memory`, `investigation`, `remediation`, and `verification` agents.

### `POST /api/incidents/<id>/orchestrate`

Requires `admin` or `engineer` role. Rate-limited via `RATELIMIT_INVESTIGATE`. Prevents duplicate active (`queued`/`running`) or recent identical runs (`409 Conflict` unless `"force": true`), validates Redis broker reachability (`503` if Redis is unavailable), creates a `queued` `AgentOrchestrationRun`, and dispatches execution to the background Celery worker.

Returns **`202 Accepted`** immediately:

```json
{
  "orchestration_run_id": 14,
  "status": "queued",
  "queued_at": "2026-12-16T10:15:00Z",
  "task_id": "2c8d3f2a-...",
  "orchestration": { "...": "..." },
  "incident": { "...": "..." },
  "investigation": null
}
```

### `GET /api/incidents/<id>/orchestrations` and `GET /api/incidents/<id>/orchestrations/<run_id>`

Returns orchestration history, current stage/execution status (`queued`, `running`, `completed`, `partially_completed`, `failed`, `cancelled`), timestamps (`queued_at`, `started_at`, `completed_at`), `error_summary`, durations, sanitized context snapshot, and scoped handoffs (`404` on ownership mismatch).

### `POST /api/incidents/<id>/orchestrations/<run_id>/cancel`

Requires `admin` or `engineer` role. Safely cancels an active `queued` or `running` orchestration run (`200 OK`, `status: "cancelled"`), revokes pending Celery task execution, and records an audit activity event. Rejects terminal runs (`409 Conflict`).

### `GET /api/incidents/<id>/orchestrations/<run_id>/agents/<agent_key>`

Retrieves an individual specialized agent's sanitized output, status, and duration.

### `POST /api/incidents/<id>/orchestrations/<run_id>/agents/<agent_key>/retry`

Requires `admin` or `engineer` role. Rate-limited via `RATELIMIT_INVESTIGATE`. Queues an asynchronous retry (`202 Accepted`) for an eligible `failed` agent stage (plus downstream skipped stages if an upstream failure blocked them) and rejects non-failed agents (`409 Conflict`).

---

## 5D. Multi-Tenant Organizations & RBAC (Phase 6.7)

All tenant-scoped endpoints require `@require_auth` and `@require_organization` (`X-Organization-Id` header or sole active membership). Roles enforced by `@require_role`: `admin`, `engineer`, `viewer`. See [SECURITY_ARCHITECTURE.md](SECURITY_ARCHITECTURE.md).

* `GET /api/organizations` (`@require_auth`) — List organizations where the signed-in user has an active membership.
* `POST /api/organizations` (`@require_auth`) — Create a new organization with an isolated `hindsight_bank_id` and `admin` membership.
* `GET / PATCH /api/organizations/<org_id>` (`@require_organization`; `PATCH` requires `admin`) — Updates `name` and/or `prevent_self_approval` policy.
* `GET / POST /api/organizations/<org_id>/members` (`@require_organization`; `POST` requires `admin`).
* `PATCH / DELETE /api/organizations/<org_id>/members/<membership_id>` (`@require_organization`, `@require_role("admin")`).
* `GET /api/organizations/<org_id>/legacy-unassigned` & `POST /api/organizations/<org_id>/migrate-unassigned` (`@require_organization`, `@require_role("admin")`) — Explicitly inspect and assign unassigned legacy (`organization_id IS NULL`) rows.

---

## 5E. Human Approvals, Collaboration, Notifications & Audit History (Phase 6.9)

All routes enforce `@require_auth`, `@require_organization`, and RBAC role boundaries. See [COLLABORATION_ARCHITECTURE.md](COLLABORATION_ARCHITECTURE.md).

### Remediation Approvals
* `GET /api/approvals` — List organization approvals (`?status=pending|approved|rejected|changes_requested|cancelled|all`, `?incident_id=<id>`).
* `GET /api/incidents/<id>/approvals` — List remediation approvals scoped to an incident.
* `POST /api/incidents/<id>/approvals` (`admin`, `engineer`) — Create a `pending` human approval request (`201 Created`). AI recommendations are never auto-approved or auto-executed (`auto_executable: false`).
* `POST /api/approvals/<approval_id>/decision` (`admin`, `engineer`) — Submit `"decision": "approved" | "rejected" | "changes_requested" | "cancelled"` with optional/required `approval_comments`. Enforces organization `prevent_self_approval` policy (`403` on self-review).

### Incident Discussion & Ownership
* `GET /api/incidents/<id>/comments` — Chronological organization-scoped comments.
* `POST /api/incidents/<id>/comments` (`admin`, `engineer`) — Add sanitized discussion comment (`201 Created`; strips HTML/scripts and redacts secrets).
* `PATCH /api/incidents/<id>/comments/<comment_id>` (`admin`, `engineer`, author only) — Edit own comment (`403` otherwise).
* `DELETE /api/incidents/<id>/comments/<comment_id>` (`admin`, `engineer`) — Delete own comment, or Admin moderation on any org comment (`403` otherwise).
* `GET /api/incidents/<id>/assignee` — Current assignee and assignment history.
* `PATCH /api/incidents/<id>/assignee` (`admin`, `engineer`) — Assign/reassign to an active organization member (`assignee_user_id`), or clear with `null` (`400` if user is not an active org member).

### Notifications & Immutable Audit Logs
* `GET /api/notifications` — List notifications scoped to caller + active organization (`unread_count`, `?unread_only=true`).
* `POST /api/notifications/<notification_id>/read` & `POST /api/notifications/read-all` — Mark notification(s) belonging to caller in active org as read.
* `GET /api/audit-logs` — Read-only paginated append-only audit trail (`?incident_id=<id>`, `?action_type=<type>`).

---

## 6. Standard Error Responses

* `400 Bad Request` (`validation_error`)
* `401 Unauthorized` (`unauthorized`)
* `403 Forbidden` (`forbidden`)
* `404 Not Found` (`not_found`)
* `409 Conflict` (`conflict`)
* `429 Too Many Requests` (`rate_limit_exceeded`)
* `502 Bad Gateway` (`upstream_provider_error`)
* `503 Service Unavailable` (`provider_unavailable`)

```json
{
  "error": {
    "code": "provider_unavailable",
    "message": "Groq API key is not configured. Set GROQ_API_KEY in backend/.env."
  }
}
```

---

## 7. Running Backend Tests

All tests use isolated temporary SQLite databases and mock external Groq/Hindsight SDK calls:

```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```
