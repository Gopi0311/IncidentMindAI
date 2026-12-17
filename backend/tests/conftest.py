"""Pytest fixtures creating an isolated temporary SQLite database and auth helpers."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import jwt
import pytest

from app import create_app
from app.config import Config
from app.extensions import db, limiter

TEST_SUPABASE_URL = "https://test-project.supabase.co"
TEST_SUPABASE_JWT_SECRET = "test-only-hs256-jwt-secret-at-least-32-bytes"


class AuthenticatedTestClient:
    """Thin wrapper around FlaskClient that attaches a verified Bearer JWT."""

    def __init__(self, flask_client, token: str):
        self._client = flask_client
        self._headers = {"Authorization": f"Bearer {token}"}

    def _merge_headers(self, kwargs: dict) -> dict:
        merged = dict(self._headers)
        if kwargs.get("headers"):
            merged.update(kwargs["headers"])
        kwargs["headers"] = merged
        return kwargs

    def get(self, *args, **kwargs):
        return self._client.get(*args, **self._merge_headers(kwargs))

    def post(self, *args, **kwargs):
        return self._client.post(*args, **self._merge_headers(kwargs))

    def patch(self, *args, **kwargs):
        return self._client.patch(*args, **self._merge_headers(kwargs))

    def delete(self, *args, **kwargs):
        return self._client.delete(*args, **self._merge_headers(kwargs))


@pytest.fixture()
def make_token():
    """Factory fixture creating signed Supabase-style JWT tokens for tests."""

    def _make_token(
        *,
        sub: str = "user-123",
        email: str = "sre@incidentmind.test",
        role: str = "authenticated",
        aud: str = "authenticated",
        iss: str = f"{TEST_SUPABASE_URL}/auth/v1",
        exp_delta_seconds: int = 3600,
        secret: str = TEST_SUPABASE_JWT_SECRET,
        algorithm: str = "HS256",
    ) -> str:
        now = datetime.now(timezone.utc)
        payload = {
            "sub": sub,
            "email": email,
            "role": role,
            "aud": aud,
            "iss": iss,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=exp_delta_seconds)).timestamp()),
        }
        return jwt.encode(payload, secret, algorithm=algorithm)

    return _make_token


@pytest.fixture()
def app(tmp_path: Path):
    """Create a Flask app configured with an isolated temporary SQLite database."""
    db_file = tmp_path / "test_incidentmind.db"

    class TestConfig(Config):
        TESTING = True
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_file.as_posix()}"
        SQLALCHEMY_ENGINE_OPTIONS = {}
        GROQ_API_KEY = ""
        GROQ_MODEL = "openai/gpt-oss-120b"
        HINDSIGHT_API_KEY = ""
        HINDSIGHT_BASE_URL = "https://api.hindsight.ai"
        HINDSIGHT_BANK_ID = "incidentmind-test-bank"
        SUPABASE_URL = TEST_SUPABASE_URL
        SUPABASE_JWKS_URL = f"{TEST_SUPABASE_URL}/auth/v1/.well-known/jwks.json"
        SUPABASE_JWT_SECRET = TEST_SUPABASE_JWT_SECRET
        SUPABASE_JWT_AUDIENCE = "authenticated"
        RATELIMIT_ENABLED = True
        RATELIMIT_STORAGE_URI = "memory://"
        CELERY_TASK_ALWAYS_EAGER = True

    flask_app = create_app(TestConfig)
    with flask_app.app_context():
        limiter.enabled = False
        if getattr(limiter, "_storage", None) is not None:
            limiter.reset()

    yield flask_app

    with flask_app.app_context():
        if getattr(limiter, "_storage", None) is not None:
            limiter.reset()
        db.session.remove()
        db.engine.dispose()


@pytest.fixture()
def client(app):
    """Return an unauthenticated Flask test client."""
    return app.test_client()


@pytest.fixture()
def auth_client(app, make_token):
    """Return a Flask test client pre-authenticated with a verified test JWT and default admin org."""
    from app.models import Organization, OrganizationMembership
    from app.models.organization import build_isolated_bank_id

    with app.app_context():
        org = Organization.query.filter_by(slug="default-test-org").first()
        if org is None:
            org = Organization(
                name="Default Test Organization",
                slug="default-test-org",
                hindsight_bank_id=build_isolated_bank_id("default-test-org", seed="user-123"),
                created_by="user-123",
            )
            db.session.add(org)
            db.session.flush()

        membership = OrganizationMembership.query.filter_by(
            user_id="user-123", organization_id=org.id
        ).first()
        if membership is None:
            membership = OrganizationMembership(
                user_id="user-123",
                user_email="sre@incidentmind.test",
                organization_id=org.id,
                role="admin",
                status="active",
            )
            db.session.add(membership)
        db.session.commit()
        org_id = org.id

    client = AuthenticatedTestClient(app.test_client(), make_token())
    client._headers["X-Organization-Id"] = str(org_id)
    return client
