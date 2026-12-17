"""Standalone Celery worker entrypoint for IncidentMind AI.

Run on Windows:
    cd backend
    .\.venv\Scripts\celery.exe -A celery_worker.celery_app worker --loglevel=info --pool=solo
"""

from app import create_app
from app.celery_app import celery_app

flask_app = create_app()

__all__ = ["celery_app", "flask_app"]
