#!/usr/bin/env bash
# Start Resume Builder for every device on the local network (phone, laptop…).
# Starts Postgres, applies migrations, builds the frontend when its sources changed, then serves on port 8000.
# Other devices need the access key in the link this prints; this machine does not, except with a tunnel.
#   scripts/serve-lan.sh [--port 8000] [--tunnel]
set -euo pipefail
cd "$(dirname "$0")/.."

docker compose up -d --wait db >/dev/null
.venv/bin/alembic upgrade head

if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/*.html frontend/package.json -newer frontend/dist/index.html -print -quit)" ]; then
  echo "Building the frontend…"
  npm --prefix frontend run build >/dev/null 2>&1 || npm --prefix frontend run build
fi

if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
  echo "Note: the ufw firewall is on. If other devices can't connect: sudo ufw allow from 192.168.0.0/16 to any port 8000 proto tcp"
fi

exec .venv/bin/python -u -m backend --lan "$@"
