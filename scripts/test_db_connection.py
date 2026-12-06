"""Read-only database connectivity test script for Neon PostgreSQL / SQLite.

Uses the single Settings.database_url and app.database.connection configuration.
Does NOT run migrations or modify database schemas.
"""

import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.database.connection import SessionLocal, check_database_connection  # noqa: E402


def _mask_url(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    if parsed.password:
        return raw_url.replace(f":{parsed.password}@", ":[REDACTED]@")
    return raw_url


def main() -> int:
    settings = get_settings()
    print(f"Testing database connection: {_mask_url(settings.database_url)}")

    db = SessionLocal()
    try:
        info = check_database_connection(db=db)
        print(f"Status: CONNECTED | Dialect: {info['dialect']} | Latency: {info['latency_ms']} ms")
        if info["dialect"] == "postgresql":
            version = db.execute(text("SELECT version()")).scalar()
            print(f"Server version: {version}")
        return 0
    except Exception as exc:
        print(f"Status: FAILED | Error: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
