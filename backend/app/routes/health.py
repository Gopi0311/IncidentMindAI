"""Health check endpoint reporting service and dependency status."""

from datetime import datetime, timezone
import importlib.util
from flask import Blueprint, current_app, jsonify, request
from groq import Groq
from sqlalchemy import text

from app.extensions import db, limiter
from app.services.auth_service import authenticate_request, is_auth_configured
from app.services.hindsight_service import probe_hindsight_connectivity
from app.utils.sanitizer import is_secret_configured

health_bp = Blueprint("health", __name__)


def _is_probe_request() -> bool:
    """Return True when the caller explicitly asks for live provider probing."""
    return (request.args.get("probe") or "").strip().lower() in {"true", "1", "yes"}


def _probe_groq_connectivity(api_key: str) -> str:
    """Perform a lightweight Groq models.list() check only when explicitly requested."""
    try:
        client = Groq(api_key=api_key, timeout=5.0, max_retries=0)
        client.models.list(timeout=5.0)
        return "reachable"
    except Exception:
        return "unreachable"


@health_bp.get("/health")
@limiter.limit(
    lambda: current_app.config.get("RATELIMIT_HEALTH_PROBE", "10 per minute"),
    exempt_when=lambda: not _is_probe_request(),
)
def health_check():
    """Return live backend, SQLite/PostgreSQL, auth, Groq, and Hindsight readiness.

    Basic /api/health remains public for platform health checks; ?probe=true
    requires a verified Supabase Bearer token and has a strict rate limit.
    """
    probe_requested = _is_probe_request()
    if probe_requested:
        authenticate_request()

    database_status = "ok"
    try:
        db.session.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - defensive runtime check
        database_status = f"error: {exc.__class__.__name__}"

    groq_sdk_installed = importlib.util.find_spec("groq") is not None
    hindsight_sdk_installed = importlib.util.find_spec("hindsight_client") is not None

    groq_api_key = current_app.config.get("GROQ_API_KEY", "")
    hindsight_api_key = current_app.config.get("HINDSIGHT_API_KEY", "")

    groq_configured = is_secret_configured(groq_api_key)
    hindsight_configured = is_secret_configured(hindsight_api_key)

    if not groq_configured:
        groq_reachable = "not_configured"
    elif probe_requested and groq_sdk_installed:
        groq_reachable = _probe_groq_connectivity(groq_api_key)
    else:
        groq_reachable = "unknown"

    if not hindsight_configured:
        hindsight_reachable = "not_configured"
    elif probe_requested and hindsight_sdk_installed:
        hindsight_reachable = probe_hindsight_connectivity()
    else:
        hindsight_reachable = "unknown"

    db_uri = str(current_app.config.get("SQLALCHEMY_DATABASE_URI", ""))
    db_engine = "postgresql" if db_uri.startswith("postgresql") else "sqlite"

    payload = {
        "status": "ok" if database_status == "ok" else "degraded",
        "service": "incidentmind-backend",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "database": {
            "engine": db_engine,
            "status": database_status,
        },
        "auth": {
            "provider": "supabase",
            "configured": is_auth_configured(),
        },
        "integrations": {
            "groq": {
                "sdk_installed": groq_sdk_installed,
                "configured": groq_configured,
                "reachable": groq_reachable,
                "model": current_app.config.get("GROQ_MODEL"),
            },
            "hindsight": {
                "sdk_installed": hindsight_sdk_installed,
                "configured": hindsight_configured,
                "reachable": hindsight_reachable,
                "base_url": current_app.config.get("HINDSIGHT_BASE_URL"),
                "bank_id": current_app.config.get("HINDSIGHT_BANK_ID"),
            },
        },
    }
    status_code = 200 if database_status == "ok" else 503
    return jsonify(payload), status_code
