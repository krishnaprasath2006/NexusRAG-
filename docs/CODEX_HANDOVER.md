# NexusRAG Edge AI — Codex Handover

Audit continuation: 2026-12-13. This report separates source evidence, runtime checks, and prior-session claims. No credentials or user document contents are included.

## Project overview

Offline-first local knowledge and incident assistant using FastAPI, React/Vite, SQLite/FTS5, FAISS, FastEmbed BGE-small, LangGraph, and optional local Ollama generation. The intended model is `qwen2.5:1.5b-instruct-q4_K_M`. The application is a prototype and has not been security-certified.

## Architecture

- FastAPI API under `/api/v1`; Vite serves the React client and proxies `/api` to the backend.
- SQLite stores users, knowledge bases, memberships, documents, chunks, chat, audit, and evaluation records. Alembic migrations define the schema; FTS5 provides sparse search.
- A bounded worker parses uploads, chunks source-aware text, generates embeddings, updates FTS, and writes FAISS snapshots. Search applies visibility checks and reciprocal rank fusion before optional reranking.
- Ollama receives authorized passages and returns source quotes. The server validates citation IDs and exact quotes; it does not prove semantic entailment.
- Source evidence: `backend/app/`, `backend/migrations/`, `frontend/src/`, `docs/ARCHITECTURE.md`.

## Completed and verified

- Source implementations exist for authentication, knowledge-base membership, ingestion, retrieval, chat, incident assistance, local generation, evaluation routes, and Windows scripts.
- Backend test suite: 20 passed after fixing Windows process RSS measurement; one PyMuPDF deprecation warning remains.
- Frontend TypeScript check and production build pass.
- Isolated real-model acceptance test passed: owner bootstrap, PDF ingestion, 384-dimensional embeddings, FTS5, FAISS snapshot, grounded Qwen answer, PDF citation resolution, unknown-question abstention, private-document and conversation isolation, restart persistence, deletion invalidation.
- Ollama responds; configured Qwen tag is installed and completed a real inference. BGE-small embeds offline from the existing cache when run from the repository root.
- Live Vite, API live/ready, OpenAPI, and Ollama endpoints responded during verification.
- Full 31-query retrieval fixture completed for dense, hybrid, hybrid+reranker, and adaptive modes; see `docs/VERIFICATION_REPORT.md`.

## Partially verified or unverified

- Database `data/nexusrag.db` is readable and passes SQLite `integrity_check`, but is at Alembic revision `0001_initial`; repository head is `0002_revoked_sessions`. The existing database lacks `revoked_sessions`, a table used by current session-revocation code. No migration was run against the existing database.
- Browser UI acceptance passed initial owner setup and knowledge-base creation, then timed out on the Documents upload state. Full UI workflow remains unverified.
- Real answer benchmark ran one query per mode after the full four-mode retrieval evaluation. Dense, hybrid, and adaptive samples were supported; the one reranked sample unexpectedly abstained. This small sample is not a quality estimate. A 31-query generation run was stopped because one answer took about 25 seconds.
- No complete 31-query real-generation quality evaluation, production security review, GPU acceleration measurement, or target-hardware performance test was completed.
- CI workflow exists, but no CI run result is available.

## Process and application state

- Two Uvicorn PIDs observed: PID 2724 is the parent and PID 10056 is its child. PID 10056 owned port 8000; the child command used the system Python 3.11 executable while the parent used `backend/.venv`. This is a parent/child process tree, not evidence of two independent listeners. Neither process was terminated.
- At audit time, frontend `/` and API live/ready/OpenAPI responded HTTP 200; Ollama `/api/tags` responded HTTP 200.
- Current database readiness route reported ready despite its older schema revision; its health check only verifies the Alembic version table exists. Treat auth revocation persistence as unready until the migration is reviewed and applied safely.
- Runtime artifacts and synthetic reports are under ignored `data/`; no local user data was deleted.

## Git state

- Branch `main`, no commits, no configured remote. Repository source files are untracked; there is no commit history or synchronization state to report.
- Git required a command-scoped `safe.directory` override because repository ownership differed from the current user. Global Git configuration was not changed.
- `.gitignore` excludes `.env`, `data/`, databases, FAISS indexes, model directories, and frontend dependencies/build output. Review `git status` and the proposed files before an initial commit. Never stage `.env`, `data/`, model weights, user uploads, caches, or local databases.

## Fixes made during verification

- `backend/app/api/routes.py`: declared Windows `GetProcessMemoryInfo` argument and return types, preventing 64-bit handle overflow in memory reporting.
- `backend/tests/test_regressions.py`: added a current-platform RSS regression check.
- `scripts/browser-acceptance.py`: added Vite `--bypass-lock`, waits for the test frontend listener, and formats Unicode CLI errors safely on Windows.
- The browser flow still times out after knowledge-base creation; see verification report. The existing user database was not migrated or modified.

## Prioritized remaining work

1. **P0 — Schema compatibility:** back up and review the existing SQLite database, then apply Alembic head (`0002_revoked_sessions`) using the documented procedure. Verify the revision and logout/token-revocation behavior without losing data.
2. **P1 — Browser acceptance:** investigate why Documents still renders the empty-knowledge-base onboarding state after UI knowledge-base creation; fix the UI or harness only after locating the cause, then rerun full browser acceptance.
3. **P1 — Reranker answer behavior:** investigate the single advanced-mode sample that abstained despite the labeled query being answerable. Repeat representative supported and unsupported cases before changing ranking or evidence thresholds.
4. **P2 — Full generation evaluation:** run 31 real generations per desired mode on suitable hardware, or explicitly scope one/few modes; report latency, exact-quote support, citation validity, and human-reviewed correctness separately.
5. **P2 — Security coverage:** extend isolated tests across editor/viewer/owner/admin operations and private/shared source previews.
6. **P3 — Runtime ownership:** clarify why the current launcher yields a system-Python Uvicorn child under a venv-Python parent and verify the intended dev script lifecycle.
7. **P3 — Git baseline:** review ignored/untracked files and prepare a safe initial commit locally. No remote exists; do not publish without authorization.

## Recommended starting point

Start with `docs/VERIFICATION_REPORT.md`. First resolve the existing database’s `0001_initial` versus `0002_revoked_sessions` mismatch with a backup and controlled additive migration; then debug the browser Documents state. Keep all subsequent integration checks in timestamped `data/acceptance/` runs and preserve the existing user database.
