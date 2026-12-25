"""Trial deployment launcher.

- Uses a dedicated MySQL database (default: ai_assistant_trial) so testers
  never see the local development conversations/memories.
- Applies Alembic migrations, then starts uvicorn on 127.0.0.1:8000.
- Forces demo-safe settings: production env, no debug, MCP off, memory
  extraction off (it makes extra LLM calls and is shared across testers).

Secrets stay in backend/.env; this script never prints them.
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

DEPLOY_DIR = Path(__file__).resolve().parent
ROOT = DEPLOY_DIR.parent
BACKEND = ROOT / "backend"

sys.path.insert(0, str(BACKEND))
os.chdir(BACKEND)

TRIAL_DB = os.environ.get("TRIAL_DB_NAME", "ai_assistant_trial")
TRIAL_UPLOAD_DIR = DEPLOY_DIR / "data" / "uploads"


async def ensure_database(server_url, db_name: str) -> None:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(server_url, isolation_level="AUTOCOMMIT")
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text(
                    f"CREATE DATABASE IF NOT EXISTS `{db_name}` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
                )
            )
    finally:
        await engine.dispose()


def main() -> None:
    from sqlalchemy.engine import make_url

    from app.core.config import get_settings

    base = get_settings()
    url = make_url(base.database_url)
    trial_url = url.set(database=TRIAL_DB)
    server_url = url.set(database="mysql")

    asyncio.run(ensure_database(server_url, TRIAL_DB))

    # Keep trial uploads out of the development upload directory.
    TRIAL_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    # Environment variables take precedence over backend/.env.
    os.environ["DATABASE_URL"] = trial_url.render_as_string(hide_password=False)
    os.environ["UPLOAD_DIR"] = str(TRIAL_UPLOAD_DIR)
    os.environ["APP_ENV"] = "production"
    os.environ["DEBUG"] = "false"
    os.environ["LOG_LEVEL"] = "INFO"
    os.environ["MCP_ENABLED"] = "false"
    os.environ["MEMORY_EXTRACTION_ENABLED"] = "false"
    # Never point the trial process at the integration-test database.
    os.environ["TEST_DATABASE_URL"] = ""

    get_settings.cache_clear()

    from alembic import command
    from alembic.config import Config

    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")

    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        log_level="info",
        proxy_headers=True,
        forwarded_allow_ips="127.0.0.1",
    )


if __name__ == "__main__":
    main()
