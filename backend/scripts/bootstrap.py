"""Initialize only this application's schema and its local owner account."""
import asyncio

from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.core.config import ROOT, get_settings
from app.core.db import Database
from app.core.security import hash_password
from app.models import User


async def ensure_admin(database: Database, username: str, password: str) -> bool:
    if not 12 <= len(password) <= 256:
        raise ValueError("Bootstrap password must contain 12 to 256 characters")
    async with database.session() as db:
        existing = await db.scalar(select(User).where(User.username == username))
        if existing is not None:
            return False
        db.add(User(username=username, password_hash=hash_password(password)))
    return True


async def initialize_owner():
    cfg = get_settings()
    cfg.validate_runtime()
    db = Database(cfg.database_url)
    try:
        created = await ensure_admin(db, cfg.bootstrap_admin_username, cfg.bootstrap_admin_password.get_secret_value())
        print("Owner account created; password stays in local .env." if created else "Existing account preserved.")
    finally:
        await db.close()


def main():
    config = Config(str(ROOT / "backend/alembic.ini"))
    command.upgrade(config, "head")
    asyncio.run(initialize_owner())


if __name__ == "__main__":
    main()
