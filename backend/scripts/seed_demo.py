"""Idempotent realistic hackathon seed script loading 25 resolved incidents.

Usage (from backend/):
    .venv\\Scripts\\python.exe scripts/seed_demo.py
    .venv\\Scripts\\python.exe scripts/seed_demo.py --skip-hindsight

Creates 25 resolved incidents across 4 services:
- checkout-api
- auth-service
- payments-worker
- search-indexer

Each resolution is persisted in SQL and retained in Hindsight Cloud using the
verified-only retention helper (never retaining raw logs or secrets).
Re-running skips already-seeded records while retrying Hindsight sync if any
resolution still has stored_in_hindsight=False.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Incident, Resolution  # noqa: E402
from app.services import hindsight_service  # noqa: E402
from app.services.incident_service import _generate_next_incident_key  # noqa: E402

DEMO_TITLE_TAG = "[DEMO-SEED]"


def _build_realistic_seed_records() -> list[dict]:
    """Return 25 realistic, chronologically ordered resolved SRE incidents."""
    now = datetime.now(timezone.utc)

    raw_records = [
        # --- Pattern 1: Connection-pool exhaustion (x4) ---
        {
            "days_ago": 14,
            "duration_minutes": 92,
            "title": f"{DEMO_TITLE_TAG} PostgreSQL QueuePool exhausted on checkout order submission",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "critical",
            "category": "database",
            "symptoms": (
                "POST /v2/checkout/orders returning HTTP 500 with 30s latency spikes during flash sale. "
                "Metrics: db_pool_checked_out=30/30, pending_waiters=84, p99_latency=30210ms."
            ),
            "error_logs": (
                "2026-12-02T11:14:02Z ERROR [checkout-api] app.db.session: Timeout acquiring DB session\n"
                "Traceback (most recent call last):\n"
                "  File \"/app/checkout/routes.py\", line 142, in submit_order\n"
                "    db.session.execute(stmt)\n"
                "sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached, connection timed out, timeout 30.00"
            ),
            "confirmed_root_cause": (
                "Database connection pool exhausted because checkout retry handler opened nested SQLAlchemy "
                "sessions without closing failed transactions."
            ),
            "fix_applied": (
                "Wrapped order retry DB calls in explicit context-managed sessions (`with SessionLocal() as db:`), "
                "enabled pool_pre_ping=True, and scaled pool_size to 30 with overflow 15."
            ),
            "prevention_notes": (
                "Add Prometheus alert on db_pool_checked_out / db_pool_capacity > 80% for 2m and enforce "
                "context-manager linting in CI."
            ),
            "verified_by": "arjun.sre",
        },
        {
            "days_ago": 12,
            "duration_minutes": 64,
            "title": f"{DEMO_TITLE_TAG} Payment settlement worker stalled on exhausted DB connection pool",
            "service_name": "payments-worker",
            "environment": "production",
            "severity": "high",
            "category": "database",
            "symptoms": (
                "Async Stripe reconciliation queue backing up (depth=4,120). Worker pods report stalled "
                "heartbeats and QueuePool saturation."
            ),
            "error_logs": (
                "2026-12-04T06:40:18Z ERROR [payments-worker] celery.task: reconcile_payouts failed\n"
                "sqlalchemy.exc.TimeoutError: QueuePool limit of size 15 overflow 5 reached, connection timed out\n"
                "METRICS worker_active_db_conns=20/20 queue_lag_seconds=840"
            ),
            "confirmed_root_cause": (
                "Database connection pool exhausted due to leaked SQLAlchemy connections left open across "
                "async payout retry exception paths."
            ),
            "fix_applied": (
                "Ensured scoped_session.remove() runs in Celery task_postrun signal and increased worker "
                "PgBouncer transaction pool ceiling."
            ),
            "prevention_notes": "Keep PgBouncer transaction pooling enabled for all Celery payment workers.",
            "verified_by": "priya.oncall",
        },
        {
            "days_ago": 8,
            "duration_minutes": 38,
            "title": f"{DEMO_TITLE_TAG} Auth token refresh endpoint failing with DB connection pool exhaustion",
            "service_name": "auth-service",
            "environment": "staging",
            "severity": "high",
            "category": "database",
            "symptoms": (
                "Load test triggered 18% HTTP 503 on /oauth/refresh. Active Postgres connections pinned at 100%."
            ),
            "error_logs": (
                "2026-12-08T14:22:09Z ERROR [auth-service] refresh_handler: pool checkout timed out after 30000ms\n"
                "psycopg2.OperationalError: sorry, too many clients already; QueuePool saturation=25/25"
            ),
            "confirmed_root_cause": (
                "Database connection pool exhausted when refresh-token audit inserts held connections open "
                "while waiting on external GeoIP HTTP calls."
            ),
            "fix_applied": (
                "Moved GeoIP lookup outside the SQL transaction block and added explicit 5s statement_timeout."
            ),
            "prevention_notes": "Never perform outbound network I/O while holding an open database transaction.",
            "verified_by": "arjun.sre",
        },
        {
            "days_ago": 4,
            "duration_minutes": 21,
            "title": f"{DEMO_TITLE_TAG} Checkout cart merge hitting PgBouncer connection pool exhaustion",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "critical",
            "category": "database",
            "symptoms": (
                "Guest-to-user cart merge intermittently throws 500 during evening peak. "
                "Metrics: pg_stat_activity_active=148, pgbouncer_cl_waiting=63."
            ),
            "error_logs": (
                "2026-12-12T19:03:44Z ERROR [checkout-api] cart.merge: QueuePool limit of size 30 overflow 15 reached\n"
                "METRICS error_rate_5xx=7.4% pgbouncer_maxwait_ms=14200"
            ),
            "confirmed_root_cause": (
                "Database connection pool exhausted after newly deployed cart merge batch query locked rows "
                "and held connections past the 15s pool timeout."
            ),
            "fix_applied": (
                "Batched cart merge upserts into chunks of 50 with context-managed connections and added composite "
                "index on cart_items(user_id, sku)."
            ),
            "prevention_notes": "Run EXPLAIN ANALYZE on bulk cart queries in staging before production rollout.",
            "verified_by": "meera.sre",
        },

        # --- Pattern 2: Bad deploy / config change (x4) ---
        {
            "days_ago": 13,
            "duration_minutes": 48,
            "title": f"{DEMO_TITLE_TAG} Checkout canary v2.18.0 CrashLoopBackOff on missing env variable",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "critical",
            "category": "deployment",
            "symptoms": (
                "Canary pods failed readiness probe 30 seconds after rollout of v2.18.0. "
                "Traffic shifted away after 5xx spike (4.9%)."
            ),
            "error_logs": (
                "2026-12-03T09:11:05Z FATAL [checkout-api] startup failed during config validation\n"
                "KeyError: 'TAX_CALC_SIGNING_SECRET'\n"
                "kubelet: Back-off restarting failed container checkout-api in pod checkout-api-7f8d9b"
            ),
            "confirmed_root_cause": (
                "Bad deploy configuration change in v2.18.0 referenced TAX_CALC_SIGNING_SECRET without "
                "adding the key to the production Kubernetes Secret manifest."
            ),
            "fix_applied": (
                "Rolled back deployment to v2.17.4, provisioned TAX_CALC_SIGNING_SECRET in Vault/ExternalSecrets, "
                "and re-deployed cleanly."
            ),
            "prevention_notes": "Add Helm template pre-install hook checking required env keys against Secret schema.",
            "verified_by": "priya.oncall",
        },
        {
            "days_ago": 11,
            "duration_minutes": 42,
            "title": f"{DEMO_TITLE_TAG} Auth service JWT validation failures after malformed Helm config update",
            "service_name": "auth-service",
            "environment": "production",
            "severity": "critical",
            "category": "deployment",
            "symptoms": (
                "Global 401 surge across mobile and web clients immediately after release 4.6.1."
            ),
            "error_logs": (
                "2026-12-05T16:45:12Z WARN [auth-service] jwt_verifier: Invalid audience claim\n"
                "Expected aud='api.incidentmind.io', got configuration value 'api.incidentmind.io '\n"
                "METRICS auth_401_rate=62.5%"
            ),
            "confirmed_root_cause": (
                "Bad config change introduced trailing whitespace in JWT_EXPECTED_AUDIENCE Helm values file "
                "during release 4.6.1."
            ),
            "fix_applied": (
                "Rolled back Helm release 4.6.1 to 4.6.0 and trimmed config values at startup."
            ),
            "prevention_notes": "Strip whitespace in config loaders and add canary smoke auth check before 100% traffic shift.",
            "verified_by": "arjun.sre",
        },
        {
            "days_ago": 7,
            "duration_minutes": 29,
            "title": f"{DEMO_TITLE_TAG} Search indexer mapping mismatch after index-template deploy",
            "service_name": "search-indexer",
            "environment": "staging",
            "severity": "high",
            "category": "deployment",
            "symptoms": (
                "Product catalog delta updates failing bulk index step with 400 mapper_parsing_exception."
            ),
            "error_logs": (
                "2026-12-09T10:08:30Z ERROR [search-indexer] BulkIndexError: 500 document(s) failed to index\n"
                "reason: failed to parse field [price_cents] of type [long] in document id 'sku-9821'\n"
                "METRICS failed_bulk_docs=18420"
            ),
            "confirmed_root_cause": (
                "Bad deploy/config change pushed incompatible v3 OpenSearch index template mapping price_cents "
                "as long while indexer serialized decimal strings."
            ),
            "fix_applied": (
                "Reverted index template alias to v2, normalized price_cents serializer to int, and replayed DLQ."
            ),
            "prevention_notes": "Run schema compatibility CI test against ephemeral OpenSearch container on PRs.",
            "verified_by": "devon.sre",
        },
        {
            "days_ago": 3,
            "duration_minutes": 18,
            "title": f"{DEMO_TITLE_TAG} Payments worker routing failures from erroneous feature-flag config push",
            "service_name": "payments-worker",
            "environment": "production",
            "severity": "high",
            "category": "deployment",
            "symptoms": (
                "UPI settlement jobs routed to deprecated v1 sandbox endpoint throwing HTTP 410 Gone."
            ),
            "error_logs": (
                "2026-12-13T12:19:50Z ERROR [payments-worker] gateway_client: HTTP 410 Gone from /v1/upi/settle\n"
                "config_snapshot={\"PAYMENT_GATEWAY_V2_PERCENT\": 0}"
            ),
            "confirmed_root_cause": (
                "Bad config change accidentally reset PAYMENT_GATEWAY_V2_PERCENT from 100 to 0 in dynamic config."
            ),
            "fix_applied": (
                "Restored PAYMENT_GATEWAY_V2_PERCENT=100 in dynamic config store and requeued 310 failed jobs."
            ),
            "prevention_notes": "Require two-person approval on production payment routing flags.",
            "verified_by": "meera.sre",
        },

        # --- Pattern 3: Redis eviction storm (x3) ---
        {
            "days_ago": 11,
            "duration_minutes": 75,
            "title": f"{DEMO_TITLE_TAG} Auth session cache misses surging due to Redis eviction storm",
            "service_name": "auth-service",
            "environment": "production",
            "severity": "high",
            "category": "cache",
            "symptoms": (
                "Session lookups dropping cache hit rate from 99.2% to 31%. Downstream Postgres auth reads 5x higher."
            ),
            "error_logs": (
                "2026-12-05T03:42:11Z WARN [auth-service] session_cache: cache miss burst detected\n"
                "REDIS INFO memory: used_memory_pct=100.0 evicted_keys_per_sec=14200 maxmemory_policy=allkeys-lru"
            ),
            "confirmed_root_cause": (
                "Redis eviction storm triggered when search autocomplete jobs wrote un-expiring 2MB blobs into the "
                "shared auth Redis cluster without TTL."
            ),
            "fix_applied": (
                "Flushed non-TTL autocomplete keys, enforced mandatory 900s TTL, and isolated auth sessions onto "
                "dedicated Redis shard."
            ),
            "prevention_notes": "Enforce tenant Redis keyspace isolation and alert when evicted_keys_per_sec > 100.",
            "verified_by": "arjun.sre",
        },
        {
            "days_ago": 6,
            "duration_minutes": 44,
            "title": f"{DEMO_TITLE_TAG} Checkout promo-code cache thrashing during Redis eviction storm",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "high",
            "category": "cache",
            "symptoms": (
                "Checkout apply-coupon latency jumped from 18ms to 1.9s; Redis latency spike > 400ms."
            ),
            "error_logs": (
                "2026-12-10T18:05:33Z ERROR [checkout-api] redis_store: Slow command HGETALL promo_bundle_matrix (412ms)\n"
                "REDIS INFO: evicted_keys=894120 blocked_clients=19"
            ),
            "confirmed_root_cause": (
                "Redis eviction storm caused by unbounded per-user cart snapshot hashes exceeding 4GB shard cap."
            ),
            "fix_applied": (
                "Compressed cart snapshots with zstd, set 2h sliding TTL, and scaled Redis memory from 4GB to 16GB."
            ),
            "prevention_notes": "Mandate TTL on all checkout cache writes and alert at used_memory > 80%.",
            "verified_by": "priya.oncall",
        },
        {
            "days_ago": 2,
            "duration_minutes": 24,
            "title": f"{DEMO_TITLE_TAG} Search facet cache stampede from Redis OOM and eviction storm",
            "service_name": "search-indexer",
            "environment": "production",
            "severity": "medium",
            "category": "cache",
            "symptoms": (
                "Faceted search queries bypassing cache and saturating OpenSearch query threads."
            ),
            "error_logs": (
                "2026-12-14T08:50:19Z WARN [search-indexer] facet_cache: redis.exceptions.ResponseError OOM command not allowed\n"
                "evicted_keys_per_sec=9800 hit_ratio=0.14"
            ),
            "confirmed_root_cause": (
                "Redis eviction storm triggered by high-cardinality filter permutation cache keys generated by "
                "crawler bot traffic."
            ),
            "fix_applied": (
                "Applied normalized facet cache key allowlist, singleflight stampede lock, and 15m TTL."
            ),
            "prevention_notes": "Normalize and bound cache key cardinality before writing facet responses to Redis.",
            "verified_by": "devon.sre",
        },

        # --- Pattern 4: Third-party API timeout (x3) ---
        {
            "days_ago": 10,
            "duration_minutes": 55,
            "title": f"{DEMO_TITLE_TAG} Checkout stalled by third-party tax calculation API timeout",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "high",
            "category": "networking",
            "symptoms": (
                "Gunicorn worker threads exhausted during checkout quote calculation; upstream tax provider latency > 15s."
            ),
            "error_logs": (
                "2026-12-06T15:31:08Z ERROR [checkout-api] tax_provider: httpx.ReadTimeout: timed out after 15.0s calling https://api.taxvendor.example/v2/quote\n"
                "METRICS gunicorn_busy_workers=32/32"
            ),
            "confirmed_root_cause": (
                "Third-party API timeout from upstream tax calculation vendor cascaded because checkout-api used "
                "a 15s blocking HTTP timeout with no circuit breaker."
            ),
            "fix_applied": (
                "Lowered tax client timeout to 2.5s, enabled circuit breaker with cached ZIP-rate fallback, and restarted saturated workers."
            ),
            "prevention_notes": "All external SaaS integrations must enforce <=3s timeouts and graceful fallback circuit breakers.",
            "verified_by": "meera.sre",
        },
        {
            "days_ago": 5,
            "duration_minutes": 34,
            "title": f"{DEMO_TITLE_TAG} Payments worker retries backing up on third-party fraud-check API timeout",
            "service_name": "payments-worker",
            "environment": "production",
            "severity": "high",
            "category": "networking",
            "symptoms": (
                "Card authorization lag climbed to 12s; fraud-scoring webhook calls failing with ReadTimeout."
            ),
            "error_logs": (
                "2026-12-11T17:12:41Z ERROR [payments-worker] fraud_client: requests.exceptions.ReadTimeout: HTTPSConnectionPool(host='fraud-api.partner.test', port=443): Read timed out (read timeout=10)\n"
                "METRICS worker_retry_queue=1290"
            ),
            "confirmed_root_cause": (
                "Third-party API timeout on partner fraud-scoring service exhausted Celery concurrency slots due to "
                "synchronous retries without exponential jitter."
            ),
            "fix_applied": (
                "Switched fraud-check calls to 2s timeout, added exponential backoff with jitter, and enabled local velocity-rule fallback."
            ),
            "prevention_notes": "Isolate slow partner API tasks into separate low-priority Celery queues.",
            "verified_by": "priya.oncall",
        },
        {
            "days_ago": 2,
            "duration_minutes": 19,
            "title": f"{DEMO_TITLE_TAG} Auth SSO callback timing out on third-party OIDC IdP API",
            "service_name": "auth-service",
            "environment": "staging",
            "severity": "medium",
            "category": "networking",
            "symptoms": (
                "Enterprise SSO login attempts hang for 20s before returning 504 Gateway Timeout."
            ),
            "error_logs": (
                "2026-12-14T11:02:14Z ERROR [auth-service] oidc_client: Upstream timeout fetching token endpoint https://idp.vendor.test/oauth/token (timeout=20s)"
            ),
            "confirmed_root_cause": (
                "Third-party API timeout from partner OIDC token endpoint combined with missing connection keep-alive "
                "reuse caused TCP handshake timeouts."
            ),
            "fix_applied": (
                "Enabled persistent HTTP connection pooling, reduced OIDC token exchange timeout to 4s, and cached JWKS for 10 minutes."
            ),
            "prevention_notes": "Cache OIDC discovery and JWKS metadata locally with stale-while-revalidate fallback.",
            "verified_by": "arjun.sre",
        },

        # --- Pattern 5: Expired TLS cert (x2) ---
        {
            "days_ago": 9,
            "duration_minutes": 46,
            "title": f"{DEMO_TITLE_TAG} Auth service mTLS webhook handshake failing due to expired TLS cert",
            "service_name": "auth-service",
            "environment": "production",
            "severity": "critical",
            "category": "security",
            "symptoms": (
                "Internal service-to-service token introspection returning SSLCertVerificationError across checkout-api."
            ),
            "error_logs": (
                "2026-12-07T00:12:03Z ERROR [auth-service] ssl: ssl.SSLCertVerificationError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: certificate has expired\n"
                "cert_cn=auth-internal.prod.svc expiry=2026-12-07T00:00:00Z"
            ),
            "confirmed_root_cause": (
                "Expired TLS certificate on auth-internal.prod.svc because cert-manager renewal webhook was blocked "
                "by a stale NetworkPolicy."
            ),
            "fix_applied": (
                "Fixed cert-manager egress NetworkPolicy rule, triggered immediate CertificateRequest renewal, and reloaded Envoy TLS secrets."
            ),
            "prevention_notes": "Add Blackbox exporter probe alerting 30d and 7d before internal mTLS cert expiry.",
            "verified_by": "meera.sre",
        },
        {
            "days_ago": 3,
            "duration_minutes": 27,
            "title": f"{DEMO_TITLE_TAG} Payments webhook signer rejected by expired upstream TLS certificate",
            "service_name": "payments-worker",
            "environment": "staging",
            "severity": "high",
            "category": "security",
            "symptoms": (
                "Outbound settlement webhook deliveries failing 100% in staging with TLS handshake abort."
            ),
            "error_logs": (
                "2026-12-13T04:19:55Z ERROR [payments-worker] webhook_dispatcher: urllib3.exceptions.SSLError: [SSL: CERTIFICATE_VERIFY_FAILED] certificate has expired (_ssl.c:1006)"
            ),
            "confirmed_root_cause": (
                "Expired TLS cert on staging webhook receiver endpoint after manual cert override bypassed auto-renewal."
            ),
            "fix_applied": (
                "Removed manual secret pin, re-enabled ACME/cert-manager auto-rotation, and replayed buffered webhooks."
            ),
            "prevention_notes": "Monitor staging TLS certificates with the same expiry threshold alerts as production.",
            "verified_by": "priya.oncall",
        },

        # --- Pattern 6: Disk full on log volume (x2) ---
        {
            "days_ago": 9,
            "duration_minutes": 52,
            "title": f"{DEMO_TITLE_TAG} Search indexer nodes stuck read-only due to disk full on log volume",
            "service_name": "search-indexer",
            "environment": "production",
            "severity": "critical",
            "category": "storage",
            "symptoms": (
                "Indexer pods crash-looping; /var/log volume at 100% utilization blocking RocksDB WAL writes."
            ),
            "error_logs": (
                "2026-12-07T13:55:21Z FATAL [search-indexer] wal_writer: OSError: [Errno 28] No space left on device: '/var/log/indexer/audit.log'\n"
                "DISK_USAGE mount=/var/log used_pct=100% avail_bytes=0"
            ),
            "confirmed_root_cause": (
                "Disk full on log volume because DEBUG query logging was left enabled and logrotate lacked a maxsize limit."
            ),
            "fix_applied": (
                "Truncated rotated debug logs, disabled verbose query audit logging, and added logrotate copytruncate with maxsize 200M."
            ),
            "prevention_notes": "Separate WAL data and application log mounts and alert on disk_used_pct > 80%.",
            "verified_by": "devon.sre",
        },
        {
            "days_ago": 4,
            "duration_minutes": 26,
            "title": f"{DEMO_TITLE_TAG} Checkout API node readiness failures from disk full on /var/log volume",
            "service_name": "checkout-api",
            "environment": "staging",
            "severity": "high",
            "category": "storage",
            "symptoms": (
                "Staging checkout instances marked DiskPressure=True and evicted from Kubernetes node."
            ),
            "error_logs": (
                "2026-12-12T07:33:14Z ERROR [checkout-api] containerd: write /var/log/pods/checkout-api.log: no space left on device\n"
                "kube-node condition DiskPressure=True mount=/var/log"
            ),
            "confirmed_root_cause": (
                "Disk full on log volume caused by tight retry exception stack traces filling container stdout logs faster than daily rotation."
            ),
            "fix_applied": (
                "Purged old rotated container logs, configured containerd max-log-size=50Mi max-files=5, and throttled duplicate stack-trace logging."
            ),
            "prevention_notes": "Enforce container runtime log rotation limits across all node pools.",
            "verified_by": "arjun.sre",
        },

        # --- Additional realistic SRE incidents across the 4 services (7 more => 25 total) ---
        {
            "days_ago": 10,
            "duration_minutes": 61,
            "title": f"{DEMO_TITLE_TAG} Search indexer Kafka consumer lag spike from poison-pill document",
            "service_name": "search-indexer",
            "environment": "production",
            "severity": "high",
            "category": "messaging",
            "symptoms": (
                "Product catalog updates delayed by 45 minutes; partition 3 consumer offset stuck repeating the same message."
            ),
            "error_logs": (
                "2026-12-06T09:14:22Z ERROR [search-indexer] consumer: UnicodeDecodeError parsing catalog event offset=9981234 partition=3\n"
                "METRICS kafka_consumer_lag=142890"
            ),
            "confirmed_root_cause": (
                "Malformed UTF-16 catalog payload acted as a poison-pill message without dead-letter routing in search-indexer."
            ),
            "fix_applied": (
                "Added try/except schema validation forwarding invalid payloads to catalog-dlq topic and committed offset past poison message."
            ),
            "prevention_notes": "Every Kafka consumer must implement dead-letter queue fallback after 3 deserialization failures.",
            "verified_by": "devon.sre",
        },
        {
            "days_ago": 8,
            "duration_minutes": 40,
            "title": f"{DEMO_TITLE_TAG} Payments worker duplicate charge guard lock contention under retry burst",
            "service_name": "payments-worker",
            "environment": "production",
            "severity": "critical",
            "category": "database",
            "symptoms": (
                "Concurrent webhook delivery retries triggered PostgreSQL deadlock detected errors on idempotency_keys table."
            ),
            "error_logs": (
                "2026-12-08T20:11:09Z ERROR [payments-worker] pg: psycopg2.errors.DeadlockDetected: deadlock detected\n"
                "DETAIL: Process 412 waits for ShareLock on transaction 884122; blocked by process 419"
            ),
            "confirmed_root_cause": (
                "Inconsistent lock acquisition order between payment capture and idempotency_keys row updates caused database deadlocks."
            ),
            "fix_applied": (
                "Standardized row lock ordering (`SELECT ... FOR UPDATE` on ledger account first) and switched idempotency insert to ON CONFLICT DO NOTHING."
            ),
            "prevention_notes": "Run concurrent chaos tests against idempotency handlers during CI.",
            "verified_by": "meera.sre",
        },
        {
            "days_ago": 7,
            "duration_minutes": 33,
            "title": f"{DEMO_TITLE_TAG} Checkout API CoreDNS lookup timeouts causing intermittent 502s",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "high",
            "category": "networking",
            "symptoms": (
                "2.5% of internal gRPC calls from checkout-api to auth-service failed with DNS name resolution timeout."
            ),
            "error_logs": (
                "2026-12-09T21:40:02Z ERROR [checkout-api] grpc_client: DNS resolution failed for auth-service.prod.svc.cluster.local: EAI_AGAIN\n"
                "METRICS coredns_conntrack_drops_per_sec=340"
            ),
            "confirmed_root_cause": (
                "Kubernetes conntrack table saturation combined with ndots:5 DNS search expansion overloaded CoreDNS UDP sockets."
            ),
            "fix_applied": (
                "Enabled NodeLocal DNSCache daemonset and set pod dnsConfig ndots:2 for checkout-api."
            ),
            "prevention_notes": "Deploy NodeLocal DNSCache on all production clusters and alert on conntrack table usage > 75%.",
            "verified_by": "arjun.sre",
        },
        {
            "days_ago": 6,
            "duration_minutes": 39,
            "title": f"{DEMO_TITLE_TAG} Search indexer OOMKilled during full-catalog nightly reindex",
            "service_name": "search-indexer",
            "environment": "production",
            "severity": "high",
            "category": "memory",
            "symptoms": (
                "Reindex batch pod terminated with ExitCode 137 halfway through loading 1.2M SKU attributes into RAM."
            ),
            "error_logs": (
                "2026-12-10T02:18:44Z FATAL [search-indexer] k8s_event: Container search-indexer terminated: Reason=OOMKilled ExitCode=137 MemoryLimit=4096Mi"
            ),
            "confirmed_root_cause": (
                "Unbounded in-memory accumulation of full catalog documents before streaming bulk batches caused heap RSS to exceed 4GiB limit."
            ),
            "fix_applied": (
                "Refactored reindex reader to stream cursor chunks of 500 SKUs and yield buffers after each OpenSearch bulk flush."
            ),
            "prevention_notes": "Cap batch worker in-memory buffer size and monitor container working_set_bytes > 80%.",
            "verified_by": "devon.sre",
        },
        {
            "days_ago": 5,
            "duration_minutes": 31,
            "title": f"{DEMO_TITLE_TAG} Auth service CPU saturation during RSA key rotation burst",
            "service_name": "auth-service",
            "environment": "production",
            "severity": "high",
            "category": "compute",
            "symptoms": (
                "Auth pod CPU pegged at 96%; p99 login latency climbed from 40ms to 1.8s after JWKS cache miss."
            ),
            "error_logs": (
                "2026-12-11T09:05:17Z WARN [auth-service] jwks_cache: miss storm triggering synchronous RSA-4096 verify bursts\n"
                "METRICS cpu_utilization=96.4% p99_ms=1840"
            ),
            "confirmed_root_cause": (
                "Simultaneous JWKS cache expiration across all auth replicas caused redundant cold verification fetches and CPU contention."
            ),
            "fix_applied": (
                "Added jittered background JWKS refresh before TTL expiry and switched signing verification to pre-warmed key objects."
            ),
            "prevention_notes": "Use staggered TTL jitter on all security key caches.",
            "verified_by": "priya.oncall",
        },
        {
            "days_ago": 3,
            "duration_minutes": 22,
            "title": f"{DEMO_TITLE_TAG} Payments worker poison-pill refund event blocking queue partition",
            "service_name": "payments-worker",
            "environment": "staging",
            "severity": "medium",
            "category": "messaging",
            "symptoms": (
                "Staging refund queue stuck retrying malformed negative-amount legacy refund event every 5 seconds."
            ),
            "error_logs": (
                "2026-12-13T16:12:08Z ERROR [payments-worker] refund_processor: ValueError: refund_amount_cents must be > 0 (got -500)"
            ),
            "confirmed_root_cause": (
                "Unvalidated legacy migration event lacked amount constraint check and retried infinitely instead of dead-lettering."
            ),
            "fix_applied": (
                "Configured max_retries=3 with dead-letter queue routing for ValueError schema rejections and cleared poisoned message."
            ),
            "prevention_notes": "Distinguish non-retryable validation errors from transient network errors in Celery tasks.",
            "verified_by": "meera.sre",
        },
        {
            "days_ago": 1,
            "duration_minutes": 16,
            "title": f"{DEMO_TITLE_TAG} Checkout API thread starvation on slow downstream inventory lock check",
            "service_name": "checkout-api",
            "environment": "production",
            "severity": "high",
            "category": "application",
            "symptoms": (
                "Checkout reserve-inventory call p95 rose to 6.2s when single-SKU flash drop caused synchronous Redis lock spin-wait."
            ),
            "error_logs": (
                "2026-12-15T10:42:30Z WARN [checkout-api] inventory_lock: spin-wait exhausted 5000ms for sku=FLASH-2026\n"
                "METRICS worker_threads_waiting=44"
            ),
            "confirmed_root_cause": (
                "Tight 50ms Redis lock polling loop on hot flash-sale SKU starved async workers."
            ),
            "fix_applied": (
                "Replaced polling loop with Redis Lua atomic stock decrement (`DECRBY` >= 0) eliminating lock contention."
            ),
            "prevention_notes": "Use atomic Lua scripts rather than spin-wait locks for hot inventory counters.",
            "verified_by": "arjun.sre",
        },
    ]

    assert len(raw_records) == 25, f"Expected 25 seed records, found {len(raw_records)}"

    prepared: list[dict] = []
    for idx, rec in enumerate(raw_records):
        created_at = now - timedelta(days=rec["days_ago"], hours=(idx % 6))
        resolved_at = created_at + timedelta(minutes=rec["duration_minutes"])
        item = dict(rec)
        item["created_at"] = created_at
        item["resolved_at"] = resolved_at
        prepared.append(item)
    return prepared


SYNTHETIC_DEMO_25: list[dict] = _build_realistic_seed_records()


def seed_realistic_demo(
    *, sync_hindsight: bool = True, organization_id: int | None = None
) -> dict:
    """Idempotently seed 25 resolved incidents and retain their verified fixes in Hindsight."""
    inserted = 0
    skipped = 0
    retained = 0
    retried_sync = 0
    failed_sync = 0

    for item in SYNTHETIC_DEMO_25:
        existing_q = Incident.query.filter_by(title=item["title"])
        if organization_id is not None:
            existing_q = existing_q.filter_by(organization_id=organization_id)
        existing = existing_q.first()
        if existing is None:
            incident = Incident(
                organization_id=organization_id,
                incident_key=_generate_next_incident_key(),
                title=item["title"],
                service_name=item["service_name"],
                environment=item["environment"],
                severity=item["severity"],
                category=item["category"],
                symptoms=item["symptoms"],
                error_logs=item["error_logs"],
                status="resolved",
                created_at=item["created_at"],
                resolved_at=item["resolved_at"],
            )
            db.session.add(incident)
            db.session.flush()

            resolution = Resolution(
                organization_id=organization_id,
                incident_id=incident.id,
                confirmed_root_cause=item["confirmed_root_cause"],
                fix_applied=item["fix_applied"],
                prevention_notes=item["prevention_notes"],
                verified_by=item["verified_by"],
                stored_in_hindsight=False,
                created_at=item["resolved_at"],
            )
            db.session.add(resolution)
            db.session.commit()
            inserted += 1
        else:
            incident = existing
            resolution = (
                Resolution.query.filter_by(incident_id=incident.id)
                .order_by(Resolution.id.desc())
                .first()
            )
            if resolution is None:
                resolution = Resolution(
                    organization_id=incident.organization_id,
                    incident_id=incident.id,
                    confirmed_root_cause=item["confirmed_root_cause"],
                    fix_applied=item["fix_applied"],
                    prevention_notes=item["prevention_notes"],
                    verified_by=item["verified_by"],
                    stored_in_hindsight=False,
                    created_at=item["resolved_at"],
                )
                db.session.add(resolution)
                db.session.commit()
            skipped += 1

        if sync_hindsight and not resolution.stored_in_hindsight:
            was_existing_retry = existing is not None
            retain_res = hindsight_service.retain_verified_resolution(
                incident_key=incident.incident_key,
                service_name=incident.service_name,
                environment=incident.environment,
                category=incident.category,
                severity=incident.severity,
                confirmed_root_cause=resolution.confirmed_root_cause,
                fix_applied=resolution.fix_applied,
                prevention_notes=resolution.prevention_notes,
                verified_by=resolution.verified_by,
                resolution_id=resolution.id,
                organization_id=incident.organization_id,
            )
            if retain_res.get("stored"):
                resolution.stored_in_hindsight = True
                db.session.commit()
                retained += 1
                if was_existing_retry:
                    retried_sync += 1
            else:
                failed_sync += 1

    return {
        "total_templates": len(SYNTHETIC_DEMO_25),
        "inserted": inserted,
        "skipped": skipped,
        "retained_in_hindsight": retained,
        "retried_sync": retried_sync,
        "failed_sync": failed_sync,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Idempotently seed 25 realistic resolved SRE incidents and retain in Hindsight."
    )
    parser.add_argument(
        "--skip-hindsight",
        action="store_true",
        help="Persist records in SQL only without retaining into Hindsight Cloud.",
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        summary = seed_realistic_demo(sync_hindsight=not args.skip_hindsight)
        print(f"Seed summary: {summary}")


if __name__ == "__main__":
    main()
