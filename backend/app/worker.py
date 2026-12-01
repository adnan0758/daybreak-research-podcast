"""Durable daily scheduler and leased background worker.

Run with `python -m app.worker`; --once schedules due work and handles one job.
Generation and email delivery have separate leases and retry budgets so an email
outage never causes another paid research/TTS run.
"""
import argparse
import asyncio
import json
import logging
import signal
from datetime import datetime, timedelta
import sys

from uuid import uuid4
import signal

import httpx

from .config import Settings, get_settings
from .db import connection, initialize, timestamp, utcnow
from .main import new_episode
from .scheduling import next_daily_run

logger = logging.getLogger("daybreak.worker")
GENERATION_STATES = ("researching", "writing", "synthesizing")


def schedule_due(settings: Settings, now: datetime | None = None) -> int:
    now = now or utcnow()
    now_text = timestamp(now)
    count = 0
    with connection(settings) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            rows = db.execute("""SELECT * FROM briefings WHERE is_active=1 AND deleted_at IS NULL
                AND next_run_at<=? ORDER BY next_run_at LIMIT 100""", (now_text,)).fetchall()
            for briefing in rows:
                # A due occurrence is recorded once even with multiple schedulers.
                exists = db.execute("SELECT id FROM episodes WHERE briefing_id=? AND scheduled_for=?",
                    (briefing["id"], briefing["next_run_at"])).fetchone()
                if not exists:
                    new_episode(db, briefing, briefing["next_run_at"], settings)
                    count += 1
                next_run = timestamp(next_daily_run(briefing["daily_time"], briefing["timezone"], now))
                db.execute("UPDATE briefings SET next_run_at=? WHERE id=?", (next_run, briefing["id"]))
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
    return count


def claim_job(settings: Settings):
    now = utcnow()
    with connection(settings) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("""UPDATE episodes SET status='failed',error='The worker stopped before this episode finished. Retry to generate it again.',
                lease_until=NULL,lease_token=NULL WHERE status IN ('researching','writing','synthesizing')
                AND lease_until<=? AND attempts>=?""", (timestamp(now), settings.max_job_attempts))
            row = db.execute("""SELECT episodes.*,briefings.topic,briefings.voice FROM episodes
                JOIN briefings ON briefings.id=episodes.briefing_id
                WHERE briefings.deleted_at IS NULL AND episodes.attempts<? AND (
                    (episodes.status='queued' AND episodes.available_at<=?) OR
                    (episodes.status IN ('researching','writing','synthesizing') AND episodes.lease_until<=?)
                ) ORDER BY episodes.created_at LIMIT 1""",
                (settings.max_job_attempts, timestamp(now), timestamp(now))).fetchone()
            if row is None:
                db.execute("COMMIT")
                return None
            lease_token = uuid4().hex
            db.execute("""UPDATE episodes SET status='researching',attempts=attempts+1,lease_until=?,lease_token=?,error=NULL
                WHERE id=?""", (timestamp(now + timedelta(seconds=settings.job_lease_seconds)), lease_token, row["id"]))
            db.execute("COMMIT")
            return {**dict(row), "attempts": row["attempts"] + 1, "lease_token": lease_token}
        except Exception:
            db.execute("ROLLBACK")
            raise


def claim_delivery(settings: Settings):
    now = utcnow()
    with connection(settings) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("""UPDATE episodes SET delivery_status='failed',delivery_error='Email delivery stopped before it finished. Retry email delivery.',
                delivery_lease_until=NULL,delivery_lease_token=NULL WHERE status='ready' AND delivery_status='pending'
                AND delivery_lease_until<=? AND delivery_attempts>=?""", (timestamp(now), settings.max_job_attempts))
            row = db.execute("""SELECT episodes.*,users.email,users.name FROM episodes JOIN users ON users.id=episodes.user_id
                JOIN briefings ON briefings.id=episodes.briefing_id
                WHERE briefings.deleted_at IS NULL AND episodes.status='ready' AND episodes.delivery_status IN ('pending','failed')
                AND episodes.delivery_attempts<? AND (episodes.delivery_available_at IS NULL OR episodes.delivery_available_at<=?)
                AND (episodes.delivery_lease_until IS NULL OR episodes.delivery_lease_until<=?)
                ORDER BY episodes.created_at LIMIT 1""", (settings.max_job_attempts, timestamp(now), timestamp(now))).fetchone()
            if row is None:
                db.execute("COMMIT")
                return None
            lease_token = uuid4().hex
            db.execute("""UPDATE episodes SET delivery_attempts=delivery_attempts+1,delivery_lease_until=?,delivery_lease_token=? WHERE id=?""",
                (timestamp(now + timedelta(seconds=settings.job_lease_seconds)), lease_token, row["id"]))
            db.execute("COMMIT")
            return {**dict(row), "delivery_attempts": row["delivery_attempts"] + 1, "delivery_lease_token": lease_token}
        except Exception:
            db.execute("ROLLBACK")
            raise


def transient(exc: Exception) -> bool:
    if hasattr(exc, "retryable"):
        return bool(exc.retryable)
    if isinstance(exc, (httpx.TimeoutException, httpx.NetworkError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code == 429 or exc.response.status_code >= 500
    return False


def safe_error(exc: Exception) -> str:
    # Provider adapters expose concise, redacted PipelineError messages.
    if type(exc).__name__ in {"PipelineError", "ConfigurationError"}:
        return str(exc)[:500]
    if isinstance(exc, httpx.HTTPError):
        return "A provider request failed. Check the configured API credentials and try again."
    return "Episode generation failed. Check the worker logs and provider configuration, then retry."


async def heartbeat(settings: Settings, episode_id: str, lease_token: str):
    while True:
        await asyncio.sleep(max(5, settings.job_lease_seconds / 3))
        with connection(settings) as db:
            db.execute("UPDATE episodes SET lease_until=? WHERE id=? AND lease_token=?", (
                timestamp(utcnow() + timedelta(seconds=settings.job_lease_seconds)), episode_id, lease_token,
            ))


async def process_job(settings: Settings, job: dict) -> None:
    from .pipeline import generate_episode

    episode_id, lease_token = job["id"], job["lease_token"]

    def on_stage(stage: str):
        if stage not in GENERATION_STATES:
            return
        with connection(settings) as db:
            cursor = db.execute("UPDATE episodes SET status=? WHERE id=? AND lease_token=?", (stage, episode_id, lease_token))
            if cursor.rowcount != 1:
                raise RuntimeError("Episode lease was lost")

    # A briefing may have been deleted after this worker claimed its job.
    with connection(settings) as db:
        owned = db.execute("""SELECT episodes.id FROM episodes JOIN briefings ON briefings.id=episodes.briefing_id
            WHERE episodes.id=? AND episodes.lease_token=? AND briefings.deleted_at IS NULL""", (episode_id, lease_token)).fetchone()
    if not owned:
        return
    pulse = asyncio.create_task(heartbeat(settings, episode_id, lease_token))
    try:
        result = await generate_episode(job["topic"], job["voice"], episode_id, settings, on_stage=on_stage)
        with connection(settings) as db:
            db.execute("""UPDATE episodes SET status='ready',title=?,script=?,sources=?,audio_path=?,duration_seconds=?,is_demo=?,
                completed_at=?,lease_until=NULL,lease_token=NULL,error=NULL,delivery_status=?,delivery_available_at=?
                WHERE id=? AND lease_token=?""", (
                result["title"], result["script"], json.dumps(result["sources"]), str(result["audio_path"]),
                result["duration_seconds"], int(result["is_demo"]), timestamp(),
                "disabled" if result["is_demo"] else "pending", timestamp(), episode_id, lease_token,
            ))
        logger.info("Episode %s generated", episode_id)
    except asyncio.CancelledError:
        # Leave the durable lease to expire; another worker safely recovers it.
        raise
    except Exception as exc:
        retry = transient(exc) and job["attempts"] < settings.max_job_attempts
        with connection(settings) as db:
            db.execute("""UPDATE episodes SET status=?,error=?,lease_until=NULL,lease_token=NULL,available_at=?
                WHERE id=? AND lease_token=?""", (
                "queued" if retry else "failed", safe_error(exc),
                timestamp(utcnow() + timedelta(seconds=min(300, 15 * 2 ** (job["attempts"] - 1)))),
                episode_id, lease_token,
            ))
        # Never log request headers, API keys, source bodies, or provider responses.
        logger.error(
    "Episode %s failed (%s); retry=%s; detail=%s",
    episode_id,
    type(exc).__name__,
    retry,
    safe_error(exc)
)
    finally:
        pulse.cancel()
        try:
            await pulse
        except asyncio.CancelledError:
            pass


async def process_delivery(settings: Settings, job: dict) -> None:
    from .pipeline import send_episode_email

    try:
        with connection(settings) as db:
            owned = db.execute("""SELECT episodes.id FROM episodes JOIN briefings ON briefings.id=episodes.briefing_id
                WHERE episodes.id=? AND episodes.delivery_lease_token=? AND briefings.deleted_at IS NULL""",
                (job["id"], job["delivery_lease_token"])).fetchone()
        if not owned:
            return
        if not job["is_demo"]:
            await send_episode_email(job["email"], job["name"], job["title"], job["id"], settings)
        with connection(settings) as db:
            db.execute("""UPDATE episodes SET delivery_status=?,delivery_error=NULL,delivery_lease_until=NULL,delivery_lease_token=NULL
                WHERE id=? AND delivery_lease_token=?""", (
                "disabled" if job["is_demo"] else "sent", job["id"], job["delivery_lease_token"],
            ))
    except Exception as exc:
        with connection(settings) as db:
            db.execute("""UPDATE episodes SET delivery_status='failed',delivery_error=?,delivery_lease_until=NULL,delivery_lease_token=NULL,
                delivery_available_at=? WHERE id=? AND delivery_lease_token=?""", (
                safe_error(exc), timestamp(utcnow() + timedelta(seconds=min(900, 60 * 2 ** (job["delivery_attempts"] - 1)))),
                job["id"], job["delivery_lease_token"],
            ))
        logger.error(
    "Email for %s failed (%s); detail=%s",
    job["id"],
    type(exc).__name__,
    safe_error(exc)
)


async def tick(settings: Settings) -> bool:
    schedule_due(settings)
    job = claim_job(settings)
    if job:
        await process_job(settings, job)
    delivery = claim_delivery(settings)
    if delivery:
        await process_delivery(settings, delivery)
    return bool(job or delivery)



async def run(settings: Settings, once=False):
    initialize(settings)

    if once:
        await tick(settings)
        return

    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()

    if sys.platform == "win32":
        signal.signal(signal.SIGINT, lambda *_: stopped.set())
        signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    else:
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stopped.set)

    logger.info("Worker started; demo_mode=%s", settings.demo_mode)

    # Keep the remaining original code below this point unchanged.


    async def scheduler_loop():
        # Continue enqueueing due schedules while a long TTS request is running.
        while not stopped.is_set():
            try:
                schedule_due(settings)
            except Exception as exc:
                logger.error("Scheduler tick failed (%s)", type(exc).__name__)
            try:
                await asyncio.wait_for(stopped.wait(), timeout=settings.worker_poll_seconds)
            except TimeoutError:
                pass

    scheduler = asyncio.create_task(scheduler_loop())
    try:
        while not stopped.is_set():
            try:
                worked = await tick(settings)
            except Exception as exc:
                logger.error("Worker tick failed (%s)", type(exc).__name__)
                worked = False
            if not worked:
                try:
                    await asyncio.wait_for(stopped.wait(), timeout=settings.worker_poll_seconds)
                except TimeoutError:
                    pass
    finally:
        stopped.set()
        await scheduler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Schedule due briefings and process one pending episode")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    asyncio.run(run(get_settings(), once=args.once))


if __name__ == "__main__":
    main()
