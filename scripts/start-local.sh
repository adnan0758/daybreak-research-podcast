#!/usr/bin/env bash
set -eu

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PROJECT_PYTHON="$PROJECT_ROOT/.venv/bin/python"
if [ ! -x "$PROJECT_PYTHON" ]; then
  echo "Create the project .venv and install backend/requirements.txt first (see README.md)." >&2
  exit 1
fi
if [ ! -f "$PROJECT_ROOT/.env" ]; then
  cp "$PROJECT_ROOT/.env.example" "$PROJECT_ROOT/.env"
fi
if [ ! -d "$PROJECT_ROOT/frontend/node_modules" ]; then
  echo "Run npm ci inside frontend/ first." >&2
  exit 1
fi

API_PID=""
WORKER_PID=""
FRONTEND_PID=""
cleanup() {
  for process_id in "$API_PID" "$WORKER_PID" "$FRONTEND_PID"; do
    if [ -n "$process_id" ]; then kill "$process_id" 2>/dev/null || true; fi
  done
}
trap cleanup EXIT INT TERM

cd "$PROJECT_ROOT/backend"
"$PROJECT_PYTHON" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
API_PID=$!
"$PROJECT_PYTHON" -m app.worker &
WORKER_PID=$!
cd "$PROJECT_ROOT/frontend"
npm run dev &
FRONTEND_PID=$!
echo "Daybreak: http://localhost:3000 — API docs: http://localhost:8000/docs"
while kill -0 "$API_PID" 2>/dev/null && kill -0 "$WORKER_PID" 2>/dev/null && kill -0 "$FRONTEND_PID" 2>/dev/null; do
  sleep 2
done
echo "A service stopped; shutting down the remaining services." >&2
exit 1
