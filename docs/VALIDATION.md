# Validation

Verified on macOS with Python 3.12 and Node.js 24.

- Backend: 39 passing pytest cases in the Desktop project’s isolated virtual environment. Coverage includes session revocation, account isolation, authenticated audio paths, deletion and stale workers, duplicate schedules, daylight saving transitions, queue leases and retries, source recency, Gnani request schemas and WAV validation, and independent email retries.
- Frontend: TypeScript checking and an optimized Next.js production build pass.
- Browser: registration, template-based briefing creation, narrator/timezone selection, pause and resume, actual spoken demo playback, transcript display, and desktop/mobile layouts were exercised.
- Demo: bundled 754-word narration measures 4 minutes 54 seconds. No live provider credentials are required or used.
- Desktop: dependencies are installed independently of the earlier workspace; Start Daybreak.command launches the API, background worker, and web interface.

Provider tests use mocked responses. Real Tavily, writing-model, Gnani.ai, and Resend calls must be verified with your credentials before relying on live delivery. Docker images could not be run because Docker is not installed on this machine; the Compose configuration and Dockerfiles were reviewed. No cloud deployment or GitHub repository has been created.

[Dashboard preview](dashboard.jpg) shows a disposable demo account used during browser checks. No default login or sample account is included in the application.
