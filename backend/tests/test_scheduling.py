from datetime import UTC, datetime

from app.db import connection, timestamp
from app.scheduling import next_daily_run
from app.worker import claim_job, schedule_due


def test_next_run_crosses_utc_date():
    now = datetime(2026, 11, 30, 20, 0, tzinfo=UTC)
    assert next_daily_run("08:00", "Asia/Kolkata", now) == datetime(2026, 12, 1, 2, 30, tzinfo=UTC)


def test_dst_spring_gap_moves_to_first_valid_minute():
    now = datetime(2026, 3, 8, 8, 0, tzinfo=UTC)
    assert next_daily_run("02:30", "America/Los_Angeles", now) == datetime(2026, 3, 8, 10, 0, tzinfo=UTC)


def test_dst_fall_fold_occurs_only_once():
    now = datetime(2026, 11, 1, 8, 45, tzinfo=UTC)
    # First 01:30 already passed; second 01:30 is not another daily occurrence.
    assert next_daily_run("01:30", "America/Los_Angeles", now) == datetime(2026, 11, 2, 9, 30, tzinfo=UTC)


def test_scheduler_is_idempotent_and_does_not_backfill_bursts(client, briefing, settings):
    now = datetime(2026, 12, 1, 17, 0, tzinfo=UTC)
    with connection(settings) as db:
        db.execute("UPDATE briefings SET next_run_at=? WHERE id=?", ("2026-11-28T16:00:00.000000+00:00", briefing["id"]))
    assert schedule_due(settings, now) == 1
    assert schedule_due(settings, now) == 0
    with connection(settings) as db:
        rows = db.execute("SELECT * FROM episodes").fetchall()
        updated = db.execute("SELECT next_run_at FROM briefings").fetchone()[0]
    assert len(rows) == 1
    assert rows[0]["scheduled_for"] == "2026-11-28T16:00:00.000000+00:00"
    assert updated > timestamp(now)


def test_paused_or_deleted_briefings_are_not_scheduled(client, briefing, settings):
    with connection(settings) as db:
        db.execute("UPDATE briefings SET is_active=0,next_run_at='2000-01-01T00:00:00.000000+00:00'")
    assert schedule_due(settings) == 0


def test_atomic_claim_lease_expiration_and_exhaustion(client, briefing, settings):
    episode = client.post(f"/api/briefings/{briefing['id']}/run").json()
    first = claim_job(settings)
    assert first["id"] == episode["id"] and first["attempts"] == 1
    assert claim_job(settings) is None
    with connection(settings) as db:
        db.execute("UPDATE episodes SET lease_until='2000-01-01T00:00:00.000000+00:00'")
    second = claim_job(settings)
    assert second["attempts"] == 2 and second["lease_token"] != first["lease_token"]
    with connection(settings) as db:
        db.execute("UPDATE episodes SET lease_until='2000-01-01T00:00:00.000000+00:00',attempts=?", (settings.max_job_attempts,))
    assert claim_job(settings) is None
    assert client.get(f"/api/episodes/{episode['id']}").json()["status"] == "failed"
