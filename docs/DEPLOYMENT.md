# Deploy on a cloud VM

This configuration deploys the complete Next.js, FastAPI, worker, and persistent-storage stack on a single Linux VM with Docker Compose. A static-only host or Cloudflare Worker cannot run the included Python background worker and filesystem-backed SQLite deployment.

## Prepare the host

Use a Linux VM with at least 2 GB RAM, persistent disk, Docker Engine, and Docker Compose v2. Point an A record for your domain at the VM; remove conflicting AAAA records unless IPv6 routes correctly. Allow inbound TCP 80 and 443, and UDP 443 if using HTTP/3. Restrict SSH to your own access needs. API port 8000 and frontend port 3000 bind to loopback by default and do not need public firewall access.

Copy the project to the VM or clone your own repository. Do not commit `.env`, local databases, audio output, or provider keys.

```bash
cp .env.example .env
```

Configure these values in `.env`:

```dotenv
DOMAIN=podcast.your-domain.com
FRONTEND_URL=https://podcast.your-domain.com
ALLOWED_ORIGINS=["https://podcast.your-domain.com"]
SECURE_COOKIES=true
DEMO_MODE=false
TAVILY_API_KEY=...
OPENAI_API_KEY=...
GNANI_API_KEY=...
RESEND_API_KEY=...
EMAIL_FROM=Daybreak <episodes@your-verified-domain.com>
```

The ellipses are placeholders. Obtain real keys and configure a verified Resend sender. Never set `DEMO_MODE=false` until the required live services are configured. To publish a demonstration first, retain `DEMO_MODE=true`; the interface and episodes will identify it as a demonstration.

## Start and verify

```bash
docker compose --profile production up --build -d
docker compose ps
docker compose logs --tail=100 api worker frontend caddy
```

Caddy obtains and renews the TLS certificate for `DOMAIN`; DNS must resolve and ports 80/443 must reach the VM. Open your HTTPS domain, create an account with your real email, create a briefing, and generate an episode. Confirm that the live episode has current source links, spoken audio, and a delivered email. Sign in with a second account to verify that the first account's records and audio remain inaccessible.

The frontend proxies `/api/*` internally to `http://api:8000`. This destination is set during the Docker image build because Next.js rewrites are build-time configuration. Rebuild the frontend if changing that destination; no provider credentials are included in that build.

## Update and monitor

```bash
docker compose --profile production up --build -d
docker compose logs -f worker
```

After changing `.env`, recreate the API and worker:

```bash
docker compose up -d --force-recreate api worker
```

Keep all services running for daily scheduling. A worker that is stopped cannot start episodes on time. Check `/api/health`, container restarts, disk space, failed episodes, and email delivery failures. Set provider spending limits in the provider dashboards. Verify a scheduled test in the user's chosen timezone before relying on daily delivery.

## Back up and restore

The named volume `research-podcast_podcast-data` holds account and session records, schedules, job state, and private audio. For a simple consistent backup, pause writers and archive the entire volume, including SQLite WAL sidecar files:

```bash
docker compose stop api worker
mkdir -p backups
docker run --rm -v research-podcast_podcast-data:/data:ro -v "$PWD/backups:/backup" alpine sh -c 'tar -czf /backup/podcast-data.tgz -C /data .'
docker compose up -d api worker
```

Store backups securely because they contain personal data, hashed credentials, and private episode content. Test restores on a separate installation. To restore, stop the application, restore the archive into the target volume, preserve ownership for UID/GID 10001, and restart the services. Never restore over a running SQLite database.

`docker compose down` preserves volumes. Removing `podcast-data` erases application data; removing `caddy-data` discards stored certificates. Do not use `down -v` as a routine update command.

## Submission

Push the source, lockfiles, tests, and deployment instructions to a repository you control, excluding secrets and generated data. Use your actual repository URL and verified HTTPS app URL for the assignment submission. The supplied assignment also requests keeping the deployment running through the interview. Form submission and communication with HR remain your own actions.
