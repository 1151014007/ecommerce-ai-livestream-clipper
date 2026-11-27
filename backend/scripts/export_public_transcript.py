"""Explicit read-only export of the licensed case; no provider or job execution."""
import asyncio
import json
from uuid import UUID
from sqlalchemy import select
from app.contracts import Actor
from app.core.config import ROOT, get_settings
from app.core.db import Database
from app.models import User
from app.features.transcripts.service import TranscriptService

async def main():
    cfg = get_settings()
    db = Database(cfg.database_url)
    try:
        case = json.loads((ROOT / '.local/cloud-case/case.json').read_text(encoding='utf-8'))
        async with db.session() as session:
            user = await session.scalar(select(User).where(User.username == cfg.bootstrap_admin_username))
        doc = await TranscriptService(db, cfg).get(Actor(user.id), UUID(case['source_id']))
        data = {'source': 'https://commons.wikimedia.org/wiki/File:SJ4000_unboxing.webm',
                'license': 'CC BY 3.0', 'author': 'Devidutta sahoo', 'original_interval_ms': [15000,90000],
                'segments': [{k: s[k] for k in ('id','start_ms','end_ms','text','timing_source','words')} for s in doc['segments']]}
        path = ROOT / 'docs/fixtures/public-transcript.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        print(f'Exported {len(data["segments"])} public segments; no provider calls')
    finally:
        await db.close()

if __name__ == '__main__':
    asyncio.run(main())
