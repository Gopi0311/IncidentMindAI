# Asynchronous Agent Execution & Worker Architecture (Phase 6.8)

IncidentMind AI uses **Celery** backed by **Redis** to decouple multi-agent AI investigations from synchronous HTTP requests while preserving tenant isolation, RBAC enforcement, Hindsight memory isolation, Groq rate limits, and manual engineer resolution sign-off.

## 1. Execution Flow

1. **Request Validation (Flask API):**
   - `POST /api/incidents/<id>/orchestrate` validates `@require_auth`, `@require_organization`, `@require_role("admin", "engineer")`, and incident ownership.
   - Prevents duplicate active runs (`queued` or `running`) or recent duplicate runs (within 5 minutes unless `force=true`) with `HTTP 409`.
   - Creates an `AgentOrchestrationRun` record in `queued` status with `queued_at` and authenticated `organization_id`.
2. **Broker Connectivity Check:**
   - Unless `CELERY_TASK_ALWAYS_EAGER=true` (used in tests), `verify_redis_broker_available()` pings `CELERY_BROKER_URL`.
   - If Redis is unreachable, the queued run is marked `failed` with a safe `error_summary`, preventing stuck `queued` locks, and the API returns `HTTP 503`.
3. **Immediate Enqueue Response:**
   - Flask enqueues `incidentmind.orchestrate_incident` (`backend/app/tasks/orchestration_tasks.py`) onto Redis and returns `HTTP 202 Accepted` immediately with:
     - `orchestration_run_id`
     - `status` (`queued`)
     - `queued_at`
     - `task_id`
4. **Background Worker Execution:**
   - Standalone worker (`backend/celery_worker.py`) executes inside `FlaskContextTask` (`backend/app/celery_app.py`).
   - Transitions run state `queued` -> `running` (`started_at`) -> `completed`, `partially_completed`, `failed`, or `cancelled`.
   - Executes `TriageAgent` -> `MemoryAgent` -> `InvestigationAgent` -> `RemediationAgent` -> `VerificationAgent` in order using `SharedAgentContext` scoped handoffs.
   - Records real execution stages in `AgentActivityEvent`.
5. **Frontend Live Polling:**
   - `AgentControlCenterPage.tsx` polls `GET /api/incidents/<id>/orchestrations/<run_id>` every `1800ms` while `status` is `queued` or `running`, stopping cleanly on terminal states or component unmount.

## 2. Execution States

- `queued`: Created and submitted to Celery/Redis; awaiting worker pickup.
- `running`: Worker actively executing stages (`current_stage` reflects active agent).
- `completed`: All executed/conditional stages completed cleanly.
- `partially_completed`: Core investigation succeeded, but a non-fatal stage (e.g., Memory Agent due to Hindsight unavailability) failed (`degraded` preserved for legacy compatibility).
- `failed`: Critical stage failed (Triage or Investigation), broker failed, or worker soft time limit (`SoftTimeLimitExceeded`) exceeded.
- `cancelled`: Safely cancelled by an authorized engineer or admin via `POST /api/incidents/<id>/orchestrations/<run_id>/cancel`.

## 3. Reliability, Idempotency & Crash Recovery

- **Late Acknowledgment (`task_acks_late=True`):** Tasks are acknowledged only after completion so worker restarts re-deliver interrupted tasks.
- **Stage Checkpoint Resumption:** Before executing each stage, the worker checks `agent_results_json` and `context_snapshot_json`. Already `completed` (or `skipped` when `use_memory=false`) stages are skipped on re-delivery instead of repeating expensive Groq/Hindsight calls.
- **Terminal & Cancel Guards:** If a run is already `completed`, `partially_completed`, or `cancelled`, re-delivered tasks exit early with `idempotent_skip=True`. Between stages, the worker checks DB state so cooperative cancellation halts upcoming stages cleanly.
- **Timeouts:** Configurable via `CELERY_TASK_SOFT_TIME_LIMIT` (default `150s`) and `CELERY_TASK_TIME_LIMIT` (default `180s`). Soft timeout triggers clean DB `failed` state + `error_summary`.
- **Safe Retries:** Failed individual agents (e.g., `investigation`, `memory`, `remediation`) can be retried asynchronously via `POST /api/incidents/<id>/orchestrations/<run_id>/agents/<agent_key>/retry` (`HTTP 202`), cascading downstream dependent stages cleanly.

## 4. Security & Safety Guarantees

- **No Worker Inside HTTP Handlers:** Workers run solely via `backend/celery_worker.py`.
- **Trusted Organization Context:** `organization_id` is resolved strictly from DB incident ownership and validated `@require_organization` membership, never trusted from client request bodies.
- **Isolated Memory:** Background `MemoryAgent` calls always use the incident organization's dedicated `hindsight_bank_id`.
- **Human-in-the-Loop Enforcement:** Remediation remains advisory (`requires_approval=True`) and Verification never auto-resolves or auto-retains unverified AI hypotheses.

## 5. Configuration Environment Variables

```env
REDIS_URL=redis://127.0.0.1:6379/0
CELERY_BROKER_URL=redis://127.0.0.1:6379/0
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/0
CELERY_TASK_ALWAYS_EAGER=0
CELERY_TASK_SOFT_TIME_LIMIT=150
CELERY_TASK_TIME_LIMIT=180
```

## 6. Local Startup Commands (Separate Processes)

Run each component in its own terminal. Redis must be running before starting orchestration requests in non-eager mode:

### Terminal 1: Redis Server
On Windows (via Docker or Memurai/WSL2 Redis):
```powershell
docker run --rm -p 6379:6379 --name incidentmind-redis redis:7-alpine
```
Or on WSL2 / Linux:
```bash
redis-server
```

### Terminal 2: Flask API Server
```powershell
cd backend
.\.venv\Scripts\python.exe run.py
```

### Terminal 3: Celery Background Worker
On Windows (`--pool=solo` is required by Celery on Windows):
```powershell
cd backend
.\.venv\Scripts\celery.exe -A celery_worker.celery_app worker --loglevel=info --pool=solo
```
On Linux / macOS:
```bash
cd backend
.venv/bin/celery -A celery_worker.celery_app worker --loglevel=info --concurrency=2
```

### Terminal 4: React Frontend (Development)
```powershell
cd frontend
npm run dev
```

## 7. Troubleshooting

- **HTTP 503 `"Background worker queue (Redis) is unavailable"`:** Redis is not reachable at `CELERY_BROKER_URL` / `REDIS_URL`. Start Redis (`docker run ... redis:7-alpine`) or verify firewall/URL settings.
- **Tasks remain `queued` indefinitely:** Ensure Terminal 3 (`celery_worker.celery_app`) is running against the same `CELERY_BROKER_URL` as the Flask API.
