import argparse
import asyncio
from uuid import UUID

from app.core.config import get_settings
from app.core.db import Database
from app.jobs.load import load_handlers
from app.jobs.service import JobService
from app.jobs.worker import Worker


async def main(args):
    cfg = get_settings()
    cfg.validate_runtime()
    db = Database(cfg.database_url)
    try:
        worker = Worker(JobService(db, cfg), load_handlers(db, cfg))
        while True:
            worked = await worker.run_once(args.job)
            if args.once:
                return
            if not worked:
                await asyncio.sleep(1)
    finally:
        await db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--job", type=UUID)
    asyncio.run(main(parser.parse_args()))
