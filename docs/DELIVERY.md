# NexusRAG Edge AI — Final delivery and verification checklist

Updated: December 13, 2026.

## What is in the repository
- Full FastAPI API: local cookie sessions with Argon2id, revocation, CSRF, KB membership roles, private-document ACL checks, audit, ingestion jobs, indexing, chat, incident assistance, evaluations, and health endpoints.
- React/Vite frontend: login/bootstrap, dashboard, Documents upload/jobs, cited chat, incidents, evaluations, members/access, and settings.
- Local RAG: PDF/DOCX/MD/TXT/CSV parsing; BGE-small embeddings; FAISS, SQLite FTS5, hybrid RRF; optional ONNX reranker; LangGraph bounded refinement; local Ollama generation with exact evidence quotes, citations and abstention.
- Windows/PowerShell scripts, Alembic revisions, synthetic fixtures, tests, Docker-free local quickstart and documentation.

## Automated checks performed on GitHub Actions
- Backend: 26 pytest tests passed, 2 non-fatal dependency warnings on commit `197c142d152effc4bce1968bcd5a88c3019886b7`.
- Frontend: `npm run typecheck && npm run build` succeeded.
- Chromium: first-run owner, intentional delayed stale-KB request, KB creation, Documents, chat, incidents, settings and no JavaScript exceptions passed with synthetic API replies.
- Browser smoke exercises the real React app and Chromium, **but mocks the API**; it is not a real Ollama/FAISS test.
- Isolated previous Windows real-model/PDF acceptance and retrieval measurements are in `docs/VERIFICATION_REPORT.md`. They apply to that runtime only; they were not repeated after the current changes.

## Safely set up on Windows
Open PowerShell in the repository:
```powershell
Set-ExecutionPolicy -Scope Process Bypass
./scripts/bootstrap.ps1
# On a fresh install only, if .env does not already exist:
Copy-Item .env.example .env
./scripts/new-secrets.ps1
# Download local inference weights once while online:
ollama pull qwen2.5:1.5b-instruct-q4_K_M
./scripts/dev.ps1
```
Open `http://127.0.0.1:5173`. If the existing Windows installation has credentials and data, **do not overwrite .env or remove data/**. The dev launcher performs a verified SQLite online backup before Alembic upgrades, to `data/backups/`. Stop the existing backend first, inspect the backup and run `scripts/doctor.ps1` if there are process/port conflicts.

## Final local verification
```powershell
./scripts/test.ps1
./scripts/doctor.ps1
./backend/.venv/Scripts/python.exe scripts/acceptance.py
# Optional interactive browser E2E, requires agent-browser and its Chromium install:
./backend/.venv/Scripts/python.exe scripts/browser-acceptance.py
```

Run the acceptance script from the repository root so its isolated test database and cache paths resolve correctly. Acceptance generates only synthetic data under ignored `data/acceptance/` and does not replace the existing user DB.

## Open verification boundaries
- Real Ollama/generation behavior *after these edits* on the owner's Windows computer is not independently verified from the GitHub-hosted runner.
- 8 GB RAM CPU profile, optional RTX 3050 GPU offloading and 31-query full generated-answer benchmark have not been completed on the target PC.
- Browser acceptance with real backend/model remains separate from the mocked CI browser smoke.
- Security tests and protections are useful but do not replace a professional penetration test or encryption-at-rest assessment.
- The optional reranker has one previously reported answer-generation false abstention; more real-model samples are required to determine if retrieval thresholds need tuning.

Keep user document data and secrets out of commits. See `docs/SECURITY.md`, `docs/WINDOWS_SETUP.md`, and `docs/VERIFICATION_REPORT.md`.
