# HTTP API

The Next.js frontend forwards `/api/*` to FastAPI. Interactive OpenAPI documentation is available at `http://localhost:8000/docs` while the API is running. Requests and responses use JSON except the audio endpoint. Errors return a human-readable `detail` string. Every account, briefing, episode, retry, and audio operation checks the session and ownership; a different user's IDs return 404.

| Method | Endpoint | Behavior |
| --- | --- | --- |
| POST | `/api/auth/register` | Register `{name,email,password}` and start a session. Passwords require at least 10 characters. |
| POST | `/api/auth/login` | Sign in with `{email,password}`. |
| POST | `/api/auth/logout` | Revoke the session and clear its cookie. |
| GET | `/api/auth/me` | Return the signed-in user's ID, name, and email. |
| GET | `/api/briefings` | List the user's active and paused briefings. |
| POST | `/api/briefings` | Create `{title,topic,daily_time,timezone,voice}`. |
| PATCH | `/api/briefings/{id}` | Update fields or set `is_active` to pause/resume. |
| DELETE | `/api/briefings/{id}` | Hide the briefing and episode history and revoke future/queued work. |
| POST | `/api/briefings/{id}/run` | Queue an immediate episode, even when the daily schedule is paused. |
| GET | `/api/episodes` | Return up to 200 newest episodes. Optional `briefing_id` filter. |
| GET | `/api/episodes/{id}` | Return status, transcript, sources, audio URL, and delivery state. |
| GET | `/api/episodes/{id}/audio` | Stream the owner's completed WAV, including HTTP range requests. |
| POST | `/api/episodes/{id}/retry` | Queue a failed episode again. |
| POST | `/api/episodes/{id}/retry-email` | Retry a failed live email without regenerating audio. |
| GET | `/api/system/status` | Return demo mode and provider configuration booleans, never keys. |
| GET | `/api/health` | Check API/database health. |

Daily times use `HH:MM`; timezone values are IANA identifiers such as `Asia/Kolkata` or `America/Los_Angeles`. Supported English voices are Kaveri, Trupti, Devika, Pranav, Shlok, and Girish. The default is Kaveri. All returned timestamps are ISO 8601 UTC. Research starts at the daily time; email follows completion.

The session is an opaque HttpOnly cookie with SameSite=Lax and configurable Secure. Browser code uses same-origin relative URLs. An audio URL is not a public share link: the owning account must be signed in. Private API responses disable caching.
