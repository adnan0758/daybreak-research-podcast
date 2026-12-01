import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime

from .config import Settings


def utcnow() -> datetime:
    return datetime.now(UTC)


def timestamp(value: datetime | None = None) -> str:
    return (value or utcnow()).astimezone(UTC).isoformat(timespec="microseconds")


@contextmanager
def connection(settings: Settings):
    db = sqlite3.connect(settings.database_path, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=30000")
    try:
        yield db
    finally:
        db.close()


def initialize(settings: Settings) -> None:
    settings.prepare_directories()
    with connection(settings) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);
        CREATE TABLE IF NOT EXISTS auth_attempts (
            id INTEGER PRIMARY KEY, bucket TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS auth_bucket ON auth_attempts(bucket, created_at);
        CREATE TABLE IF NOT EXISTS briefings (
            id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
            title TEXT NOT NULL, topic TEXT NOT NULL, daily_time TEXT NOT NULL,
            timezone TEXT NOT NULL, voice TEXT NOT NULL, is_active INTEGER NOT NULL DEFAULT 1,
            next_run_at TEXT NOT NULL, created_at TEXT NOT NULL, deleted_at TEXT
        );
        CREATE INDEX IF NOT EXISTS briefings_owner ON briefings(user_id, deleted_at);
        CREATE INDEX IF NOT EXISTS briefings_due ON briefings(is_active, next_run_at);
        CREATE TABLE IF NOT EXISTS episodes (
            id TEXT PRIMARY KEY, briefing_id TEXT NOT NULL REFERENCES briefings(id),
            user_id TEXT NOT NULL REFERENCES users(id), briefing_title TEXT NOT NULL,
            title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', scheduled_for TEXT NOT NULL,
            created_at TEXT NOT NULL, completed_at TEXT, duration_seconds REAL,
            script TEXT, sources TEXT NOT NULL DEFAULT '[]', audio_path TEXT,
            error TEXT, delivery_status TEXT NOT NULL DEFAULT 'pending', delivery_error TEXT,
            is_demo INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0,
            lease_until TEXT, lease_token TEXT, available_at TEXT NOT NULL,
            delivery_attempts INTEGER NOT NULL DEFAULT 0, delivery_available_at TEXT,
            delivery_lease_until TEXT, delivery_lease_token TEXT, UNIQUE(briefing_id, scheduled_for)
        );
        CREATE INDEX IF NOT EXISTS episodes_owner ON episodes(user_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS episodes_queue ON episodes(status, available_at, lease_until);
        CREATE INDEX IF NOT EXISTS episodes_delivery ON episodes(status, delivery_status, delivery_available_at);
        """)
