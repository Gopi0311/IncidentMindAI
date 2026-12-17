"""Authentication verification routes."""

from flask import Blueprint, g, jsonify

from app.services.auth_service import require_auth

auth_bp = Blueprint("auth", __name__)


@auth_bp.get("/auth/me")
@require_auth
def current_user_route():
    """Return the authenticated Supabase user's verified token claims summary."""
    claims = g.current_user or {}
    return (
        jsonify(
            {
                "id": g.current_user_id,
                "email": g.current_user_email,
                "role": claims.get("role"),
            }
        ),
        200,
    )
