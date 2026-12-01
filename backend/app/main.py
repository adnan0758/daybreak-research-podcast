import json
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError

from .config import Settings, get_settings
from .db import connection, initialize, timestamp, utcnow
from .scheduling import next_daily_run
from .schemas import BriefingFields, BriefingUpdate, Login, Register
from .security import (
    COOKIE_NAME, authenticated_user, create_session, hash_password, public_user,
    throttle_auth, token_hash, verify_password,
)


def briefing_json(row) -> dict:
    fields = ("id", "title", "topic", "daily_time", "timezone", "voice", "next_run_at", "created_at")
    return {**{key: row[key] for key in fields}, "is_active": bool(row["is_active"])}


def episode_json(row) -> dict:
    fields = (
        "id", "briefing_id", "briefing_title", "title", "status", "scheduled_for",
        "created_at", "completed_at", "duration_seconds", "script", "error",
        "delivery_status", "delivery_error",
    )
    return {
        **{key: row[key] for key in fields}, "sources": json.loads(row["sources"]),
        "is_demo": bool(row["is_demo"]),
        "audio_url": f"/api/episodes/{row['id']}/audio" if row["status"] == "ready" and row["audio_path"] else None,
    }


def new_episode(db, briefing, scheduled_for: str, settings: Settings):
    episode_id, now = uuid4().hex, timestamp()
    db.execute("""INSERT INTO episodes
        (id,briefing_id,user_id,briefing_title,title,scheduled_for,created_at,available_at,is_demo)
        VALUES (?,?,?,?,?,?,?,?,?)""", (
        episode_id, briefing["id"], briefing["user_id"], briefing["title"], briefing["title"],
        scheduled_for, now, now, int(settings.demo_mode),
    ))
    return db.execute("SELECT * FROM episodes WHERE id=?", (episode_id,)).fetchone()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app):
        initialize(settings)
        yield

    app = FastAPI(title="Daybreak Podcast API", version="1.0.0", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.allowed_origins,
        allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )

    @app.middleware("http")
    async def security_headers(request, call_next):
        if request.method in {"POST", "PATCH", "DELETE", "PUT"}:
            origin = request.headers.get("origin")
            allowed = {*settings.allowed_origins, settings.frontend_url.rstrip("/")}
            if origin and origin.rstrip("/") not in allowed:
                return JSONResponse({"detail": "This request origin is not allowed"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            # Next's httpxy rewrite proxy pools upstream sockets. Closing each
            # local API connection avoids its observed browser socket-reuse race.
            response.headers["Connection"] = "close"
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        issues = exc.errors()
        issue = issues[0] if issues else {}
        field = str(issue.get("loc", [""])[-1]).replace("_", " ")
        message = issue.get("msg", "Invalid request").removeprefix("Value error, ")
        return JSONResponse({"detail": f"{field}: {message}"}, status_code=422)

    def user(request: Request):
        return authenticated_user(request, settings)

    def owned_briefing(db, briefing_id, user_id):
        row = db.execute("SELECT * FROM briefings WHERE id=? AND user_id=?", (briefing_id, user_id)).fetchone()
        if not row or row["deleted_at"]:
            raise HTTPException(404, "Briefing not found")
        return row

    def owned_episode(db, episode_id, user_id):
        row = db.execute("""SELECT episodes.* FROM episodes JOIN briefings ON briefings.id=episodes.briefing_id
            WHERE episodes.id=? AND episodes.user_id=? AND briefings.deleted_at IS NULL""", (episode_id, user_id)).fetchone()
        if not row:
            raise HTTPException(404, "Episode not found")
        return row

    @app.get("/api/health")
    def health():
        with connection(settings) as db:
            db.execute("SELECT 1")
        return {"status": "ok"}

    @app.get("/api/system/status")
    def status():
        return {"demo_mode": settings.demo_mode, "providers": {
            "research": bool(settings.tavily_api_key), "writing": bool(settings.openai_api_key),
            "tts": bool(settings.gnani_api_key), "email": bool(settings.resend_api_key and settings.email_from),
        }}

    @app.post("/api/auth/register", status_code=201)
    def register(payload: Register, request: Request, response: Response):
        throttle_auth(request, settings, payload.email)
        user_id = uuid4().hex
        encoded = hash_password(payload.password)
        try:
            with connection(settings) as db:
                db.execute("INSERT INTO users VALUES (?,?,?,?,?)", (user_id, payload.name, payload.email, encoded, timestamp()))
        except sqlite3.IntegrityError:
            raise HTTPException(409, "An account with this email already exists") from None
        create_session(response, user_id, settings)
        return {"id": user_id, "name": payload.name, "email": payload.email}

    @app.post("/api/auth/login")
    def login(payload: Login, request: Request, response: Response):
        throttle_auth(request, settings, payload.email)
        with connection(settings) as db:
            row = db.execute("SELECT * FROM users WHERE email=?", (payload.email,)).fetchone()
        # Perform the same expensive hash for unknown emails to reduce timing leaks.
        encoded = row["password_hash"] if row else "scrypt$" + "00" * 16 + "$" + "00" * 64
        if not verify_password(payload.password, encoded) or not row:
            raise HTTPException(401, "Email or password is incorrect")
        old_token = request.cookies.get(COOKIE_NAME)
        if old_token:
            with connection(settings) as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(old_token),))
        create_session(response, row["id"], settings)
        return public_user(row)

    @app.get("/api/auth/me")
    def me(current=Depends(user)):
        return current

    @app.post("/api/auth/logout", status_code=204)
    def logout(request: Request):
        token = request.cookies.get(COOKIE_NAME)
        if token:
            with connection(settings) as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(token),))
        response = Response(status_code=204)
        response.delete_cookie(COOKIE_NAME, path="/", secure=settings.secure_cookies, httponly=True, samesite="lax")
        return response

    @app.get("/api/briefings")
    def briefings(current=Depends(user)):
        with connection(settings) as db:
            rows = db.execute("SELECT * FROM briefings WHERE user_id=? AND deleted_at IS NULL ORDER BY created_at DESC", (current["id"],)).fetchall()
        return [briefing_json(row) for row in rows]

    @app.post("/api/briefings", status_code=201)
    def add_briefing(payload: BriefingFields, current=Depends(user)):
        # Revalidate trimmed values so whitespace cannot satisfy length constraints.
        if not payload.title or len(payload.topic) < 10:
            raise HTTPException(422, "Enter a title and a topic of at least 10 characters")
        briefing_id = uuid4().hex
        next_run = timestamp(next_daily_run(payload.daily_time, payload.timezone, utcnow()))
        with connection(settings) as db:
            count = db.execute("SELECT COUNT(*) FROM briefings WHERE user_id=? AND deleted_at IS NULL", (current["id"],)).fetchone()[0]
            if count >= 50:
                raise HTTPException(409, "You can have up to 50 briefings")
            db.execute("""INSERT INTO briefings
                (id,user_id,title,topic,daily_time,timezone,voice,next_run_at,created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                (briefing_id, current["id"], payload.title, payload.topic, payload.daily_time, payload.timezone, payload.voice, next_run, timestamp()))
            return briefing_json(owned_briefing(db, briefing_id, current["id"]))

    @app.patch("/api/briefings/{briefing_id}")
    def edit_briefing(briefing_id: str, payload: BriefingUpdate, current=Depends(user)):
        updates = payload.model_dump(exclude_unset=True)
        if any(value is None for value in updates.values()):
            raise HTTPException(422, "Briefing fields cannot be null")
        with connection(settings) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                existing = owned_briefing(db, briefing_id, current["id"])
                merged = {**dict(existing), **updates}
                try:
                    validated = BriefingFields.model_validate(merged)
                except ValidationError as exc:
                    raise HTTPException(422, str(exc.errors()[0]["msg"])) from None
                if not validated.title or len(validated.topic) < 10:
                    raise HTTPException(422, "Enter a title and a topic of at least 10 characters")
                next_run = timestamp(next_daily_run(validated.daily_time, validated.timezone, utcnow()))
                db.execute("""UPDATE briefings SET title=?,topic=?,daily_time=?,timezone=?,voice=?,is_active=?,next_run_at=?
                    WHERE id=? AND user_id=?""", (
                    validated.title, validated.topic, validated.daily_time, validated.timezone, validated.voice,
                    int(merged["is_active"]), next_run, briefing_id, current["id"],
                ))
                result = briefing_json(owned_briefing(db, briefing_id, current["id"]))
                db.execute("COMMIT")
                return result
            except Exception:
                db.execute("ROLLBACK")
                raise

    @app.delete("/api/briefings/{briefing_id}", status_code=204)
    def remove_briefing(briefing_id: str, current=Depends(user)):
        with connection(settings) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                owned_briefing(db, briefing_id, current["id"])
                db.execute("UPDATE briefings SET deleted_at=?,is_active=0 WHERE id=? AND user_id=?", (timestamp(), briefing_id, current["id"]))
                # Revoke existing leases and queued work so deleted briefings
                # cannot publish episodes or claim another email delivery.
                db.execute("""UPDATE episodes SET
                    status=CASE WHEN status IN ('queued','researching','writing','synthesizing') THEN 'failed' ELSE status END,
                    error=CASE WHEN status IN ('queued','researching','writing','synthesizing') THEN 'Briefing was deleted' ELSE error END,
                    lease_until=NULL,lease_token=NULL,
                    delivery_status=CASE WHEN delivery_status IN ('pending','failed') THEN 'disabled' ELSE delivery_status END,
                    delivery_lease_until=NULL,delivery_lease_token=NULL WHERE briefing_id=? AND user_id=?""", (briefing_id, current["id"]))
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        return Response(status_code=204)

    @app.post("/api/briefings/{briefing_id}/run", status_code=202)
    def run_briefing(briefing_id: str, current=Depends(user)):
        with connection(settings) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                briefing = owned_briefing(db, briefing_id, current["id"])
                active = db.execute("""SELECT id FROM episodes WHERE briefing_id=? AND
                    status IN ('queued','researching','writing','synthesizing')""", (briefing_id,)).fetchone()
                if active:
                    raise HTTPException(409, "This briefing already has an episode in progress")
                result = episode_json(new_episode(db, briefing, timestamp(), settings))
                db.execute("COMMIT")
                return result
            except Exception:
                db.execute("ROLLBACK")
                raise

    @app.get("/api/episodes")
    def episodes(briefing_id: str | None = None, current=Depends(user)):
        with connection(settings) as db:
            if briefing_id:
                owned_briefing(db, briefing_id, current["id"])
                rows = db.execute("SELECT * FROM episodes WHERE user_id=? AND briefing_id=? ORDER BY created_at DESC LIMIT 200", (current["id"], briefing_id)).fetchall()
            else:
                rows = db.execute("""SELECT episodes.* FROM episodes JOIN briefings ON briefings.id=episodes.briefing_id
                    WHERE episodes.user_id=? AND briefings.deleted_at IS NULL ORDER BY episodes.created_at DESC LIMIT 200""", (current["id"],)).fetchall()
        return [episode_json(row) for row in rows]

    @app.get("/api/episodes/{episode_id}")
    def episode(episode_id: str, current=Depends(user)):
        with connection(settings) as db:
            return episode_json(owned_episode(db, episode_id, current["id"]))

    @app.get("/api/episodes/{episode_id}/audio")
    def audio(episode_id: str, current=Depends(user)):
        with connection(settings) as db:
            row = owned_episode(db, episode_id, current["id"])
        if row["status"] != "ready" or not row["audio_path"]:
            raise HTTPException(409, "Audio is not ready yet")
        path = Path(row["audio_path"]).resolve()
        root = Path(settings.audio_dir).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise HTTPException(404, "Audio file not found")
        media_type = "audio/mpeg" if path.suffix == ".mp3" else "audio/wav"
        return FileResponse(path, media_type=media_type, filename=f"daybreak-{episode_id}{path.suffix}", content_disposition_type="inline")

    @app.post("/api/episodes/{episode_id}/retry", status_code=202)
    def retry(episode_id: str, current=Depends(user)):
        with connection(settings) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = owned_episode(db, episode_id, current["id"])
                if row["status"] != "failed":
                    raise HTTPException(409, "Only failed episodes can be retried")
                db.execute("UPDATE episodes SET status='queued',attempts=0,error=NULL,lease_until=NULL,available_at=? WHERE id=?", (timestamp(), episode_id))
                result = episode_json(owned_episode(db, episode_id, current["id"]))
                db.execute("COMMIT")
                return result
            except Exception:
                db.execute("ROLLBACK")
                raise

    @app.post("/api/episodes/{episode_id}/retry-email", status_code=202)
    def retry_email(episode_id: str, current=Depends(user)):
        with connection(settings) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = owned_episode(db, episode_id, current["id"])
                if row["status"] != "ready" or row["delivery_status"] != "failed" or row["is_demo"]:
                    raise HTTPException(409, "Only failed email deliveries for live episodes can be retried")
                db.execute("""UPDATE episodes SET delivery_status='pending',delivery_attempts=0,delivery_error=NULL,
                    delivery_lease_until=NULL,delivery_lease_token=NULL,delivery_available_at=? WHERE id=?""", (timestamp(), episode_id))
                result = episode_json(owned_episode(db, episode_id, current["id"]))
                db.execute("COMMIT")
                return result
            except Exception:
                db.execute("ROLLBACK")
                raise

    return app


app = create_app()
