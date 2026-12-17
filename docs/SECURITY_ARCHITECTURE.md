# IncidentMind AI — Security & Multi-Tenant RBAC Architecture

## 1. Authentication (Supabase JWT)

- All protected endpoints require a verified Supabase Bearer JWT via `@require_auth` (`backend/app/services/auth_service.py`).
- Asymmetric JWKS (`RS256`, `ES256`, `EdDSA`) and `HS256` secrets are verified strictly (`exp`, `sub`, `aud`, `iss` when `SUPABASE_URL` is configured). `alg=none` is always rejected.
- No separate password database exists; memberships bind directly to Supabase `sub` user IDs.

## 2. Multi-Tenant Organization Isolation

- **Models:** `Organization` and `OrganizationMembership` (`backend/app/models/organization.py`).
- **Tenant Header:** Requests select their workspace via `X-Organization-Id` (or auto-resolve only when the caller holds exactly one active membership). Multiple memberships require explicit `X-Organization-Id`; zero memberships or `suspended` memberships return `HTTP 403`.
- **Resource Ownership (`verify_resource_ownership`):** `Incident`, `Investigation`, `Resolution`, `AgentActivityEvent`, `AgentOrchestrationRun`, `MonitoringConfig`, `TelemetryEvent`, and `DetectedAnomaly` store `organization_id`. Cross-tenant or unassigned (`NULL`) lookups fail closed with `HTTP 404` to prevent cross-organization ID enumeration.

## 3. Role-Based Access Control (RBAC)

- **`admin`**: Full organization permissions — member add/role/suspend/remove, org rename, monitoring threshold updates (`PATCH /api/monitoring/config`), incident deletion (`DELETE /api/incidents/<id>`), legacy record assignment (`POST /api/organizations/<id>/migrate-unassigned`), plus all engineer actions. Last active admin cannot be demoted, suspended, or removed.
- **`engineer`**: Create/update incidents, run AI investigations and multi-agent orchestrations, retry failed agents, submit feedback, verify resolutions, ingest telemetry, and acknowledge/resolve monitoring alerts. Blocked (`HTTP 403`) from org/member admin routes, monitoring config writes, and incident deletion.
- **`viewer`**: Strictly read-only access across incidents, investigations, orchestrations, monitoring overviews, analytics, and memory intelligence. Blocked (`HTTP 403`) from all write/trigger endpoints.

## 4. Hindsight Memory Isolation

- Each `Organization` is assigned a unique `hindsight_bank_id` (`incidentmind-org-<slug>-<hash>`).
- `hindsight_service.resolve_isolated_bank_id()` resolves the active organization's dedicated bank ID and refuses fallback to a global bank inside request contexts. Cross-organization memory recall, search, and resolution retention are disabled if an organization-isolated bank cannot be resolved.
- SQL incident enrichment (`_lookup_incidents_by_key`) inside `hindsight_service` filters strictly by `Incident.organization_id`.

## 5. Safe Data Migration for Existing Records

Pre-Phase-6.7 rows have `organization_id = NULL`. `_ensure_schema_columns()` in `backend/app/__init__.py` adds `organization_id` columns safely without dropping tables or silently assigning records to an arbitrary tenant.

**Local / Production Assignment Procedure (Admin Only):**
1. Sign in as an authorized administrator and create or select the target organization.
2. Inspect unassigned record counts via `GET /api/organizations/<org_id>/legacy-unassigned` (or in **Settings -> Organization Tenant & RBAC Access Control**).
3. Explicitly claim unassigned records via `POST /api/organizations/<org_id>/migrate-unassigned`, or execute an audited SQL `UPDATE ... SET organization_id = <org_id> WHERE organization_id IS NULL`.

## 6. Known Security Limitations

- **Supabase JWT & CORS scope:** `X-Organization-Id` is treated as untrusted user input and verified on every request against `OrganizationMembership`, never trusted at face value.
- **No external SSO/SCIM provisioning:** Inviting an existing Supabase user requires an administrator to enter their Supabase `user_id` (`sub`) rather than auto-inviting unregistered emails via Supabase Admin Service Role keys (preserving strict non-exposure of service-role keys).
- **In-memory default rate limiter:** `RATELIMIT_STORAGE_URI` defaults to `memory://` for local development; multi-worker production deployments should point `RATELIMIT_STORAGE_URI` to Redis.
