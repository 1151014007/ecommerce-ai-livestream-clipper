from app.contracts import Actor
from tests.test_job_usage import prepared


async def test_events_resume_from_sequence_and_hide_checkpoint_payload(db, settings, user, authorized, tmp_path):
    svc, quote, _ = await prepared(db, settings, user, authorized, tmp_path)
    actor = Actor(user.id)
    job = await svc.submit(actor, quote['id'], 'events-test')
    lease = await svc.claim('event-worker')
    await svc.finish(lease, 'succeeded')
    all_events = await svc.events(actor, job['id'], 0)
    assert [e['seq'] for e in all_events] == [1, 2, 3]
    resumed = await svc.events(actor, job['id'], 1)
    assert [e['seq'] for e in resumed] == [2, 3]
    assert 'response' not in str(resumed) and 'storage_key' not in str(resumed)
    response = await authorized.get(f'/api/v1/jobs/{job["id"]}/events', headers={'Last-Event-ID':'2'})
    assert response.status_code == 200 and 'id: 3' in response.text and 'id: 2' not in response.text
