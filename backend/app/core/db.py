import re
from contextlib import asynccontextmanager

from sqlalchemy import MetaData, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    metadata = MetaData(schema="clipper")


def assert_test_database(url: str):
    try:
        parsed = make_url(url)
    except Exception:
        raise ValueError('Tests require an explicit PostgreSQL database ending in _test') from None
    if not parsed.drivername.startswith("postgresql") or not (parsed.database or "").endswith("_test"):
        raise ValueError("Tests require an explicit PostgreSQL database ending in _test")


class Database:
    def __init__(self, url: str, schema: str = "clipper"):
        # API, scripts and worker subprocesses must register the same FK targets.
        import app.models  # noqa: F401

        if not re.fullmatch(r"[a-z][a-z0-9_]{0,62}", schema):
            raise ValueError("Invalid database schema")
        self.schema = schema
        self.engine = create_async_engine(
            url, pool_pre_ping=True, hide_parameters=True,
            execution_options={"schema_translate_map": {"clipper": schema}},
        )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    @asynccontextmanager
    async def session(self):
        async with self.sessions() as session:
            try:
                yield session
                await session.commit()
            except BaseException:
                await session.rollback()
                raise

    async def ready(self) -> bool:
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def close(self):
        await self.engine.dispose()
