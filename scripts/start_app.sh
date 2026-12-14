#!/usr/bin/env bash
# Builds the React app (first time) and starts the API + app on one port.  Open http://localhost:8000
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-8000}"
VENV="${VENV:-$HOME/.venvs/odc-hackathon}"
if [ ! -d frontend/dist ] || [ "${REBUILD:-0}" = "1" ]; then
  (cd frontend && npm install --no-audit --no-fund && npm run build)
fi
cd backend && exec "$VENV/bin/python" -m uvicorn main:app --host 0.0.0.0 --port "$PORT"
