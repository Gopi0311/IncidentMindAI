"""Local development entry point for the IncidentMind AI Flask server."""

import os
from pathlib import Path

from app import create_app

app = create_app()

if __name__ == "__main__":
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "0").strip().lower() in {"1", "true", "yes"}
    env_file = Path(__file__).resolve().parent / ".env"
    extra_files = [str(env_file)] if debug and env_file.is_file() else None
    # Disable Flask's parent-directory .env discovery; app/config.py loads backend/.env explicitly.
    app.run(
        host=host,
        port=port,
        debug=debug,
        load_dotenv=False,
        extra_files=extra_files,
    )
