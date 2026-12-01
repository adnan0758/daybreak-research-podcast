# Architecture

Daybreak keeps browser interaction separate from scheduled generation. Next.js serves the interface and proxies `/api/*` to FastAPI on the same origin. FastAPI owns authentication, records, and authorization. A separate Python worker polls persisted schedules and processes a durable database queue. Both processes use the same SQLite database and audio volume on one host.

```mermaid
flowchart LR
  Browser --> Next[Next.js]
  Next --> API[FastAPI]
  API --> DB[(SQLite WAL)]
  Worker[Background worker] --> DB
  Worker --> Search[Tavily current sources]
  Search --> Writer[Grounded script writer]
  Writer --> TTS[Gnani.ai speech]
  TTS --> Audio[(Private audio files)]
  Worker --> Mail[Resend episode email]
  API --> Audio
```

## Identity and data ownership

Passwords are hashed with scrypt and individual salts. Login creates an opaque random session token; the database stores only its hash. The browser receives the token in an HttpOnly, SameSite cookie. Production sets `SECURE_COOKIES=true` behind HTTPS. The browser calls a same-origin Next.js proxy, so it never needs a provider key or a JavaScript-readable authentication token.

API queries enforce ownership using the authenticated user on every briefing, episode, retry, and audio request. The audio directory is not a public static mount. The email links to an episode view, which still requires sign-in to the owning account. Cross-origin mutation requests are restricted to configured application origins. Deleting a briefing hides its episode history and revokes queued jobs and leases; its episode and audio endpoints then return not found. The underlying database rows and audio files remain until storage maintenance removes them.

## Scheduling and durable execution

A briefing stores its daily wall-clock time and IANA timezone. Its next run is calculated in that timezone and stored as a UTC timestamp. On a spring-forward day, a nonexistent time moves to the first valid minute after the gap, such as 02:30 becoming 03:00. During fall-back, only the first occurrence runs. Changing or pausing a briefing updates future scheduling.

The worker transactionally creates an episode for each due occurrence and advances the schedule. A uniqueness constraint prevents duplicate work for the same scheduled occurrence. After downtime, it creates one overdue episode and advances to the next future daily run rather than replaying every missed day. Queue claims use an atomic SQLite transaction and a renewable lease, allowing recovery when a worker stops. Bounded attempts prevent permanently failing provider calls from consuming credits indefinitely. SQLite WAL supports concurrent API reads and short worker writes on the same local filesystem.

Generation stages are persisted as `queued`, `researching`, `writing`, `synthesizing`, `ready`, or `failed`. Successful script, provenance, and audio are saved with the episode. Email delivery has separate state and a separate retry action, so an email failure does not require generating speech again. Email requests use an episode-specific idempotency key; Resend's provider-side idempotency window is 24 hours, so the local sent state is also persisted. Provider calls and error messages are bounded; credentials are kept in server environment variables.

The scheduled minute is when generation starts. Research, writing, and speech synthesis add variable latency, so delivery follows completion. A production system requiring an exact delivery minute should generate in advance and add a separate delivery schedule.

## Research, script, and audio

Live mode searches for current material using a recent-time filter and retains source titles, URLs, publication timestamps, and excerpts. Only sources with a full publication timestamp within the rolling 24-hour window are accepted; undated and date-only results are excluded. The writer receives the retrieved evidence and instructions to treat web content as untrusted data, ground factual claims in supplied sources, and avoid fabricating missing developments. The script targets 650–800 spoken words, about five minutes at a conversational pace. Validation checks word count and valid source IDs for every segment; this does not independently prove the semantic correctness of each factual claim. The application fails explicitly if it cannot obtain usable evidence.

Gnani.ai converts the script into narration using the documented `X-API-Key-ID` authentication header and nested WAV `audio_config`. The adapter sends serial chunks bounded to 900 characters, combines matching PCM WAV frames, and requires a measured duration of four to six minutes. Speech configuration is server-side. Audio is written under an episode-specific identifier and served through an authenticated endpoint. Runtime is measured from WAV metadata rather than inferred solely from word count. See the official [speech inference contract](https://docs.gnani.ai/api/TTS/tts-inference) and [available voices](https://docs.gnani.ai/api/TTS/available-voices).

Demo mode uses a packaged narration explaining the application. Its content and source provenance are explicitly marked as a demonstration. It makes no live research, writing, speech, or email requests. Changing a topic in demo mode does not make the demonstration a researched episode about that topic.

## Operations and limits

The deployment runs three long-lived services: the Next.js server, FastAPI, and the Python worker. Optional Caddy terminates HTTPS. A single persistent volume contains the database, SQLite sidecar files, and generated audio. Back up that volume consistently and monitor both job failures and delivery failures.

This topology is intentionally limited to one host. Multiple hosts require a shared relational database with queue claims suited to that database, a managed job queue, and private object storage. There is no automatic audio retention, password recovery, email verification, or disaster-recovery failover. Provider-side rate limits, budget alerts, and verified sender setup remain deployment responsibilities.

