import sys
from types import ModuleType

import pytest

from app.db import connection
from app.worker import claim_delivery, claim_job, process_delivery, process_job


@pytest.mark.asyncio
async def test_email_failure_keeps_completed_audio_and_only_retries_delivery(client, briefing, settings, monkeypatch):
    episode = client.post(f"/api/briefings/{briefing['id']}/run").json()
    fake = ModuleType("app.pipeline")
    calls = []

    async def generate(topic, voice, episode_id, config, on_stage=None):
        on_stage("writing")
        calls.append("generate")
        return {"title": "Generated", "script": "Script", "sources": [], "audio_path": str(settings.audio_dir + "/test.wav"), "duration_seconds": 300, "is_demo": False}

    async def email(*args):
        calls.append("email")
        raise RuntimeError("Provider unavailable")

    fake.generate_episode, fake.send_episode_email = generate, email
    monkeypatch.setitem(sys.modules, "app.pipeline", fake)
    await process_job(settings, claim_job(settings))
    await process_delivery(settings, claim_delivery(settings))
    result = client.get(f"/api/episodes/{episode['id']}").json()
    assert result["status"] == "ready" and result["delivery_status"] == "failed"
    assert result["audio_url"]
    assert claim_job(settings) is None
    assert claim_delivery(settings) is None  # respects email backoff
    assert calls == ["generate", "email"]


@pytest.mark.asyncio
async def test_stale_worker_cannot_overwrite_a_reclaimed_job(client, briefing, settings, monkeypatch):
    client.post(f"/api/briefings/{briefing['id']}/run")
    first = claim_job(settings)
    with connection(settings) as db:
        db.execute("UPDATE episodes SET lease_until='2000-01-01T00:00:00.000000+00:00'")
    second = claim_job(settings)
    fake = ModuleType("app.pipeline")

    async def generate(*args, **kwargs):
        return {"title": "Stale", "script": "Stale", "sources": [], "audio_path": "x", "duration_seconds": 300, "is_demo": True}

    fake.generate_episode = generate
    monkeypatch.setitem(sys.modules, "app.pipeline", fake)
    await process_job(settings, first)
    with connection(settings) as db:
        row = db.execute("SELECT * FROM episodes").fetchone()
    assert row["lease_token"] == second["lease_token"]
    assert row["status"] == "researching"


@pytest.mark.asyncio
async def test_nonretryable_failure_is_visible_and_manual_retry_resets_budget(client, briefing, settings, monkeypatch):
    episode = client.post(f"/api/briefings/{briefing['id']}/run").json()
    fake = ModuleType("app.pipeline")

    class PipelineError(Exception):
        retryable = False

    async def generate(*args, **kwargs):
        raise PipelineError("GNANI_API_KEY is required")

    fake.generate_episode = generate
    monkeypatch.setitem(sys.modules, "app.pipeline", fake)
    await process_job(settings, claim_job(settings))
    result = client.get(f"/api/episodes/{episode['id']}").json()
    assert result["status"] == "failed" and "GNANI_API_KEY" in result["error"]
    assert client.post(f"/api/episodes/{episode['id']}/retry").status_code == 202
    assert claim_job(settings)["attempts"] == 1


@pytest.mark.asyncio
async def test_deleted_briefing_revokes_claim_and_does_not_call_provider(client, briefing, settings, monkeypatch):
    client.post(f"/api/briefings/{briefing['id']}/run")
    claimed = claim_job(settings)
    fake = ModuleType("app.pipeline")

    async def generate(*args, **kwargs):
        pytest.fail("Deleted briefing must not generate audio")

    fake.generate_episode = generate
    monkeypatch.setitem(sys.modules, "app.pipeline", fake)
    client.delete(f"/api/briefings/{briefing['id']}")
    assert claim_job(settings) is None
    await process_job(settings, claimed)


@pytest.mark.asyncio
async def test_deletion_during_generation_cannot_publish_result(client, briefing, settings, monkeypatch):
    episode = client.post(f"/api/briefings/{briefing['id']}/run").json()
    fake = ModuleType("app.pipeline")

    async def generate(*args, **kwargs):
        client.delete(f"/api/briefings/{briefing['id']}")
        return {"title": "Generated after deletion", "script": "Should remain hidden", "sources": [],
                "audio_path": "x", "duration_seconds": 300, "is_demo": False}

    fake.generate_episode = generate
    monkeypatch.setitem(sys.modules, "app.pipeline", fake)
    await process_job(settings, claim_job(settings))
    assert client.get(f"/api/episodes/{episode['id']}").status_code == 404
    assert claim_delivery(settings) is None
    with connection(settings) as db:
        row = db.execute("SELECT * FROM episodes").fetchone()
    assert row["status"] == "failed" and row["audio_path"] is None


@pytest.mark.asyncio
async def test_deleted_briefing_revokes_claimed_email_delivery(client, briefing, settings, monkeypatch):
    episode = client.post(f"/api/briefings/{briefing['id']}/run").json()
    with connection(settings) as db:
        db.execute("UPDATE episodes SET status='ready',is_demo=0 WHERE id=?", (episode["id"],))
    delivery = claim_delivery(settings)
    fake = ModuleType("app.pipeline")

    async def send(*args, **kwargs):
        pytest.fail("Deleted briefing must not send email")

    fake.send_episode_email = send
    monkeypatch.setitem(sys.modules, "app.pipeline", fake)
    client.delete(f"/api/briefings/{briefing['id']}")
    assert claim_delivery(settings) is None
    await process_delivery(settings, delivery)
