"""Real process boundary; only an explicit test database/schema is accepted."""
import asyncio
import json
import os
import sys

from app.core.config import Settings
from app.core.db import Database, assert_test_database


async def main():
    from app.jobs.service import JobService
    url = os.environ['CLIPPER_TEST_DB_URL']
    assert_test_database(url)
    assert sys.argv[1].startswith('test_')
    db = Database(url, sys.argv[1])
    cfg = Settings(_env_file=None, DATABASE_URL=url, SESSION_SECRET='process-test-at-least32-characters',
                   CLOUD_ENABLED=True)
    lease = await JobService(db, cfg).claim(sys.argv[2])
    print(json.dumps({'job_id': str(lease.job_id) if lease else None}), flush=True)
    if len(sys.argv) > 3 and sys.argv[3] == 'crash':
        os._exit(7)
    if len(sys.argv) > 3 and sys.argv[3] == 'crash-dispatch':
        from app.jobs.worker import CallContext
        async def interrupted(key):
            os._exit(7)
        await CallContext(JobService(db, cfg), lease).external('submission', 'd'*64, interrupted)
    await db.close()


asyncio.run(main())
