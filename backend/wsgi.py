"""Production WSGI entry point for Gunicorn / Render deployment."""

from app import create_app

app = create_app()
