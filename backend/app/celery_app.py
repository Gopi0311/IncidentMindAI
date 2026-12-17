"""Celery application setup integrated cleanly with the Flask application factory."""

from __future__ import annotations

from celery import Celery
from flask import Flask, has_app_context
import redis

from app.utils.errors import ProviderUnavailableError

celery_app = Celery("incidentmind")
_flask_app: Flask | None = None


class FlaskContextTask(celery_app.Task):
    """Execute Celery tasks inside the active Flask application context."""

    abstract = True

    def __call__(self, *args, **kwargs):
        if has_app_context():
            return self.run(*args, **kwargs)
        if _flask_app is None:
            from app import create_app

            app = create_app()
        else:
            app = _flask_app
        with app.app_context():
            return self.run(*args, **kwargs)


celery_app.Task = FlaskContextTask


def init_celery(app: Flask) -> Celery:
    """Bind Flask configuration and app context to the shared Celery instance."""
    global _flask_app
    _flask_app = app

    broker_url = app.config.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0")
    result_backend = app.config.get("CELERY_RESULT_BACKEND", broker_url)

    celery_app.conf.update(
        broker_url=broker_url,
        result_backend=result_backend,
        task_always_eager=bool(app.config.get("CELERY_TASK_ALWAYS_EAGER", False)),
        task_eager_propagates=False,
        task_serializer="json",
        result_serializer="json",
        accept_content=["json"],
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        broker_connection_retry_on_startup=True,
        broker_transport_options={"visibility_timeout": 3600},
        task_soft_time_limit=int(app.config.get("CELERY_TASK_SOFT_TIME_LIMIT", 150)),
        task_time_limit=int(app.config.get("CELERY_TASK_TIME_LIMIT", 180)),
        imports=("app.tasks.orchestration_tasks",),
    )
    return celery_app


def verify_redis_broker_available(broker_url: str, *, timeout_seconds: float = 1.5) -> None:
    """Ping Redis broker before enqueuing so callers get a clear 503 if Redis is offline."""
    try:
        client = redis.Redis.from_url(
            broker_url,
            socket_connect_timeout=timeout_seconds,
            socket_timeout=timeout_seconds,
        )
        client.ping()
        if hasattr(client, "close"):
            client.close()
    except Exception as exc:
        raise ProviderUnavailableError(
            "Background worker queue (Redis) is unavailable. "
            "Ensure Redis is running and verify CELERY_BROKER_URL / REDIS_URL."
        ) from exc
