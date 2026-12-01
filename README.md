# Daybreak

A daily research briefing, made for listening. Create an account, choose a topic and a local time, and receive a researched podcast of about five minutes. The app uses Next.js, FastAPI, a durable background worker, Tavily search, an OpenAI-compatible writing API, Gnani.ai speech synthesis, and Resend email.

The included demo runs without provider credentials. It uses a packaged spoken sample and clearly labels episodes as demonstrations; it does not present sample content as current research or send real email.

## Run with Docker

Requires Docker Engine with Compose v2.

```bash
cp .env.example .env
docker compose up --build -d
```

Open [localhost:3000](http://localhost:3000), create an account, add a briefing, and choose **Generate now**. Keep the worker running for generation and daily scheduling. API documentation is available at [localhost:8000/docs](http://localhost:8000/docs).

```bash
docker compose logs -f api worker
docker compose down
```

The `podcast-data` Docker volume preserves accounts, schedules, job state, and audio. `docker compose down` preserves it. Do not remove the volume unless you intend to erase application data.

## Run without Docker

Requires Python 3.12+, Node.js 22+, and a Bash shell on macOS, Linux, or WSL.

```bash
cp .env.example .env
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd frontend
npm ci
cd ..
bash scripts/start-local.sh
```

On macOS, after installing dependencies, you can also double-click **Start Daybreak.command**. It starts the same local demo. Open `http://localhost:3000` and create your own account; no default user or password is bundled.

The script starts all three services and stops them when you press Ctrl+C. To run them separately, use three terminals from the project root:

```bash
# Terminal 1
cd backend
../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

```bash
# Terminal 2
cd backend
../.venv/bin/python -m app.worker
```

```bash
# Terminal 3
cd frontend
npm run dev
```

Use `http://localhost:3000` consistently; a browser cookie for `localhost` is separate from one for `127.0.0.1`.

## Enable live generation

Edit the root `.env`:

```dotenv
DEMO_MODE=false
TAVILY_API_KEY=your_tavily_key
OPENAI_API_KEY=your_writing_api_key
GNANI_API_KEY=your_gnani_key
RESEND_API_KEY=your_resend_key
EMAIL_FROM=Daybreak <episodes@your-verified-domain.com>
```

Get Gnani credentials from the [Gnani dashboard](https://app.gnani.ai/voice/text-to-speech). The speech endpoint, model, language, and sample rate are configurable because account access and supported models can vary. Set `OPENAI_BASE_URL` and `OPENAI_MODEL` if using a compatible alternative. Live generation requires research, writing, and speech credentials; email additionally needs a Resend key and verified sender domain. Missing live configuration produces an explicit failure rather than silently generating a demonstration.

Restart the API and worker after changing configuration:

```bash
docker compose up -d --force-recreate api worker
```

## What works

- Email/password registration, sign-in, sign-out, and private user accounts.
- Create, edit, pause, resume, and delete daily briefings with an IANA timezone.
- Generate an episode immediately or let the separate worker enqueue it daily.
- Persist episode progress, script, source links, audio, failures, and email delivery state.
- Play authenticated audio and inspect the research behind an episode.
- Retry failed generation or email delivery separately using durable state and bounded attempts.

Deleting a briefing removes it and its episode history from the workspace and cancels queued work. The server retains the underlying rows and audio for storage maintenance; deletion is not a physical data-erasure operation.

**Timing:** research starts at the selected time. The email arrives after research, script writing, and speech synthesis complete; it is not guaranteed to arrive at the exact scheduled minute. A five-minute episode targets 650–800 words, with actual duration depending on the voice.

## Verify

```bash
cd backend
../.venv/bin/python -m pytest -q
cd ../frontend
npm run typecheck
npm run build
```

Provider tests use mocked HTTP responses, so they do not consume API credits. A successful mocked test is not a live-provider verification. Test a live episode after configuring your own credentials.

See [architecture](docs/ARCHITECTURE.md) for queue, identity, and scheduling decisions, and [deployment](docs/DEPLOYMENT.md) for a cloud VM deployment with persistent storage and HTTPS. This source package includes deployment configuration; it does not imply that a public deployment or GitHub repository has already been created.

## Scope and tradeoffs

This is a self-contained single-host application. SQLite and audio share a local persistent volume; do not run the containers across multiple hosts or place SQLite on network storage. There is no password reset, email verification, account deletion flow, multi-region failover, or object-storage retention policy. The app uses password-based sessions rather than a managed identity service. Deploy behind HTTPS before enabling secure production sessions.

The assignment's form submission and messages to HR are manual steps; the application does not perform them.

