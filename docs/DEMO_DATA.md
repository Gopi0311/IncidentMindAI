# IncidentMind AI — Synthetic Demo Dataset (`seed_demo.py`)

Location: [backend/scripts/seed_demo.py](file:///c:/Users/gopiu/OneDrive/Desktop/IncidentMindAi/backend/scripts/seed_demo.py)

All 25 records in this dataset are clearly tagged `[DEMO-SEED]`, cover realistic outage scenarios spread across the past 14 days, and contain zero real customer data or live credentials.

---

## Coverage Summary

- **Total Seeded Incidents:** `25` (all `status="resolved"` with verified `Resolution` records and retained into Hindsight Cloud)
- **Services Covered (4):**
  1. `checkout-api` (7 incidents)
  2. `auth-service` (6 incidents)
  3. `payments-worker` (6 incidents)
  4. `search-indexer` (6 incidents)

---

## Recurring Root-Cause Clusters

| Root-Cause Pattern | Recurrence Count | Services Affected | Summary of Verified Fixes Retained |
| :--- | :---: | :--- | :--- |
| **Database connection-pool exhaustion** | 4 | `checkout-api`, `payments-worker`, `auth-service` | Context-managed SQLAlchemy sessions, `pool_pre_ping=True`, PgBouncer pooling, removing external HTTP calls from SQL transactions |
| **Bad deploy / config change** | 4 | `checkout-api`, `auth-service`, `search-indexer`, `payments-worker` | Canary rollback, Vault/Secret key provisioning, trimming whitespace in config loaders, dynamic flag rollback |
| **Redis eviction storm** | 3 | `auth-service`, `checkout-api`, `search-indexer` | Enforcing key TTLs, shard isolation for auth sessions, zstd cart compression, facet allowlist & singleflight locks |
| **Third-party API timeout** | 3 | `checkout-api`, `payments-worker`, `auth-service` | Lowered upstream HTTP timeouts (`<=4s`), circuit breakers with cached fallbacks, persistent keep-alive pooling |
| **Expired TLS certificate** | 2 | `auth-service`, `payments-worker` | Fixed cert-manager NetworkPolicy egress, removed manual cert pin & re-enabled ACME auto-rotation |
| **Disk full on log volume (`/var/log`)** | 2 | `search-indexer`, `checkout-api` | Truncated verbose logs, disabled debug query logging, enforced `logrotate` / `containerd` `maxsize` limits |
| **Other realistic SRE incidents** | 7 | All 4 services | Kafka poison-pill DLQ routing (`×2`), PostgreSQL row-lock deadlocks, CoreDNS `ndots` conntrack saturation, streaming batch OOMKilled fix, RSA JWKS cache jitter, atomic Redis Lua stock check |

---

## Idempotency & Memory Safety

- **Duplicate Guard:** `seed_realistic_demo()` looks up each incident by exact `title`. Re-running skips existing SQL rows (`inserted=0, skipped=25`).
- **Retryable Sync:** If an earlier run failed Hindsight retention (`stored_in_hindsight=False`), re-running retries Hindsight retention only for unsynced records.
- **Verified-Only Policy:** Only structured `[ENGINEER-VERIFIED INCIDENT RESOLUTION]` records (`confirmed_root_cause`, `fix_applied`, `prevention_notes`, `verified_by`, metadata) are sent to Hindsight Cloud—never raw `error_logs` or secrets.
- **Offline / Dry-Run Mode:** Pass `--skip-hindsight` to load the 25 SQL records without calling external Hindsight APIs:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts\seed_demo.py --skip-hindsight
```
