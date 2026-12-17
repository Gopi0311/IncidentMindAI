"""Flask application factory for IncidentMind AI."""

import importlib
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask
from sqlalchemy import event, inspect, text
from sqlalchemy.engine import Engine
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import Config
from app.extensions import cors, db, limiter
from app.routes import register_blueprints
from app.utils.errors import register_error_handlers


_sqlite_pragma_registered = False


def _enable_sqlite_foreign_keys(db_uri: str) -> None:
    """Ensure SQLite enforces foreign key constraints once per process."""
    global _sqlite_pragma_registered
    if _sqlite_pragma_registered or not db_uri.startswith("sqlite"):
        return

    @event.listens_for(Engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    _sqlite_pragma_registered = True


def create_app(config_class: type[Config] = Config) -> Flask:
    """Create and configure the Flask application instance."""
    backend_root = Path(__file__).resolve().parent.parent
    env_file = backend_root / ".env"
    if env_file.is_file():
        load_dotenv(env_file)

    # Re-import or instantiate config after .env is loaded
    app = Flask(__name__, instance_path=str(backend_root / "instance"))
    app.config.from_object(config_class)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    if app.config.get("TRUST_PROXY_HEADERS", True):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    db.init_app(app)
    _enable_sqlite_foreign_keys(app.config["SQLALCHEMY_DATABASE_URI"])

    cors.init_app(
        app,
        resources={
            r"/api/*": {
                "origins": app.config["CORS_ORIGINS"],
                "allow_headers": ["Content-Type", "Authorization", "X-Organization-Id"],
                "methods": ["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
            }
        },
    )
    limiter.init_app(app)

    from app.celery_app import init_celery

    init_celery(app)

    register_error_handlers(app)
    register_blueprints(app)

    with app.app_context():
        importlib.import_module("app.models")
        db.create_all()
        _ensure_schema_columns()

    return app


def _ensure_schema_columns() -> None:
    """Safely add newly introduced columns on existing SQLite/PostgreSQL databases."""
    inspector = inspect(db.engine)
    dialect = db.engine.dialect.name
    bool_true = "1" if dialect == "sqlite" else "TRUE"
    bool_false = "0" if dialect == "sqlite" else "FALSE"

    migrations: dict[str, list[tuple[str, str]]] = {
        "organizations": [
            ("prevent_self_approval", f"BOOLEAN NOT NULL DEFAULT {bool_false}"),
        ],
        "investigations": [
            ("memory_enabled", f"BOOLEAN NOT NULL DEFAULT {bool_true}"),
            ("latency_ms", "INTEGER"),
            ("analysis_meta_json", "TEXT"),
            ("feedback_json", "TEXT"),
        ],
        "resolutions": [
            ("hypothesis_accurate", "BOOLEAN"),
            ("organization_id", "INTEGER"),
        ],
        "incidents": [
            ("organization_id", "INTEGER"),
            ("assigned_to_user_id", "VARCHAR(128)"),
            ("assigned_to_email", "VARCHAR(200)"),
        ],
        "agent_activity_events": [
            ("organization_id", "INTEGER"),
        ],
        "agent_orchestration_runs": [
            ("organization_id", "INTEGER"),
            ("task_id", "VARCHAR(128)"),
            ("error_summary", "TEXT"),
            ("queued_at", "DATETIME"),
            ("started_at", "DATETIME"),
        ],
        "monitoring_configs": [
            ("organization_id", "INTEGER"),
        ],
        "telemetry_events": [
            ("organization_id", "INTEGER"),
        ],
        "detected_anomalies": [
            ("organization_id", "INTEGER"),
        ],
    }

    migrations["investigations"].append(("organization_id", "INTEGER"))

    for table_name, columns in migrations.items():
        if not inspector.has_table(table_name):
            continue
        existing = {col["name"] for col in inspector.get_columns(table_name)}
        for col_name, col_ddl in columns:
            if col_name not in existing:
                db.session.execute(
                    text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_ddl}")
                )
        db.session.commit()

    if dialect == "sqlite":
        # Recover if a previous reload interrupted mid-migration
        if inspector.has_table("agent_orchestration_runs_legacy"):
            legacy_rows = db.session.execute(
                text("SELECT * FROM agent_orchestration_runs_legacy")
            ).mappings().all()
            if inspector.has_table("agent_orchestration_runs"):
                db.session.execute(text("DROP TABLE agent_orchestration_runs_legacy"))
                db.session.commit()
            else:
                from app.models.orchestration import AgentOrchestrationRun

                db.session.execute(
                    text("CREATE TEMP TABLE _orch_backup AS SELECT * FROM agent_orchestration_runs_legacy")
                )
                db.session.execute(text("DROP TABLE agent_orchestration_runs_legacy"))
                db.session.commit()
                AgentOrchestrationRun.__table__.create(db.engine)
                if legacy_rows:
                    cols = [c for c in legacy_rows[0].keys()]
                    cols_csv = ", ".join(cols)
                    db.session.execute(
                        text(
                            f"INSERT INTO agent_orchestration_runs ({cols_csv}) "
                            f"SELECT {cols_csv} FROM _orch_backup"
                        )
                    )
                db.session.execute(text("DROP TABLE _orch_backup"))
                db.session.commit()
            inspector = inspect(db.engine)

        if inspector.has_table("agent_orchestration_runs"):
            row = db.session.execute(
                text(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name='agent_orchestration_runs'"
                )
            ).fetchone()
            table_sql = row[0] if row and row[0] else ""
            if "'queued'" not in table_sql:
                from app.models.orchestration import AgentOrchestrationRun

                existing_cols = [
                    col["name"]
                    for col in inspector.get_columns("agent_orchestration_runs")
                ]
                cols_csv = ", ".join(existing_cols)
                db.session.execute(
                    text(
                        f"CREATE TEMP TABLE _orch_upgrade_backup AS "
                        f"SELECT {cols_csv} FROM agent_orchestration_runs"
                    )
                )
                db.session.execute(text("DROP TABLE agent_orchestration_runs"))
                db.session.commit()
                AgentOrchestrationRun.__table__.create(db.engine)
                db.session.execute(
                    text(
                        f"INSERT INTO agent_orchestration_runs ({cols_csv}) "
                        f"SELECT {cols_csv} FROM _orch_upgrade_backup"
                    )
                )
                db.session.execute(text("DROP TABLE _orch_upgrade_backup"))
                db.session.commit()
