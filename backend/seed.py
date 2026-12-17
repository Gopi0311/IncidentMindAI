"""Standalone database seed script inserting 6 clearly labelled synthetic incidents.

Run manually from the backend/ directory:
    .venv\\Scripts\\python.exe seed.py

This script is intentionally separate from run.py so sample data is never
duplicated automatically on server startup.
"""

from app import create_app
from app.models import Incident
from app.services.incident_service import create_incident

SYNTHETIC_INCIDENTS = [
    {
        "title": "[SYNTHETIC SAMPLE] Database connection pool exhaustion on checkout",
        "service_name": "payments-api",
        "environment": "production",
        "severity": "critical",
        "category": "database",
        "status": "open",
        "symptoms": (
            "Checkout requests fail with 500 Internal Server Error after 30s timeout. "
            "Active database connections pinned at 100/100 during peak traffic."
        ),
        "error_logs": (
            "sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 10 reached, "
            "connection timed out, timeout 30.00"
        ),
    },
    {
        "title": "[SYNTHETIC SAMPLE] HTTP 502 Bad Gateway from edge ingress",
        "service_name": "api-gateway",
        "environment": "production",
        "severity": "critical",
        "category": "networking",
        "status": "investigating",
        "symptoms": (
            "External clients intermittently receive HTTP 502 responses across /v1/orders "
            "and /v1/users routes following upstream TLS certificate rotation."
        ),
        "error_logs": (
            "nginx: [error] upstream prematurely closed connection while reading response "
            "header from upstream, upstream: http://10.42.0.19:8080/v1/orders"
        ),
    },
    {
        "title": "[SYNTHETIC SAMPLE] High CPU utilization on token verification workers",
        "service_name": "auth-service",
        "environment": "production",
        "severity": "high",
        "category": "compute",
        "status": "open",
        "symptoms": (
            "Auth pod CPU pinned at 98% across all 6 replicas; p99 login latency degraded "
            "from 45ms to 2.4s."
        ),
        "error_logs": (
            "WARN worker-pool saturation: 412 queued JWT signature verification jobs; "
            "k8s HPA scaled to maxReplicas=6"
        ),
    },
    {
        "title": "[SYNTHETIC SAMPLE] Redis connection timeout in session store",
        "service_name": "session-cache",
        "environment": "staging",
        "severity": "high",
        "category": "cache",
        "status": "investigating",
        "symptoms": (
            "User sessions drop randomly and rate-limiter middleware falls back to fail-open "
            "mode during burst load."
        ),
        "error_logs": (
            "redis.exceptions.TimeoutError: Timeout reading from socket 10.18.4.12:6379 "
            "(socket_timeout=2.0s)"
        ),
    },
    {
        "title": "[SYNTHETIC SAMPLE] Failed deployment rollout on canary pods",
        "service_name": "checkout-service",
        "environment": "staging",
        "severity": "medium",
        "category": "deployment",
        "status": "open",
        "symptoms": (
            "Canary deployment v2.14.0 enters CrashLoopBackOff immediately after container "
            "start; readiness probe fails on port 8000."
        ),
        "error_logs": (
            "KeyError: 'STRIPE_WEBHOOK_SECRET' during app bootstrap; "
            "Back-off restarting failed container checkout-service"
        ),
    },
    {
        "title": "[SYNTHETIC SAMPLE] Memory exhaustion (OOMKilled) in batch aggregator",
        "service_name": "analytics-worker",
        "environment": "production",
        "severity": "high",
        "category": "memory",
        "status": "open",
        "symptoms": (
            "Nightly telemetry aggregation job restarts mid-run when processing large "
            "unbounded event payloads in memory."
        ),
        "error_logs": (
            "Container analytics-worker terminated: Reason=OOMKilled, ExitCode=137, "
            "MemoryLimit=2048Mi"
        ),
    },
]


def seed_sample_incidents() -> dict[str, int]:
    """Insert synthetic sample incidents once, skipping titles that already exist."""
    inserted = 0
    skipped = 0

    for item in SYNTHETIC_INCIDENTS:
        existing = Incident.query.filter_by(title=item["title"]).first()
        if existing is not None:
            skipped += 1
            continue
        create_incident(item)
        inserted += 1

    return {"inserted": inserted, "skipped": skipped}


if __name__ == "__main__":
    app = create_app()
    with app.app_context():
        summary = seed_sample_incidents()
        print(
            f"Seed complete: inserted={summary['inserted']}, skipped={summary['skipped']}"
        )
