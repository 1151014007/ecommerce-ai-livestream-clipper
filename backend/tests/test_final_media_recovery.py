import json
from uuid import UUID

import pytest

from app.contracts import Actor
from app.features.transcripts.schemas import ManualTranscript
from app.features.transcripts.service import TranscriptService
from app.jobs.handlers.asr import ASRHandler
from app.jobs.service import JobService
from app.jobs.worker import Worker
from tests.test_transcript_timeline import ready


async def test_late_paid_asr_is_a_readable_historical_branch_and_numbers_remain_unique(db, settings, user, authorized):
    item = await ready(authorized, settings)
    actor, sid = Actor(user.id), UUID(item['id'])
    transcripts, jobs = TranscriptService(db, settings), JobService(db, settings)
    quote = await transcripts.plan(actor, sid)
    job = await jobs.submit(actor, quote['id'], 'late-asr')
    manual = None

    class Provider:
        count = 0

        async def transcribe(self, *args):
            nonlocal manual
            self.count += 1
            manual = await transcripts.manual(actor, sid, ManualTranscript(expected_revision_id=None,
                segments=[{'id': 'human', 'start_ms': 0, 'end_ms': 1500, 'text': '人工当前稿'}]))
            return {'output': {'text': '模型返回的讲解', 'sentence': {'sentence_end': True,
                'words': [{'begin_time': 100, 'end_time': 1500, 'text': '模型返回的讲解'}]}}}

    provider = Provider()
    await Worker(jobs, {'transcribe': ASRHandler(db, settings, provider)}).run_once(UUID(job['id']))
    final = await jobs.get(actor, job['id'])
    assert final['state'] == 'succeeded', final
    assert final['result']['published_current'] is False
    historical = await transcripts.get(actor, sid, UUID(final['result']['transcript_revision_id']))
    assert historical['segments'][0]['text'] == '模型返回的讲解'
    assert historical['parent_id'] is None
    assert (await transcripts.get(actor, sid))['id'] == manual['id']
    edited = await transcripts.manual(actor, sid, ManualTranscript(expected_revision_id=UUID(manual['id']),
        segments=[{'id': 'human', 'start_ms': 0, 'end_ms': 1500, 'text': '人工再次校对'}]))
    assert edited['number'] > historical['number'] > manual['number']
    assert provider.count == 1


async def test_reused_analysis_keeps_rejected_proposals_and_operator_controls(db, settings, user, authorized):
    from app.features.analysis.service import AnalysisService
    from app.features.analysis.review import ReviewService, ReviewDecision
    from app.jobs.handlers.analysis import AnalysisHandler
    from tests.test_candidate_grounding import candidate

    item = await ready(authorized, settings)
    actor, sid = Actor(user.id), UUID(item['id'])
    await authorized.put(f'/api/v1/sources/{sid}/transcript', json={'expected_revision_id': None,
        'segments': [{'id': 'camera', 'start_ms': 0, 'end_ms': 1500, 'text': '看看这个相机。'}]})
    analyses, jobs = AnalysisService(db, settings), JobService(db, settings)

    class Provider:
        count = 0

        async def analyze(self, *args):
            self.count += 1
            return {'choices': [{'message': {'content': json.dumps({'candidates': [candidate(
                segment_ids=['camera'], title='无证据标题', evidence_quotes=[])]}, ensure_ascii=False)}}]}

    provider = Provider()
    for index in range(2):
        quote = await analyses.plan(actor, sid)
        assert quote['requests'] == (1 if index == 0 else 0)
        job = await jobs.submit(actor, quote['id'], 'reuse-' + str(index))
        await Worker(jobs, {'analyze': AnalysisHandler(db, settings, provider)}).run_once(UUID(job['id']))
    final = await jobs.get(actor, job['id'])
    run_id = UUID(final['result']['analysis_run_id'])
    review = ReviewService(db, settings)
    proposals = await review.proposals(actor, run_id)
    assert len(proposals['items']) == 1
    accepted = await review.decide(actor, run_id, ReviewDecision(proposal_id='0:0', expected_revision=0,
        decision='accept', title='看看这个相机', product_id=None))
    assert accepted['state'] == 'reviewed' and provider.count == 1


def test_missing_media_backup_fails_before_any_database_side_effect(tmp_path, monkeypatch):
    from scripts import backup
    called = []
    monkeypatch.setattr(backup, 'check_container', lambda *args: called.append(args))
    monkeypatch.setattr(backup, 'database_command', lambda *args, **kwargs: called.append(args))
    target = tmp_path / 'snapshot'
    with pytest.raises(ValueError, match='[Mm]edia'):
        backup.create_snapshot(target, 'live-clipper-release-db-1', tmp_path / 'typo')
    assert not called and not target.exists()


def test_snapshot_requires_explicit_media_evidence_even_if_database_is_valid(tmp_path):
    from scripts.backup import snapshot_manifest, verify_snapshot
    (tmp_path / 'database.dump').write_bytes(b'fixture')
    snapshot_manifest(tmp_path, 'live-clipper-release-db-1', 'live_clipper')
    with pytest.raises(ValueError, match='[Mm]edia'):
        verify_snapshot(tmp_path)
    (tmp_path / 'media').mkdir()
    snapshot_manifest(tmp_path, 'live-clipper-release-db-1', 'live_clipper')
    assert verify_snapshot(tmp_path)['media']['file_count'] == 0


async def test_interrupted_upload_pins_original_fingerprint_and_resumes_same_parts(authorized):
    from tests.test_sources import source
    item = await source(authorized)
    endpoint = f'/api/v1/sources/{item["id"]}/uploads'
    body = {'expected_revision': 0, 'sha256': 'a' * 64, 'size_bytes': 123}
    first = await authorized.post(endpoint, json=body)
    assert first.status_code == 201
    recovered = (await authorized.get('/api/v1/sources/' + item['id'])).json()
    assert recovered['sha256'] == body['sha256'] and recovered['size_bytes'] == 123
    assert (await authorized.post(endpoint, json=body)).json()['id'] == first.json()['id']
    assert (await authorized.post(endpoint, json={**body, 'sha256': 'b' * 64})).status_code == 409
