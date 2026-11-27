"""Serve a disposable schema on an explicit *_test database. Never calls providers."""

import asyncio
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy.schema import CreateSchema, DropSchema
import uvicorn

from app.core.config import ROOT, get_settings
from app.core.db import Base, Database, assert_test_database
from app.main import create_app
from scripts.bootstrap import ensure_admin
from app.jobs.service import JobService
from app.jobs.worker import Worker
from app.jobs.load import load_handlers


async def main():
    original = get_settings()
    assert_test_database(original.test_database_url)
    schema = "test_e2e_" + uuid4().hex
    db = Database(original.test_database_url, schema)
    cfg = original.model_copy(
        update={
            "database_url": original.test_database_url,
            "session_secret": SecretStr("isolated-e2e-session-secret-at-least32"),
            "cloud_enabled": False,
            "cloud_daily_limit_credits": 0,
            "cloud_max_reserved_credits_per_run": 0,
            "dashscope_api_key": SecretStr(""),
            "tos_access_key": SecretStr(""),
            "tos_secret_key": SecretStr(""),
            "media_root": ROOT / ".local/e2e" / schema,
        }
    )
    try:
        async with db.engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.run_sync(Base.metadata.create_all)
        await ensure_admin(db, "clipper-e2e", "isolated-e2e-password")
        server = uvicorn.Server(
            uvicorn.Config(create_app(cfg, db), host="127.0.0.1", port=18004, log_level="warning")
        )
        stop_path = ROOT / ".local/e2e/stop"
        stop_path.parent.mkdir(parents=True, exist_ok=True)
        stop_path.unlink(missing_ok=True)

        async def watch_stop():
            while not stop_path.exists():
                await asyncio.sleep(0.5)
            server.should_exit = True

        watcher = asyncio.create_task(watch_stop())
        stopping = asyncio.Event()

        async def work():
            worker = Worker(JobService(db, cfg), load_handlers(db, cfg), "isolated-browser-worker")
            while not stopping.is_set():
                if not await worker.run_once():
                    await asyncio.sleep(0.2)

        worker_task = asyncio.create_task(work())
        try:
            await server.serve()
        finally:
            watcher.cancel()
            stopping.set()
            await worker_task
    finally:
        assert db.schema.startswith("test_e2e_")
        async with db.engine.begin() as connection:
            await connection.execute(DropSchema(db.schema, cascade=True))
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
