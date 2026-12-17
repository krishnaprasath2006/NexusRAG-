# NexusRAG Edge AI — local release candidate

See the [Windows double-click setup and demo](../START-HERE.md) and [current test results](RELEASE_VALIDATION.md).

Target: a single-machine, offline-first Windows installation with 8 GB RAM and CPU-first local Ollama. This is not a public SaaS deployment, security certification, or assertion of production verification. Existing owner data and secrets remain untouched by the new scripts.

## Verified baseline and outstanding gates

Owner-provided Windows logs from December 14–15, 2026 reported 32 tests on GitHub revision f81aa6d, and later 35 tests with uncommitted local accessibility edits; 12/12 real RAG and 11/11 real browser acceptance checks passed. These are historical host results, not verification of the new release candidate. The uncommitted local changes are not included here; preserve and reconcile them separately.

GitHub CI covers pytest, a frontend build, Windows backup handling and Chromium with synthetic API fixtures. Real model quality, offline operation, mobile usability with real backend, resource measurements, backup/restore rehearsal, dependency/security review and release runtime verification must be repeated on the intended PC. A passing CI run cannot replace them.

## Run the compiled local release

1. From the repository root, stop the existing development services using scripts/stop.ps1. Do not kill unrelated processes or start two instances against the same database.
2. Keep .env, uploads, indexes, and all existing databases. Make a verified backup before updating an existing database. Use the existing scripts/backup-and-migrate.py only when you intend to apply migrations.
3. Build frontend: cd frontend; npm.cmd run build; cd ..
4. Ensure Ollama is running and the configured Qwen/embedding weights are already cached. Run scripts/start-release.ps1. Open http://127.0.0.1:8000 (or configured BACKEND_PORT). The server serves the compiled UI and API on one origin, without Vite. Stop with Ctrl+C.
5. If a schema is missing/outdated, startup refuses it. The launcher does not migrate or create credentials. For first owner setup use scripts/show-setup-code.ps1.

This launcher forces the offline model profile and binds to localhost. It expects the normal local HTTP cookie configuration, not APP_ENV=production (which requires Secure cookies and HTTPS). Do not change bind or expose Ollama or this service externally. Browser origin/port changes may require signing in again.

## Test and benchmark

From the project root in normal Windows PowerShell:
```powershell
.\scripts\release-check.ps1
.\scripts\benchmark.ps1 -GenerationLimit 3
```

The release check runs existing pytest/build, isolated real RAG acceptance, and real-browser acceptance using the compiled production assets served by FastAPI (requires agent-browser). Reports remain under data/acceptance. The benchmark is isolated, CPU-only, and can be expensive. The default Lite run leaves the reranker disabled and includes a labeled missing-answer query when sampling at least two questions. Use -EnableReranker only if its optional model is cached and resources permit. The report includes p95 end-to-end answer latency, sampled backend/Ollama RSS and minimum available system RAM. For full coverage use GenerationLimit 31, only when resources permit. Inspect measured metrics and per-query outcomes; a completed benchmark does not establish quality or latency targets were met. Avoid simultaneously using the normal app and benchmark to get interpretable memory measurements.

## Release acceptance checklist

- [ ] Reconcile the local Codex accessibility edits and review the modified .env.example for secrets before publishing. Never commit private configuration or acceptance data.
- [ ] Run release-check on the exact final Git revision, retain both JSON reports.
- [ ] Open compiled release UI, verify setup/sign-in, upload, real chat/citation and sign-out. Verify mobile at 390px and 320px and tablet at 768px.
- [ ] Measure CPU-only memory and p50/p95 latency on the target laptop under realistic documents and repeated inference. Set acceptable response times with the intended users and investigate failures, not just averages.
- [ ] Verify operation offline with pre-cached dependencies/models, without altering machine-wide firewall or interrupting other apps.
- [ ] Make and verify backup copies of SQLite, uploads, and configuration; rehearse restoring into a separate directory with isolated settings, including rebuilding retrieval indexes if necessary. Never restore over live data.
- [ ] Review dependency advisories with a current vulnerability database, filesystem permissions and OS disk encryption. Inspect authorization and session protections; arrange independent security review before confidential or shared use.
- [ ] Document unresolved limits, including extractive answer quality, rate limits resetting on restart, model availability, and no public-network support.

Classify as READY FOR LOCAL DEMO until target-host release and operational gates are passed. A production candidate is not a production-verified deployment.
