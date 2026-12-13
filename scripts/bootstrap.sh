#!/usr/bin/env bash
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
python3.11 -m venv "$repo/backend/.venv"
"$repo/backend/.venv/bin/python" -m pip install --upgrade pip
"$repo/backend/.venv/bin/python" -m pip install -e "$repo/backend[dev]"
npm --prefix "$repo/frontend" install --cache "$repo/.npm-cache"
echo 'Copy .env.example to .env, set local secrets, then run scripts/dev.sh.'
