"""Supabase JWT verification and route protection helpers."""

from functools import wraps
from flask import current_app, g, has_request_context, request
import jwt
from jwt import PyJWKClient

from app.utils.errors import ForbiddenError, NotFoundError, UnauthorizedError, ValidationError

_ASYMMETRIC_ALGORITHMS = {"RS256", "RS384", "RS512", "ES256", "ES384", "ES512", "EdDSA"}


def is_auth_configured() -> bool:
    """Return True when Supabase JWKS URL or JWT secret is configured."""
    jwks_url = (current_app.config.get("SUPABASE_JWKS_URL") or "").strip()
    jwt_secret = (current_app.config.get("SUPABASE_JWT_SECRET") or "").strip()
    return bool(jwks_url or jwt_secret)


def _get_jwk_client(jwks_url: str) -> PyJWKClient:
    """Return a cached PyJWKClient scoped to the current Flask app."""
    clients: dict[str, PyJWKClient] = current_app.extensions.setdefault(
        "supabase_jwk_clients", {}
    )
    if jwks_url not in clients:
        clients[jwks_url] = PyJWKClient(
            jwks_url,
            cache_jwk_set=True,
            lifespan=300,
            timeout=10,
        )
    return clients[jwks_url]


def extract_bearer_token() -> str:
    """Extract the Bearer token from the Authorization header or raise 401."""
    auth_header = (request.headers.get("Authorization") or "").strip()
    if not auth_header:
        raise UnauthorizedError("Missing Authorization header.")

    parts = auth_header.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise UnauthorizedError("Authorization header must use Bearer token format.")

    return parts[1].strip()


def verify_supabase_jwt(token: str) -> dict:
    """Verify a Supabase-issued JWT using JWKS (asymmetric) or HS256 secret."""
    supabase_url = (current_app.config.get("SUPABASE_URL") or "").strip().rstrip("/")
    jwks_url = (current_app.config.get("SUPABASE_JWKS_URL") or "").strip()
    jwt_secret = (current_app.config.get("SUPABASE_JWT_SECRET") or "").strip()
    audience = (current_app.config.get("SUPABASE_JWT_AUDIENCE") or "").strip() or "authenticated"

    if not jwks_url and not jwt_secret:
        raise UnauthorizedError("Supabase authentication is not configured on the server.")

    try:
        header = jwt.get_unverified_header(token)
    except jwt.InvalidTokenError as exc:
        raise UnauthorizedError("Invalid authentication token header.") from exc

    alg = (header.get("alg") or "").strip()
    if not alg or alg.lower() == "none":
        raise UnauthorizedError("Unsupported JWT signing algorithm.")

    expected_issuer = f"{supabase_url}/auth/v1" if supabase_url else None
    decode_kwargs: dict = {
        "audience": audience,
        "options": {"require": ["exp", "sub"]},
    }
    if expected_issuer:
        decode_kwargs["issuer"] = expected_issuer

    try:
        if alg in _ASYMMETRIC_ALGORITHMS:
            if not jwks_url:
                raise UnauthorizedError(
                    "SUPABASE_URL or SUPABASE_JWKS_URL is required to verify asymmetric tokens."
                )
            signing_key = _get_jwk_client(jwks_url).get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                **decode_kwargs,
            )
        elif alg == "HS256":
            if not jwt_secret:
                raise UnauthorizedError(
                    "HS256 token rejected because SUPABASE_JWT_SECRET is not configured."
                )
            claims = jwt.decode(
                token,
                jwt_secret,
                algorithms=["HS256"],
                **decode_kwargs,
            )
        else:
            raise UnauthorizedError("Unsupported JWT signing algorithm.")
    except UnauthorizedError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Authentication token has expired.") from exc
    except (jwt.InvalidTokenError, jwt.PyJWKClientError) as exc:
        raise UnauthorizedError("Invalid or unverifiable authentication token.") from exc

    if not isinstance(claims, dict) or not claims.get("sub"):
        raise UnauthorizedError("Authentication token is missing subject claim.")

    return claims


def authenticate_request() -> dict:
    """Verify the current request's Bearer token and attach user info to Flask g."""
    token = extract_bearer_token()
    claims = verify_supabase_jwt(token)
    g.current_user = claims
    g.current_user_id = claims.get("sub")
    g.current_user_email = claims.get("email")
    return claims


def require_auth(view_func):
    """Decorator enforcing verified Supabase JWT authentication on a route."""

    @wraps(view_func)
    def wrapper(*args, **kwargs):
        authenticate_request()
        return view_func(*args, **kwargs)

    return wrapper


def resolve_organization_context(*, expected_org_id: int | None = None):
    """Resolve and validate the authenticated user's active organization and membership role."""
    from app.models.organization import OrganizationMembership

    if not getattr(g, "current_user_id", None):
        authenticate_request()

    user_id = str(g.current_user_id)
    header_raw = (request.headers.get("X-Organization-Id") or "").strip() if has_request_context() else ""

    requested_org_id: int | None = expected_org_id
    if requested_org_id is None and header_raw:
        try:
            requested_org_id = int(header_raw)
        except ValueError as exc:
            raise ValidationError("Header 'X-Organization-Id' must be an integer.") from exc

    if requested_org_id is not None:
        if expected_org_id is not None and header_raw:
            try:
                hdr_int = int(header_raw)
            except ValueError as exc:
                raise ValidationError("Header 'X-Organization-Id' must be an integer.") from exc
            if hdr_int != expected_org_id:
                raise ForbiddenError(
                    "Requested organization does not match active 'X-Organization-Id' header."
                )

        membership = (
            OrganizationMembership.query.filter_by(
                user_id=user_id,
                organization_id=requested_org_id,
            )
            .first()
        )
        if membership is None:
            raise ForbiddenError(
                "You do not belong to the requested organization."
            )
        if membership.status != "active" or membership.organization is None:
            raise ForbiddenError(
                "Your membership in this organization is suspended or inactive."
            )
    else:
        active_memberships = (
            OrganizationMembership.query.filter_by(user_id=user_id, status="active")
            .order_by(OrganizationMembership.organization_id.asc())
            .all()
        )
        if not active_memberships:
            raise ForbiddenError(
                "No active organization membership found. Create or join an organization first."
            )
        if len(active_memberships) > 1:
            raise ForbiddenError(
                "Multiple active organizations found; specify the 'X-Organization-Id' header."
            )
        membership = active_memberships[0]
        if membership.organization is None:
            raise ForbiddenError("Active organization record is unavailable.")

    g.current_organization = membership.organization
    g.current_organization_id = membership.organization_id
    g.current_membership = membership
    g.current_org_role = membership.role
    return membership


def resolve_active_organization_id(explicit_org_id: int | None = None) -> int | None:
    """Return explicit org ID or active Flask request organization ID."""
    if explicit_org_id is not None:
        return explicit_org_id
    if has_request_context():
        return getattr(g, "current_organization_id", None)
    return None


def require_organization(view_func):
    """Decorator enforcing Supabase auth + verified active organization membership."""

    @wraps(view_func)
    def wrapper(*args, **kwargs):
        authenticate_request()
        path_org_id = kwargs.get("org_id")
        resolve_organization_context(
            expected_org_id=int(path_org_id) if path_org_id is not None else None
        )
        return view_func(*args, **kwargs)

    return wrapper


def require_role(*allowed_roles: str):
    """Decorator enforcing organization membership AND an allowed RBAC role."""
    allowed_set = frozenset(role.strip().lower() for role in allowed_roles)

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(*args, **kwargs):
            authenticate_request()
            path_org_id = kwargs.get("org_id")
            membership = getattr(g, "current_membership", None)
            if membership is None or (
                path_org_id is not None
                and getattr(g, "current_organization_id", None) != int(path_org_id)
            ):
                membership = resolve_organization_context(
                    expected_org_id=int(path_org_id) if path_org_id is not None else None
                )
            if membership.role not in allowed_set:
                raise ForbiddenError(
                    f"Role '{membership.role}' lacks permission for this action. Required: {', '.join(sorted(allowed_set))}."
                )
            return view_func(*args, **kwargs)

        return wrapper

    return decorator


def verify_resource_ownership(
    resource,
    *,
    organization_id: int | None = None,
    resource_label: str = "Resource",
) -> None:
    """Ensure a model resource belongs strictly to the active organization (blocks cross-tenant & unassigned access)."""
    if resource is None:
        raise NotFoundError(f"{resource_label} was not found.")
    target_org_id = resolve_active_organization_id(organization_id)
    if target_org_id is None:
        return
    if getattr(resource, "organization_id", None) != target_org_id:
        raise NotFoundError(f"{resource_label} was not found.")
