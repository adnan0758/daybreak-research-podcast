# Daybreak — Scheduled Research-to-Podcast Agent

**A daily research briefing, made for listening.**

Daybreak transforms a research topic into an approximately five-minute podcast. Users can create an account, choose a topic, configure a daily schedule in their local timezone, and receive researched audio briefings.

**Live Demo:** http://3.26.50.35:3000  
**GitHub Repository:** https://github.com/adnan0758/daybreak-research-podcast

---

## Overview

Daybreak automates the research-to-podcast workflow:

1. Users create an account and configure a daily research briefing.
2. Tavily searches for recent, relevant information about the selected topic.
3. OpenAI generates a structured podcast script using the retrieved sources.
4. Gnani.ai converts the narration into audio.
5. The generated episode is stored and made available in the application.
6. Resend can deliver an email notification when an episode is ready.

The application uses a separate background worker for scheduled and on-demand generation, with persistent job state and bounded retries.

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | Next.js, React |
| Backend | FastAPI, Python 3.12 |
| Background processing | Durable background worker |
| Research | Tavily Search API |
| Script generation | OpenAI API |
| Text-to-speech | Gnani.ai |
| Email notifications | Resend |
| Database | SQLite |
| Audio storage | Persistent Docker volume |
| Deployment | Docker Compose, AWS EC2 |

## Architecture

```text
                  ┌──────────────────┐
                  │   Next.js UI     │
                  └────────┬─────────┘
                           │
                           ▼
                  ┌──────────────────┐
                  │   FastAPI API    │
                  └────────┬─────────┘
                           │
                           ▼
                  ┌──────────────────┐
                  │  SQLite Database │
                  │  Jobs & Schedules│
                  └────────┬─────────┘
                           │
                           ▼
                  ┌──────────────────┐
                  │ Background Worker│
                  └────────┬─────────┘
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
          ┌────────┐  ┌────────┐  ┌──────────┐
          │ Tavily │  │ OpenAI │  │ Gnani.ai │
          │Research│  │ Script │  │   TTS    │
          └────────┘  └────────┘  └────┬─────┘
                                       │
                                       ▼
                                ┌────────────┐
                                │Audio Storage│
                                └────────────┘
                                       │
                                       ▼
                                ┌────────────┐
                                │   Resend   │
                                │Notification│
                                └────────────┘
```

## Features

- **Authentication:** Email/password registration, sign-in, and sign-out with private user accounts.
- **Daily scheduling:** Create, edit, pause, resume, and delete briefings using IANA timezones.
- **On-demand generation:** Generate a podcast immediately using the Generate Now action.
- **Automated research:** Retrieve recent information and source links using Tavily.
- **AI script generation:** Generate structured podcast narration using OpenAI.
- **Audio synthesis:** Convert narration into speech using Gnani.ai.
- **Audio playback:** Listen to generated episodes and inspect their research sources.
- **Email notifications:** Notify users when episodes are ready using Resend.
- **Durable background jobs:** Persist job progress, failures, and retry state.
- **Bounded retries:** Retry failed generation and email delivery separately.
- **Persistent storage:** Preserve user accounts, schedules, job state, episode scripts, and audio.

## Run Locally with Docker

### Prerequisites

- Docker Engine
- Docker Compose v2

### 1. Clone the repository

```bash
git clone https://github.com/adnan0758/daybreak-research-podcast.git
cd daybreak-research-podcast
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

The default demo mode works without provider credentials.

### 3. Start the application

```bash
docker compose up --build -d
```

### 4. Access the application

- Frontend: http://localhost:3000
- API documentation: http://localhost:8000/docs

Create an account, add a briefing, and select **Generate Now**.

Keep the background worker running for on-demand generation and daily scheduling.

### Useful Docker commands

View application logs:

```bash
docker compose logs -f api worker
```

View running services:

```bash
docker compose ps
```

Stop the application:

```bash
docker compose down
```

The `podcast-data` Docker volume preserves accounts, schedules, job state, and audio. Running `docker compose down` preserves this volume. Avoid `docker compose down -v` unless you intend to delete application data.

## Run Without Docker

### Prerequisites

- Python 3.12+
- Node.js 22+
- Bash shell on macOS, Linux, or WSL

### 1. Install backend dependencies

```bash
cp .env.example .env

python3 -m venv .venv

.venv/bin/python -m pip install -r backend/requirements-dev.txt
```

### 2. Install frontend dependencies

```bash
cd frontend
npm ci
cd ..
```

### 3. Start Daybreak

```bash
bash scripts/start-local.sh
```

Open http://localhost:3000 and create an account.

The script starts the frontend, API, and background worker. Press `Ctrl+C` to stop the services.

Alternatively, run the services separately using three terminals from the project root.

**Terminal 1 — FastAPI**

```bash
cd backend
../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Background worker**

```bash
cd backend
../.venv/bin/python -m app.worker
```

**Terminal 3 — Next.js frontend**

```bash
cd frontend
npm run dev
```

Use `http://localhost:3000` consistently. Browser cookies for `localhost` and `127.0.0.1` are separate.

## Demo Mode and Live Generation

### Demo mode

The included demo works without external provider credentials.

It uses a packaged spoken sample and clearly identifies episodes as demonstrations. It does not represent sample content as current research or send real email.

### Enable live generation

Configure the root `.env` file:

```env
DEMO_MODE=false

TAVILY_API_KEY=your_tavily_key
OPENAI_API_KEY=your_openai_key
GNANI_API_KEY=your_gnani_key

RESEND_API_KEY=your_resend_key
EMAIL_FROM=Daybreak <episodes@your-verified-domain.com>
```

Additional configurable settings include:

```env
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_MODEL=gpt-4o-mini

GNANI_TTS_URL=https://api.vachana.ai/api/v1/tts/inference
GNANI_MODEL=timbre-v2.5
GNANI_LANGUAGE=en-IN
GNANI_SAMPLE_RATE=24000
```

Provider configuration:

- **Tavily:** Research and source discovery.
- **OpenAI:** Podcast script generation.
- **Gnani.ai:** Text-to-speech synthesis. Obtain credentials from the [Gnani dashboard](https://app.gnani.ai/voice/text-to-speech).
- **Resend:** Email notifications. Requires a valid API key and verified sender domain.

The speech endpoint, model, language, and sample rate are configurable because supported models and account access can vary.

Live podcast generation requires research, writing, and speech credentials. Email notifications additionally require Resend configuration.

Restart the API and worker after changing environment variables:

```bash
docker compose up -d --force-recreate api worker
```

Never commit `.env` or expose provider API keys in source control.

## Podcast Generation and Scheduling

- Research begins at the configured local schedule time.
- The worker processes queued generation jobs.
- The generated narration targets 650–800 words for an approximately five-minute episode.
- Actual audio duration depends on the selected voice and speaking rate.
- Email notification is sent after the generation pipeline completes; delivery is not guaranteed at the exact scheduled minute.

## Verification and Testing

Run backend tests:

```bash
cd backend
../.venv/bin/python -m pytest -q
```

Run frontend type checking:

```bash
cd frontend
npm run typecheck
```

Build the frontend:

```bash
npm run build
```

Provider tests use mocked HTTP responses and do not consume API credits. Successful mocked tests do not replace verification with live provider credentials.

## Deployment

Daybreak is deployed on AWS EC2 using Docker Compose.

**Live application:** http://3.26.50.35:3000

Deployment documentation:

- [Deployment Guide](docs/DEPLOYMENT.md)
- [Architecture Documentation](docs/ARCHITECTURE.md)

The current public demo uses HTTP and is intended for assignment evaluation. Do not enter sensitive information. For production use, deploy behind HTTPS, enable secure cookies, and configure appropriate network access.

## Scope and Trade-offs

Daybreak is designed as a self-contained, single-host application.

- SQLite and generated audio share a persistent local Docker volume.
- The application is not designed to run across multiple hosts or use SQLite on network storage.
- There is no password reset, email verification, account deletion flow, or multi-region failover.
- There is no object-storage retention policy.
- Authentication uses password-based sessions rather than a managed identity provider.

Deleting a briefing removes it and its episode history from the workspace and cancels queued work. Underlying database rows and audio remain available for storage maintenance; deletion is not physical data erasure.

For production deployments, use HTTPS, secure session cookies, persistent backups, and a suitable storage-retention strategy.

---

## Project Links

- **Live Application:** http://3.26.50.35:3000
- **Source Code:** https://github.com/adnan0758/daybreak-research-podcast
- **Architecture:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Deployment:** [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)
