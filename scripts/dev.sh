#!/usr/bin/env bash
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python="$repo/backend/.venv/bin/python"
if [[ ! -f "$repo/.env" ]]; then echo 'Create .env and set local secrets first.' >&2; exit 1; fi
"$python" -m alembic -c "$repo/backend/alembic.ini" upgrade head
"$python" -m uvicorn app.main:app --app-dir "$repo/backend" --host 127.0.0.1 --port 8000 &
backend_pid=$!
frontend_pid=""
trap 'kill "$backend_pid" "$frontend_pid" 2>/dev/null || true' EXIT INT TERM
npm --prefix "$repo/frontend" run dev -- --host 127.0.0.1 &
frontend_pid=$!
wait -n "$backend_pid" "$frontend_pid"
