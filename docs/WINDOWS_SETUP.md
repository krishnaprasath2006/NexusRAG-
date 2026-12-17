# Windows setup

See the [Windows double-click setup and demo](../START-HERE.md) and [current test results](RELEASE_VALIDATION.md).

## Requirements

- Windows 10/11 x64, Python 3.11 x64, and Node.js 20.19 or newer.
- Optional: current Ollama for local generation.
- Around 2 GB free for Lite model weights and embedding cache, plus room for packages, source files, and index snapshots. This is a planning estimate, not an 8 GB RAM guarantee.

## Native PowerShell install

Open PowerShell in the repository folder:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
./scripts/bootstrap.ps1
Copy-Item .env.example .env
./scripts/new-secrets.ps1
./scripts/dev.ps1
```

The first command is only for the current PowerShell process. Bootstrap installs Python dependencies and frontend packages, including FAISS CPU and FastEmbed. `new-secrets.ps1` stores strong random values only in ignored `.env`. New installations can use a short `XXXXXX-XXXXXX` first-owner code instead of pasting the long secret. `scripts/dev.ps1` shows this code when first starting an uninitialized install, and `./scripts/show-setup-code.ps1` can show it from the project folder. Setup is restricted to localhost, accepts a 6+ character owner password, and allows only five incorrect code attempts before a temporary lockout. Keep setup codes private. The dev script runs the Alembic migration and starts API/Vite as hidden processes. Before upgrading an existing installation, stop its running backend and back up `data/nexusrag.db` (including the WAL state; use SQLite's online backup API if the database is live). The backend now refuses to start on an outdated or missing revision instead of running with broken session-revocation tables. `/api/v1/health/ready` reports current and expected revisions, with `degraded` status when they differ. Logs go to `data/logs`; stop them with `./scripts/stop.ps1`.

For local generation, install Ollama separately, then run in a terminal:

```powershell
ollama pull qwen2.5:1.5b-instruct-q4_K_M
ollama serve
```

Search and ingestion can run without Ollama. Answer generation reports a clear unavailable error until the local tag is present and serving on `127.0.0.1:11434`.

## Linux/macOS shell

Python 3.11 and Node 20.19+ are still required. The current default backend and browser host are loopback:

```sh
python3.11 -m venv backend/.venv
backend/.venv/bin/python -m pip install -e 'backend[dev]'
cd frontend && npm install && cd ..
cp .env.example .env
# Generate and fill NEXUS_SECRET_KEY and NEXUSRAG_BOOTSTRAP_TOKEN with a local secret generator.
backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
# In another terminal:
cd frontend && npm run dev -- --host 127.0.0.1
```

## Offline operation and troubleshooting

- Complete package installation and `ollama pull` once while online. Keep the FastEmbed and Ollama caches on disk. Then disconnect the network and test search and inference.
- If the API stops at startup, check `data/logs/backend-error.log`, `.env`, and the SQLite migration command. The backend requires a random 32-character `NEXUS_SECRET_KEY`.
- If first-run setup shows an incorrect code, run `./scripts/show-setup-code.ps1` from the project root. If there is no valid secret on a **new** installation, run `./scripts/new-secrets.ps1`, restart the API and try again. Do **not** regenerate existing installation secrets after accounts have been created: this invalidates sessions. First-run setup is available only while the user table is empty.
- If document indexing fails, check the per-file job message, file size, file type, and whether the PDF has selectable text. OCR is intentionally disabled.
- If search reports the embedding model is not ready, connect once to download `BAAI/bge-small-en-v1.5`, then restart with model caches available.
- If generation reports Ollama unavailable, run `ollama list`, check the exact model tag, and verify the local service is listening. Do not change it to a network-hosted endpoint.
- The hosted agent workspace used to assemble this repository had no working Python interpreter, no Ollama/browser installation, and no permission to query physical laptop hardware; these steps must be verified on the target Windows machine.

## Upgrading an existing SQLite database safely

From the repository root, stop the NexusRAG backend first. The Windows launcher now calls `scripts/backup-and-migrate.py` before it starts the API; it creates a verified, timestamped SQLite online-backup snapshot in `data/backups/` and applies Alembic head only after backup succeeds. It preserves the original file and any existing WAL state. On failure it leaves the backup available and exits with an error.

For an explicit upgrade, run `backend/.venv/Scripts/python.exe scripts/backup-and-migrate.py`. If the database is new, no backup is needed. To make a backup without migrating, use `--backup-only`. Never edit or delete an older `.db` or its `-wal` file manually; only restore while the backend is stopped. Always test a restore on a *copy* first.

The GitHub Actions browser smoke tests use mocked API responses and do not prove a Windows Ollama integration works. Run `scripts/acceptance.py` and `scripts/browser-acceptance.py` on the actual Windows machine after installing the model and browser tool. They use isolated synthetic test databases.
