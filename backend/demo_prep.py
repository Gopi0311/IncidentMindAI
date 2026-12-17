"""Safe, repeatable hackathon demo preparation helper for IncidentMind AI.

Prepares clearly labelled [SYNTHETIC DEMO] incidents for the two-incident
Hindsight memory recall demonstration without deleting real records or
modifying Hindsight Cloud memory history.

Usage (from backend/):
    .venv\\Scripts\\python.exe demo_prep.py                 # Prepare baseline + Demo Incident 1
    .venv\\Scripts\\python.exe demo_prep.py --stage-second  # Also stage Demo Incident 2
    .venv\\Scripts\\python.exe demo_prep.py --reset-demo    # Remove only [SYNTHETIC DEMO] records & re-stage Incident 1
"""

import argparse

from app import create_app
from app.extensions import db
from app.models import Incident
from app.services.incident_service import create_incident
from seed import seed_sample_incidents

DEMO_PREFIX = "[SYNTHETIC DEMO]"

DEMO_INCIDENT_1 = {
    "title": f"{DEMO_PREFIX} Payment service database connection pool exhausted during checkout",
    "service_name": "payment-service",
    "environment": "staging",
    "severity": "high",
    "category": "database",
    "status": "open",
    "symptoms": (
        "Database connection pool exhausted during staging checkout burst. "
        "API latency spikes above 30s followed by HTTP 500 failures."
    ),
    "error_logs": (
        "sqlalchemy.exc.TimeoutError: QueuePool limit of size 15 overflow 5 reached, "
        "connection timed out, timeout 30.00\n"
        "WARN [payment-service] active_connections=20/20 waiting_requests=47"
    ),
}

DEMO_INCIDENT_2 = {
    "title": f"{DEMO_PREFIX} Payment service connection pool saturation on webhook retries",
    "service_name": "payment-service",
    "environment": "staging",
    "severity": "high",
    "category": "database",
    "status": "open",
    "symptoms": (
        "Database connection pool exhausted again under retry traffic; checkout "
        "workers stall waiting for available PostgreSQL connections."
    ),
    "error_logs": (
        "sqlalchemy.exc.TimeoutError: QueuePool limit of size 15 overflow 5 reached, "
        "connection timed out, timeout 30.00\n"
        "ERROR [payment-service] failed to acquire session from pool within 30s"
    ),
}

DEMO_INCIDENT_NETWORK = {
    "title": f"{DEMO_PREFIX} Checkout API upstream TLS handshake and gateway timeout",
    "service_name": "checkout-api",
    "environment": "staging",
    "severity": "high",
    "category": "network",
    "status": "open",
    "symptoms": (
        "Intermittent 502 Bad Gateway responses from checkout-api when calling "
        "downstream payment-gateway; p99 latency jumped from 120ms to 10.4s."
    ),
    "error_logs": (
        "ERROR [checkout-api] upstream timed out (110: Connection timed out) while "
        "reading response header from upstream payment-gateway:443\n"
        "WARN [envoy-ingress] reset_reason=connection_termination upstream_reset=184"
    ),
}

DEMO_INCIDENT_API = {
    "title": f"{DEMO_PREFIX} Auth gateway 503 service unavailable under token refresh spike",
    "service_name": "auth-gateway",
    "environment": "staging",
    "severity": "critical",
    "category": "api",
    "status": "open",
    "symptoms": (
        "Auth gateway returning HTTP 503 Service Unavailable for 38% of token "
        "refresh requests; circuit breaker tripped on downstream JWKS cache."
    ),
    "error_logs": (
        "ERROR [auth-gateway] HTTP 503 Service Unavailable: circuit_breaker=OPEN "
        "dependency=token-verifier error_rate=0.38\n"
        "CRITICAL [api-edge] healthcheck_failed status=503 consecutive_failures=5"
    ),
}


def reset_synthetic_demo_records() -> int:
    """Delete ONLY incidents prefixed with [SYNTHETIC DEMO], preserving all real records."""
    demo_rows = Incident.query.filter(Incident.title.like(f"{DEMO_PREFIX}%")).all()
    count = len(demo_rows)
    for row in demo_rows:
        db.session.delete(row)
    db.session.commit()
    return count


def ensure_demo_incident(payload: dict) -> tuple[Incident, bool]:
    """Create a synthetic demo incident if its exact title does not already exist."""
    existing = Incident.query.filter_by(title=payload["title"]).first()
    if existing is not None:
        return existing, False
    created = create_incident(payload)
    return created, True


def run_demo_prep(
    *,
    reset_demo: bool = False,
    stage_second: bool = False,
    stage_all: bool = False,
) -> dict:
    """Prepare predictable demo data while preserving real records and Hindsight history."""
    removed = reset_synthetic_demo_records() if reset_demo else 0
    sample_summary = seed_sample_incidents()
    inc1, created_1 = ensure_demo_incident(DEMO_INCIDENT_1)

    inc2 = None
    created_2 = False
    if stage_second or stage_all:
        inc2, created_2 = ensure_demo_incident(DEMO_INCIDENT_2)

    inc_net = None
    created_net = False
    inc_api = None
    created_api = False
    if stage_all:
        inc_net, created_net = ensure_demo_incident(DEMO_INCIDENT_NETWORK)
        inc_api, created_api = ensure_demo_incident(DEMO_INCIDENT_API)

    return {
        "removed_demo_records": removed,
        "sample_seed": sample_summary,
        "demo_incident_1": {
            "id": inc1.id,
            "incident_key": inc1.incident_key,
            "created": created_1,
        },
        "demo_incident_2": (
            {
                "id": inc2.id,
                "incident_key": inc2.incident_key,
                "created": created_2,
            }
            if inc2 is not None
            else None
        ),
        "demo_incident_network": (
            {
                "id": inc_net.id,
                "incident_key": inc_net.incident_key,
                "created": created_net,
            }
            if inc_net is not None
            else None
        ),
        "demo_incident_api": (
            {
                "id": inc_api.id,
                "incident_key": inc_api.incident_key,
                "created": created_api,
            }
            if inc_api is not None
            else None
        ),
        "hindsight_memory_preserved": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Safely prepare synthetic IncidentMind AI hackathon demo records."
    )
    parser.add_argument(
        "--reset-demo",
        action="store_true",
        help="Remove existing [SYNTHETIC DEMO] incidents from SQLite and re-create Demo Incident 1.",
    )
    parser.add_argument(
        "--stage-second",
        action="store_true",
        help="Also stage Demo Incident 2 (normally created after resolving Incident 1).",
    )
    parser.add_argument(
        "--all-scenarios",
        action="store_true",
        help="Stage all synthetic demo scenarios (database, network failure, and API availability).",
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        result = run_demo_prep(
            reset_demo=args.reset_demo,
            stage_second=args.stage_second,
            stage_all=args.all_scenarios,
        )
        print(f"Demo prep complete: {result}")
        print(
            "Note: Real incidents and existing Hindsight Cloud verified memories were preserved."
        )


if __name__ == "__main__":
    main()
