"""Consistent API exceptions and Flask JSON error handlers."""

from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException


class ApiError(Exception):
    """Base application exception mapped to a structured JSON HTTP response."""

    status_code = 400
    error_code = "bad_request"

    def __init__(self, message: str, details: dict | list | None = None):
        super().__init__(message)
        self.message = message
        self.details = details


class ValidationError(ApiError):
    """Raised when request input fails validation."""

    status_code = 400
    error_code = "validation_error"


class UnauthorizedError(ApiError):
    """Raised when authentication credentials are missing, invalid, or expired."""

    status_code = 401
    error_code = "unauthorized"


class ForbiddenError(ApiError):
    """Raised when an authenticated user lacks organization access or RBAC permissions."""

    status_code = 403
    error_code = "forbidden"


class NotFoundError(ApiError):
    """Raised when a requested resource does not exist."""

    status_code = 404
    error_code = "not_found"


class RateLimitError(ApiError):
    """Raised when an operation exceeds configured provider burst limits."""

    status_code = 429
    error_code = "rate_limit_exceeded"


class ConflictError(ApiError):
    """Raised when an operation violates a domain safety rule."""

    status_code = 409
    error_code = "conflict"


class BadGatewayError(ApiError):
    """Raised when an upstream AI or external provider returns an invalid failure."""

    status_code = 502
    error_code = "upstream_provider_error"


class ProviderUnavailableError(ApiError):
    """Raised when a required AI provider is unconfigured or unreachable."""

    status_code = 503
    error_code = "provider_unavailable"


def register_error_handlers(app: Flask) -> None:
    """Register global JSON error handlers on the Flask app."""

    @app.errorhandler(ApiError)
    def handle_api_error(exc: ApiError):
        payload: dict = {
            "error": {
                "code": exc.error_code,
                "message": exc.message,
            }
        }
        if exc.details is not None:
            payload["error"]["details"] = exc.details
        return jsonify(payload), exc.status_code

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc: HTTPException):
        code = (exc.name or "http_error").lower().replace(" ", "_")
        if exc.code == 429:
            code = "rate_limit_exceeded"
        response = jsonify(
            {
                "error": {
                    "code": code,
                    "message": exc.description or exc.name,
                }
            }
        )
        # Preserve RateLimit headers (Retry-After, X-RateLimit-*) if provided
        if exc.code == 429 and getattr(exc, "response", None) is not None:
            for header_key, header_val in exc.get_headers():
                if header_key.lower() not in {"content-type", "content-length"}:
                    response.headers[header_key] = header_val
        return response, exc.code or 500

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc: Exception):
        app.logger.exception("Unhandled server exception: %s", exc)
        return (
            jsonify(
                {
                    "error": {
                        "code": "internal_server_error",
                        "message": "An unexpected server error occurred.",
                    }
                }
            ),
            500,
        )
