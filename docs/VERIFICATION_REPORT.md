# NexusRAG Edge AI — Verification Report

Historical notes. See the [Windows double-click setup and demo](../START-HERE.md) and [current test results](RELEASE_VALIDATION.md).

Date: 2026-12-13. Verification used the existing Windows environment. No secrets, live user documents, or current database rows were exposed. No migration was applied to the existing database.

## Results

| Component | Status | Evidence |
|---|---|---|
| Existing backend process tree | PASS | PID 2724 parent; PID 10056 child and listener on 8000. Left both running. |
| Existing SQLite integrity | PASS | Read-only `PRAGMA integrity_check` returned `ok`. |
| Existing Alembic revision | FAIL | Database revision is `0001_initial`; code head is `0002_revoked_sessions`; table `revoked_sessions` is absent. Existing database was not migrated. |
| Backend tests | PASS | 20 passed, 0 failed, 0 skipped; one PyMuPDF `fitz` deprecation warning. Includes the new Windows RSS regression test. |
| Frontend typecheck | PASS | `npm.cmd run typecheck`, exit 0. |
| Frontend production build | PASS | `npm.cmd run build`, exit 0; Vite 8.4.1 built 2,213 modules. |
| Ollama service | PASS | Local `/api/tags` returned HTTP 200. |
| Qwen2.5 1.5B Q4 | PASS | Exact configured tag is installed (986,061,892 bytes); local chat inference returned `LOCAL_INFERENCE_OK`, 5 generated tokens. |
| BGE-small embedding | PASS | Existing cache loaded with offline mode from repository-root context; shape `(1, 384)`, normalized vector norm `1.0`. |
| Isolated RAG integration | PASS | 12 checks passed: real PDF parsing/indexing, FTS5, FAISS, real Qwen answer, citation page/source, unsupported-question abstention, private access isolation, conversation isolation, restart persistence, and deletion invalidation. |
| 31-query retrieval evaluation | PASS | Four retrieval methods completed; values below. Metrics are synthetic fixture measurements, not production accuracy. |
| Real answer quality sample | PARTIAL | One query per mode; dense, hybrid, and adaptive supported the answer and passed deterministic citation/quote checks. The single reranked sample abstained incorrectly. Too small for general conclusions. |
| Browser UI acceptance | FAIL | Initial setup and knowledge-base creation passed; timed out after navigating to Documents while the UI still showed the empty-knowledge-base onboarding state. |
| Git secret/data exclusions | PASS | `.gitignore` excludes `.env`, `data/`, `*.db`, `*.sqlite*`, `*.index`, `models/`, `node_modules/`, and `dist/`. |
| Full 31-query generated-answer benchmark | NOT TESTED | Started but stopped after two dense queries; first answer took about 25 seconds. Full retrieval evaluation did complete. |
| GPU acceleration / hardware performance claims | NOT TESTED | Benchmark explicitly used CPU (`LLM_NUM_GPU=0`); no GPU inference claim is made. |
| CI workflow | NOT TESTED | Workflow exists; no hosted CI run was inspected. |

## Exact commands and outcomes

- Read-only database inspection: `backend/.venv/Scripts/python.exe` with SQLite URI `mode=ro`; `PRAGMA integrity_check` → `ok`; revision → `0001_initial`; no `revoked_sessions` table. Code migration `backend/migrations/versions/0002_revoked_sessions.py` adds that table. No migration command was run against `data/nexusrag.db`.
- Backend suite, from `backend`: `\.venv\Scripts\python.exe -m pytest tests -q` → initially 19 passed; after regression fix 20 passed, 0 failed, 0 skipped, 1 warning.
- Frontend, from `frontend`: `npm.cmd run typecheck` → exit 0; `npm.cmd run build` → exit 0.
- Local inference: Python `httpx` POST to configured localhost Ollama `/api/chat` with configured Qwen tag → HTTP 200, response `LOCAL_INFERENCE_OK`.
- Embedding: Python call to `app.retrieval.embeddings.encode` with `MODELS_OFFLINE=true` → `(1, 384)`, norm `1.0`. Running from `backend/` initially looked in `backend/data/model-cache` and failed; running with repo root as working directory loaded the present cache. No model was downloaded.
- RAG integration: `backend/.venv/Scripts/python.exe scripts/acceptance.py --port 8011` → PASS. Isolated report: `data/acceptance/20261213-180757/report.json`.
- Full fixture retrieval and small generation sample: `backend/.venv/Scripts/python.exe scripts/benchmark.py --generation-limit 1` → PASS. Isolated report: `data/acceptance/20261213-181155/report.json`.
- First benchmark attempt: `--generation-limit 31` failed with HTTP 500 in evaluation RSS collection. Isolated trace showed `ctypes.ArgumentError: OverflowError: int too long to convert` in `process_rss_mb` on Windows.
- Browser run 1 failed because Vite 8 refused a second dev server due to the active project lock; CLI’s Unicode error then caused a Windows console encoding exception.
- Browser run 2, after harness fix, passed owner setup and knowledge-base creation but failed waiting for the Documents upload state. Isolated report: `data/acceptance/20261213-181545/report.json`; frontend/backend logs are adjacent.

## Retrieval metrics (31 synthetic questions)

The fixture labels 28 answerable questions and 3 missing-answer questions. Recall/MRR exclude missing questions; Precision@5 uses five result slots. Retrieval latency includes embedding work and runs on this machine.

| Mode | Recall@5 | Recall@10 | Precision@5 | MRR@10 | p50 ms | p95 ms | Missing-query abstention |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dense | 1.0000 | 1.0000 | 0.2000 | 0.8244 | 20.767 | 80.485 | 1.0000 |
| Hybrid | 1.0000 | 1.0000 | 0.2000 | 0.8810 | 5.899 | 7.053 | 1.0000 |
| Hybrid with reranker | 1.0000 | 1.0000 | 0.2000 | 0.9583 | 387.150 | 449.433 | 1.0000 |
| Adaptive | 1.0000 | 1.0000 | 0.2000 | 0.8810 | 9.807 | 16.417 | 1.0000 |

These unusually high recall results apply only to the small synthetic fixture and labeled uploaded files. Precision reflects the top-five denominator. They are not estimates of real-world retrieval quality.

## Real generation sample and resources

The generation benchmark tested the first fixture question once per mode. Exact quote support and citation URL validity are deterministic checks, not human semantic review.

| Mode | Reference-term coverage | Correct abstention | Citation valid | Exact quote support | Latency ms | Tokens/sec |
|---|---:|---:|---:|---:|---:|---:|
| Dense | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 9,694 | 13.554 |
| Hybrid | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 19,640 | 13.566 |
| Hybrid with reranker | 0.0000 | 0.0000 | Not measured (abstained) | Not measured (abstained) | 39,183 | 13.512 |
| Adaptive | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 18,325 | 13.405 |

The reranked row should be investigated with additional queries; one observation is insufficient to characterize the mode. The benchmark’s 0.5-second sampled backend-tree plus Ollama peak RSS was 451.09 MiB; evaluation endpoint backend RSS was 418.8 MiB. These are machine- and run-specific, not capacity guarantees. First-token latency and human-reviewed answer correctness were not measured.

## Defects found and fixes

1. **Windows evaluation HTTP 500:** `GetProcessMemoryInfo` had no ctypes argument signature, so its process handle overflowed on 64-bit Windows. Fixed by setting `argtypes` and `restype` in `backend/app/api/routes.py`; added `test_process_memory_measurement_on_current_platform` in `backend/tests/test_regressions.py`. The 20-test suite passes and the benchmark subsequently completed.
2. **Browser harness Vite startup:** the active Vite process lock prevented a second Vite dev server. Added `--bypass-lock`, a listener readiness loop, and ASCII-safe error formatting in `scripts/browser-acceptance.py`. This resolved the lock and startup race; a separate empty-knowledge-base UI state timeout remains.

## Git and data safety

- Branch `main`; no commits and no configured remote. All repository files show untracked; no remote synchronization can be assessed.
- Repository ownership required `git -c safe.directory='D:/NexusRAG AI'` for read-only Git inspection. No global Git config was changed.
- `.gitignore` excludes environment secrets, local data and databases, uploaded files (under `data/`), vector indexes, model caches/weights, frontend dependencies, and build output.
- Recommended first local commit: inspect `git status --short --untracked-files=all`, check for credentials/private data, stage only reviewed source, docs, tests, scripts, lockfiles, `.env.example`, and CI files. Confirm `.env`, `data/`, model artifacts, and local DB files are absent from the staged diff. No commit or push was made.

## Remaining work

1. Back up the existing database and apply/review the additive Alembic migration to `0002_revoked_sessions`; verify session logout/revocation against that database. This audit did not alter the database.
2. Diagnose the browser Documents state after knowledge-base creation and complete browser upload/chat/source-view acceptance.
3. Investigate reranked generation abstention across a representative synthetic sample.
4. Run a longer real-generation benchmark when the user accepts the runtime cost; review semantic correctness manually.
5. Expand security checks for roles, private/shared visibility, and all source endpoints.
6. Clarify the Uvicorn parent/system-Python child relationship and verify the normal Windows launcher lifecycle.
7. Add no production-readiness claim until migration, security, and broader evaluations are reviewed.
