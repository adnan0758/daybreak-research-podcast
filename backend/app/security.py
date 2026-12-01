import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import HTTPException, Request, Response

from .config import Settings
from .db import connection, timestamp, utcnow

COOKIE_NAME = "podcast_session"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return f"scrypt${salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, salt, expected = encoded.split("$")
        if algorithm != "scrypt":
            return False
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def public_user(row) -> dict:
    return {key: row[key] for key in ("id", "name", "email")}


def create_session(response: Response, user_id: str, settings: Settings) -> None:
    token = secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(days=settings.session_days)
    with connection(settings) as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (timestamp(),))
        db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (token_hash(token), user_id, timestamp(expires)))
    response.set_cookie(
        COOKIE_NAME, token, max_age=settings.session_days * 86400,
        httponly=True, secure=settings.secure_cookies, samesite="lax", path="/",
    )


def authenticated_user(request: Request, settings: Settings):
    token = request.cookies.get(COOKIE_NAME)
    if token:
        with connection(settings) as db:
            user = db.execute("""SELECT users.* FROM users JOIN sessions ON users.id=sessions.user_id
                WHERE sessions.token_hash=? AND sessions.expires_at>?""", (token_hash(token), timestamp())).fetchone()
        if user:
            return public_user(user)
    raise HTTPException(401, "Please sign in to continue")


def throttle_auth(request: Request, settings: Settings, email: str = "") -> None:
    """Persistent per-IP and per-email throttling, shared by API processes."""
    ip = request.client.host if request.client else "unknown"
    buckets = [f"ip:{ip}"] + ([f"email:{email}"] if email else [])
    cutoff = timestamp(utcnow() - timedelta(minutes=10))
    with connection(settings) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute("DELETE FROM auth_attempts WHERE created_at < ?", (cutoff,))
            for bucket in buckets:
                count = db.execute("SELECT COUNT(*) FROM auth_attempts WHERE bucket=?", (bucket,)).fetchone()[0]
                if count >= 20:
                    raise HTTPException(429, "Too many sign-in attempts. Try again in 10 minutes.")
            db.executemany("INSERT INTO auth_attempts(bucket,created_at) VALUES (?,?)", [(b, timestamp()) for b in buckets])
            db.execute("COMMIT")
        except Exception:
            db.execute("ROLLBACK")
            raise
