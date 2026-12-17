# NexusRAG Edge AI

An offline-first, local knowledge and incident assistant for small teams. It keeps document originals, embeddings, search indexes, and chat records on the machine running the app. A local Ollama model selects from authorized passages. The server displays the source text with citations and rejects invalid selections.

This repository is a production-oriented prototype, not a security certification. See [Security](docs/SECURITY.md) and [Windows setup](docs/WINDOWS_SETUP.md) before indexing private material.

## Start on Windows

[Start here](START-HERE.md) for a browser-only account setup and a 90-second interview demo. Open Ollama, double-click **Prepare-Models.cmd** once while online, then double-click **Open-NexusRAG.cmd**. Use **Stop-NexusRAG.cmd** to shut down. Use **Set-New-Account.cmd** for a private installation with an existing owner.

The compiled ZIP needs Python 3.11 x64 with the Windows py launcher and Ollama. A source checkout also needs Node.js 24. No credentials, model weights or private documents are bundled.

## Developer setup (Windows PowerShell)

Requirements: Python 3.11 x64, Node.js 20.19+ (tested design target; current frontend uses Vite 8), and optionally Ollama. GitHub Actions validates the backend test suite, frontend production build, and Chromium UI smoke using synthetic API fixtures. Real-model performance and user-device compatibility require local verification.

```powershell
Set-ExecutionPolicy -Scope Process Bypass
./scripts/bootstrap.ps1
Copy-Item .env.example .env
./scripts/new-secrets.ps1
./scripts/dev.ps1
```

Set the generated values in `.env`. In another terminal, run `ollama pull qwen2.5:1.5b-instruct-q4_K_M` and `ollama serve`. For the optional Balanced profile, use `qwen2.5:3b` only after reviewing its distinct Qwen license terms. The Lite model registry reports a 986 MB download; downloaded model files are not included here. Initial package and model downloads need internet. After they are cached, ordinary search and inference use localhost services.

Open <http://127.0.0.1:5173>. First run: create your owner with a name, email and password (6+ characters), and enter the short one-time code printed by `scripts/dev.ps1` or shown by `./scripts/show-setup-code.ps1`. The code is derived from the existing strong local secret; there is no need to paste the long token from `.env`. Legacy long tokens still work. Setup is available only on localhost before an owner exists. Nothing is seeded with fake usage counts or credentials.

## Compiled local release (Windows)

For a normal local deployment, stop development services, build once, and run FastAPI with the compiled React assets on the same loopback origin. See [Local release and validation gates](docs/LOCAL_RELEASE.md). This removes the need for a running Vite development server.

Forgot your password? Optional email OTP recovery is available after the one-time [email setup](docs/PASSWORD_RECOVERY.md). It does not send documents or AI prompts to a mail provider.

## Open your existing workspace without typing a password

For a private single-user Windows installation, after building and migrating the database, run `./scripts/start-workspace.ps1`. It explicitly trusts the local OS operator, opens the default browser with a 90-second one-use launch grant for the sole active owner, and preserves normal authenticated API sessions. No email, password or internet is required for launch. Do not use this mode on a shared/untrusted Windows account. Stop with Ctrl+C; use the same launcher again after logout or session expiry. Normal `start-release.ps1` retains the login flow. See [Local workspace mode](docs/LOCAL_WORKSPACE.md).

## Development commands

```powershell
# Backend, from repository root
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# Frontend, from repository root
cd frontend
npm.cmd install
npm.cmd run dev -- --host 127.0.0.1

# Requested verification commands
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q
cd frontend
npm.cmd run typecheck
npm.cmd run build
```

Configuration is in `.env.example`. API docs are at `/docs`; endpoint notes and examples are in [API.md](docs/API.md). Architecture and workflow are in [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Linux/macOS shell

Python 3.11 and Node.js 20.19+ are required. From the repository root:

```sh
python3.11 -m venv backend/.venv
backend/.venv/bin/python -m pip install -e 'backend[dev]'
npm --prefix frontend install --cache .npm-cache
cp .env.example .env
# Generate strong random values locally for NEXUS_SECRET_KEY and NEXUSRAG_BOOTSTRAP_TOKEN.
backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
backend/.venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
# In a second terminal:
npm --prefix frontend run dev -- --host 127.0.0.1
```

## What is included

- Cookie-based login, first-run owner bootstrap, CSRF checks, knowledge-base membership roles, audit records, and document visibility checks.
- PDF, DOCX, Markdown, text, and CSV extraction with page, heading, paragraph, or row references; upload size/type checks; a durable single-job queue.
- BGE-small embeddings, persistent FAISS CPU indexes with a NumPy exact-search fallback, SQLite FTS5, reciprocal rank fusion, and optional MiniLM reranking.
- Local Ollama generation, bounded one-retry query refinement for complex questions, source-only prompts, verified citation IDs, and evidence-based abstention.
- Chat history, incident advice, benchmark runs over labeled synthetic fixtures, health/model status endpoints, and a responsive React interface.

The model weights are not bundled. The user must download them explicitly. No generated answers are substituted when Ollama is missing.

## Limits and verification status

See [release validation](docs/RELEASE_VALIDATION.md) for the current local test run, the 31-question benchmark and its limitations. Earlier reports describe older revisions.

## Interview summary

“NexusRAG Edge is a private, local-first knowledge assistant for support and operations teams. It parses source-aware documents, combines dense and keyword retrieval, filters candidates by access before reranking, and uses a small local model to answer with verifiable citations or abstain. The design keeps one constrained worker and SQLite/FAISS on the workstation, then measures retrieval and system behavior instead of promising numbers.”

Demo checklist: bootstrap the owner; upload the synthetic deployment runbook; ask about a 503 after deploy and open its cited source; ask an unsupported question; inspect membership restrictions; run the labeled benchmark and see actual measured values; stop Ollama and confirm search remains available while generation reports a local-model error.

## Model/package notes

The configured Lite model is `qwen2.5:1.5b-instruct-q4_K_M` (Qwen2.5 1.5B Instruct; Apache-2.0 for the 1.5B release). BGE `BAAI/bge-small-en-v1.5` is MIT. The optional `cross-encoder/ms-marco-MiniLM-L6-v2` is Apache-2.0. These are upstream/model-card licenses; model repackaging and distribution terms still need to be checked when redistributing downloaded artifacts. See [MODEL_OPTIMIZATION.md](docs/MODEL_OPTIMIZATION.md).

## Automated verification (GitHub Actions)

GitHub Actions runs backend pytest, frontend TypeScript/production build, and a Chromium UI smoke test with mocked local API replies. The UI smoke intentionally delays a stale knowledge-base list response to prevent regression of the create-workspace race. It also confirms navigation and the Documents uploader render. Mocked UI testing does **not** replace the isolated real Ollama + PDF/FAISS/FTS5 acceptance test documented in `scripts/acceptance.py`.

For existing Windows users, `scripts/dev.ps1` makes an online, integrity-checked SQLite snapshot in `data/backups/` before applying database migrations. See `docs/WINDOWS_SETUP.md`. Source and tests can pass CI without proving production security, 8 GB RAM performance, GPU speed, or user-device integration.

### Owner credential replacement and guest demo

Change the existing owner's email and password without deleting the account using `scripts/change-owner-credentials.py` in your private terminal. The normal sign-in screen also includes an isolated, read-only Guest demo. See [Owner and guest access](docs/OWNER_AND_GUEST.md).


## Interview-day quick reference

For a concise, reproducible walkthrough, follow [START-HERE.md](START-HERE.md) and keep [the interview guide](docs/INTERVIEW_GUIDE.md) open. Use only the synthetic files in `demo_data/`; do not put company, customer, or personal documents into an interview machine.

Before presenting, verify:
- The app opens on localhost and the owner can sign in.
- The local Ollama model is present and reports ready.
- The synthetic runbook reaches **Indexed**.
- A supported 503 question returns a source the interviewer can open.
- The deliberately unsupported MOON-999 question abstains.
- Search-only still works with generation unavailable, if you choose to demonstrate that distinction.

Numbers in the release report come from a small synthetic fixture, not a production corpus. Explain that limitation rather than presenting them as general accuracy.
