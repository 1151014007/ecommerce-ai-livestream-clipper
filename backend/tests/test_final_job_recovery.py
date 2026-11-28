from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from app.contracts import Actor, DomainError
from app.features.transcripts.service import TranscriptService
from app.jobs.handlers.asr import ASRHandler
from app.jobs.service import Command, JobService
from app.jobs.worker import CallContext, Worker
from tests.test_transcript_timeline import ready


async def test_preconfirmed_duplicate_unknown_job_stops_without_reclaim_or_extra_hold(db, settings, user, authorized):
    item = await ready(authorized, settings)
    actor, sid = Actor(user.id), UUID(item['id'])
    svc, transcripts = JobService(db, settings), TranscriptService(db, settings)
    first_quote, second_quote = await transcripts.plan(actor, sid), await transcripts.plan(actor, sid)
    first = await svc.submit(actor, first_quote['id'], 'first-unknown')
    second = await svc.submit(actor, second_quote['id'], 'second-blocked')

    class Provider:
        count = 0

        async def transcribe(self, *args):
            self.count += 1
            raise TimeoutError('ambiguous response')

    provider = Provider()
    worker = Worker(svc, {'transcribe': ASRHandler(db, settings, provider)})
    await worker.run_once(UUID(first['id']))
    await worker.run_once(UUID(second['id']))
    assert (await svc.get(actor, second['id']))['state'] == 'needs_check'
    assert await svc.claim('must-not-reclaim') is None
    assert provider.count == 1
    usage = await svc.usage(actor)
    assert usage['held_credits'] == '100' and usage['spent_credits'] == '0'


@pytest.mark.parametrize('decision,spent', [('not_charged', '0'), ('charged_no_result', '100')])
async def test_unknown_reconciliation_is_owned_audited_idempotent_and_requires_new_quote(db, settings, user, authorized, decision, spent):
    item = await ready(authorized, settings)
    actor, sid = Actor(user.id), UUID(item['id'])
    svc, transcripts = JobService(db, settings), TranscriptService(db, settings)
    quote = await transcripts.plan(actor, sid)
    job = await svc.submit(actor, quote['id'], 'reconcile-me')
    lease = await svc.claim('first')

    async def unknown(key):
        raise TimeoutError('provider may have accepted')

    from sqlalchemy import select
    from app.features.sources.models import AudioChunk
    from app.jobs.service import digest
    async with db.session() as session:
        chunk = await session.scalar(select(AudioChunk).where(AudioChunk.source_id == sid))
    with pytest.raises(DomainError):
        await CallContext(svc, lease).external('asr:' + str(chunk.id), digest({'audio': chunk.sha256, 'model': settings.asr_model}), unknown)
    with pytest.raises(DomainError) as blocked:
        await transcripts.plan(actor, sid)
    assert blocked.value.code == 'provider_result_unknown'
    calls = await authorized.get('/api/v1/jobs/' + job['id'] + '/calls')
    assert calls.status_code == 200
    step_id = calls.json()['items'][0]['step_id']
    body = {'decision': decision, 'note': '已在供应商控制台核对该请求和账单', 'confirmed': True}
    endpoint = '/api/v1/jobs/' + job['id'] + '/calls/' + step_id + '/reconcile'
    assert (await authorized.post(endpoint, json={**body, 'confirmed': False})).status_code == 422
    with pytest.raises(DomainError) as error:
        await svc.reconcile(Actor(uuid4()), UUID(job['id']), UUID(step_id), decision, body['note'])
    assert error.value.status == 404
    for _ in range(2):
        response = await authorized.post(endpoint, json=body)
        assert response.status_code == 200, response.text
    opposite = 'not_charged' if decision != 'not_charged' else 'charged_no_result'
    assert (await authorized.post(endpoint, json={**body, 'decision': opposite})).status_code == 409
    usage = await svc.usage(actor)
    assert usage['held_credits'] == '0' and usage['spent_credits'] == spent
    events = await svc.events(actor, job['id'], 0)
    audits = [e for e in events if e['event'] == 'usage_reconciled']
    assert len(audits) == 1 and audits[0]['data']['decision'] == decision
    assert audits[0]['data']['actor_id'] == str(user.id)
    assert await svc.claim('no-auto-retry') is None
    assert (await authorized.post('/api/v1/jobs/' + job['id'] + '/resume', json={})).status_code == 409
    fresh = await transcripts.plan(actor, sid)
    assert fresh['id'] != quote['id']


async def test_worker_configuration_drift_blocks_fresh_dispatch_but_allows_saved_response(db, settings, user, authorized):
    item = await ready(authorized, settings)
    actor, sid = Actor(user.id), UUID(item['id'])
    svc = JobService(db, settings)
    quote = await svc.quote(actor, Command('transcribe', sid, UUID(item['revision_id']), {}, 2))
    await svc.submit(actor, quote['id'], 'drift')
    lease = await svc.claim('original')
    sent = []

    async def provider(key):
        sent.append(key)
        return {'text': '已保存的响应'}

    await CallContext(svc, lease).external('first', 'a' * 64, provider)
    changed = JobService(db, settings.model_copy(update={'asr_model': 'another-model'}))
    assert await CallContext(changed, lease).external('first', 'a' * 64, provider) == {'text': '已保存的响应'}
    with pytest.raises(DomainError) as error:
        await CallContext(changed, lease).external('second', 'b' * 64, provider)
    assert error.value.code == 'worker_config_changed' and len(sent) == 1


async def test_bulk_gate_uses_same_boundary_in_quote_submission_and_fresh_dispatch(db, settings, user, authorized):
    item = await ready(authorized, settings)
    actor, sid = Actor(user.id), UUID(item['id'])
    settings.cloud_daily_limit_credits = settings.cloud_max_reserved_credits_per_run = Decimal(1000)
    svc = JobService(db, settings)
    command = Command('transcribe', sid, UUID(item['revision_id']), {}, 3)
    quote = await svc.quote(actor, command)
    assert quote['bulk_required'] is True and quote['small_sample_max_requests'] == 2
    with pytest.raises(DomainError) as error:
        await svc.submit(actor, quote['id'], 'bulk-off')
    assert error.value.code == 'cloud_bulk_disabled'
    settings.cloud_bulk_enabled = True
    job = await svc.submit(actor, quote['id'], 'bulk-on')
    lease = await svc.claim('worker')
    settings.cloud_bulk_enabled = False
    with pytest.raises(DomainError) as error:
        await svc.prepare_external(lease, 'first', 'a' * 64)
    assert error.value.code == 'cloud_bulk_disabled'
    assert (await svc.get(actor, job['id']))['state'] == 'running'
    assert (await svc.get(actor, job['id']))['result'] == {}


async def test_analysis_reconciliation_updates_the_linked_run_not_only_the_job(db, settings, user, authorized):
    from app.features.analysis.service import AnalysisService
    from app.jobs.handlers.analysis import AnalysisHandler
    item = await ready(authorized, settings)
    actor, sid = Actor(user.id), UUID(item['id'])
    await authorized.put(f'/api/v1/sources/{sid}/transcript', json={'expected_revision_id': None,
        'segments': [{'id': 'one', 'start_ms': 0, 'end_ms': 1500, 'text': '商品实拍讲解'}]})
    analyses, jobs = AnalysisService(db, settings), JobService(db, settings)
    quote = await analyses.plan(actor, sid)
    job = await jobs.submit(actor, quote['id'], 'unknown-analysis')
    class Provider:
        async def analyze(self, *args):
            raise TimeoutError('unknown')
    await Worker(jobs, {'analyze': AnalysisHandler(db, settings, Provider())}).run_once(UUID(job['id']))
    current = await jobs.get(actor, job['id'])
    call = (await jobs.calls(actor, UUID(job['id'])))['items'][0]
    await jobs.reconcile(actor, UUID(job['id']), UUID(call['step_id']), 'not_charged', '已经核对供应商请求记录确认没有扣费')
    run = await analyses.get(actor, UUID(current['result']['analysis_run_id']))
    assert run['state'] == 'failed'
