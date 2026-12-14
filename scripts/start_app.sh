#!/usr/bin/env bash
# Starts CX Pulse (API + React app) on one port. Rebuilds the front end automatically whenever its code changed
# (fingerprint of frontend/src + package files), stops a previous instance, then serves http://localhost:8000
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-8000}"
VENV="${VENV:-$HOME/.venvs/odc-hackathon}"
FP=$(cat frontend/package.json frontend/package-lock.json frontend/index.html frontend/vite.config.js $(find frontend/src -type f | sort) | sha1sum | cut -c1-12)
if [ "${REBUILD:-0}" = "1" ] || [ ! -f frontend/dist/.fingerprint ] || [ "$(cat frontend/dist/.fingerprint)" != "$FP" ]; then
  echo ">> front-end code changed: rebuilding (npm install + build)..."
  (cd frontend && npm install --no-audit --no-fund && npm run build)
  echo "$FP" > frontend/dist/.fingerprint
else
  echo ">> front end up to date ($FP)"
fi
if pgrep -f "uvicorn main:app" >/dev/null; then echo ">> stopping the previous CX Pulse server"; pkill -f "uvicorn main:app" || true; sleep 1; fi
echo ">> version $(git rev-parse --short HEAD 2>/dev/null || echo '?') - open http://localhost:$PORT"
cd backend && exec "$VENV/bin/python" -m uvicorn main:app --host 0.0.0.0 --port "$PORT"
