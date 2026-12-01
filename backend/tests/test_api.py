import hashlib

from app.db import connection, timestamp


def test_auth_session_is_http_only_and_revoked(client, settings):
    payload = {"name": "Alice", "email": "ALICE@EXAMPLE.COM", "password": "a-strong-password"}
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 201
    assert response.json()["email"] == "alice@example.com"
    assert "httponly" in response.headers["set-cookie"].lower()
    token = client.cookies.get("podcast_session")
    with connection(settings) as db:
        user = db.execute("SELECT * FROM users").fetchone()
        session = db.execute("SELECT * FROM sessions").fetchone()
    assert user["password_hash"] != payload["password"]
    assert session["token_hash"] == hashlib.sha256(token.encode()).hexdigest()
    assert client.get("/api/auth/me").status_code == 200
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.set("podcast_session", token)
    assert client.get("/api/auth/me").status_code == 401


def test_login_casefold_and_wrong_password(client, account):
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"email": "LISTENER@EXAMPLE.COM", "password": "bad-password"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "LISTENER@EXAMPLE.COM", "password": "long-passphrase-123"}).status_code == 200


def test_ownership_on_all_episode_and_briefing_routes(client, briefing):
    episode = client.post(f"/api/briefings/{briefing['id']}/run").json()
    client.post("/api/auth/logout")
    client.post("/api/auth/register", json={"name": "Other", "email": "other@example.com", "password": "different-password"})
    assert client.get("/api/briefings").json() == []
    assert client.get("/api/episodes").json() == []
    bid, eid = briefing["id"], episode["id"]
    checks = [
        client.patch(f"/api/briefings/{bid}", json={"is_active": False}),
        client.delete(f"/api/briefings/{bid}"), client.post(f"/api/briefings/{bid}/run"),
        client.get(f"/api/episodes?briefing_id={bid}"), client.get(f"/api/episodes/{eid}"),
        client.get(f"/api/episodes/{eid}/audio"), client.post(f"/api/episodes/{eid}/retry"),
    ]
    assert all(response.status_code == 404 for response in checks)


def test_invalid_schedule_and_empty_update_rejected(client, briefing):
    bid = briefing["id"]
    for payload in ({"timezone": "Fake/Zone"}, {"daily_time": "25:90"}, {"title": " "}, {"topic": "short"}, {"voice": "not-a-voice"}, {"title": None}):
        assert client.patch(f"/api/briefings/{bid}", json=payload).status_code == 422


def test_paused_manual_run_and_duplicate_guard(client, briefing):
    bid = briefing["id"]
    assert client.patch(f"/api/briefings/{bid}", json={"is_active": False}).json()["is_active"] is False
    assert client.post(f"/api/briefings/{bid}/run").status_code == 202
    assert client.post(f"/api/briefings/{bid}/run").status_code == 409


def test_deleted_briefing_hides_episode_history_and_audio(client, briefing, settings):
    bid = briefing["id"]
    episode = client.post(f"/api/briefings/{bid}/run").json()
    assert client.delete(f"/api/briefings/{bid}").status_code == 204
    assert client.get("/api/briefings").json() == []
    assert client.get("/api/episodes").json() == []
    assert client.get(f"/api/episodes?briefing_id={bid}").status_code == 404
    assert client.get(f"/api/episodes/{episode['id']}").status_code == 404
    assert client.get(f"/api/episodes/{episode['id']}/audio").status_code == 404
    assert client.post(f"/api/episodes/{episode['id']}/retry").status_code == 404
    assert client.post(f"/api/briefings/{bid}/run").status_code == 404
    with connection(settings) as db:
        row = db.execute("SELECT * FROM episodes WHERE id=?", (episode["id"],)).fetchone()
    assert row["status"] == "failed" and row["delivery_status"] == "disabled"


def test_cross_origin_mutations_rejected(client, account):
    assert client.post("/api/auth/logout", headers={"Origin": "https://malicious.example"}).status_code == 403
    assert client.get("/api/auth/me").status_code == 200


def test_audio_path_cannot_escape_storage(client, briefing, settings, tmp_path):
    episode = client.post(f"/api/briefings/{briefing['id']}/run").json()
    outside = tmp_path / "secret.wav"
    outside.write_bytes(b"secret")
    with connection(settings) as db:
        db.execute("UPDATE episodes SET status='ready',audio_path=? WHERE id=?", (str(outside), episode["id"]))
    assert client.get(f"/api/episodes/{episode['id']}/audio").status_code == 404


def test_session_expiry(client, account, settings):
    with connection(settings) as db:
        db.execute("UPDATE sessions SET expires_at=?", ("2000-01-01T00:00:00.000000+00:00",))
    assert client.get("/api/auth/me").status_code == 401


def test_registration_enforces_ten_character_password(client):
    response = client.post("/api/auth/register", json={
        "name": "Listener", "email": "new@example.com", "password": "123456789",
    })
    assert response.status_code == 422 and "10" in response.json()["detail"]


def test_api_closes_upstream_connection_for_next_proxy(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.headers["connection"] == "close"
