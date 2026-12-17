"""Blueprint registration helpers."""

from flask import Flask

from app.routes.agents import agents_bp
from app.routes.auth import auth_bp
from app.routes.collaboration import collaboration_bp
from app.routes.dashboard import dashboard_bp
from app.routes.health import health_bp
from app.routes.incidents import incidents_bp
from app.routes.memory import memory_bp
from app.routes.monitoring import monitoring_bp
from app.routes.organizations import organizations_bp


def register_blueprints(app: Flask) -> None:
    """Attach all API blueprints to the Flask application."""
    app.register_blueprint(auth_bp, url_prefix="/api")
    app.register_blueprint(organizations_bp, url_prefix="/api")
    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(incidents_bp, url_prefix="/api")
    app.register_blueprint(dashboard_bp, url_prefix="/api")
    app.register_blueprint(memory_bp, url_prefix="/api")
    app.register_blueprint(monitoring_bp, url_prefix="/api")
    app.register_blueprint(agents_bp, url_prefix="/api")
    app.register_blueprint(collaboration_bp, url_prefix="/api")
