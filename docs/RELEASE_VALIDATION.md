# Desktop release validation | 17 December 2026

Scope is a private, loopback-only workstation. The results below are from an isolated Linux x64 environment using Python 3.12.16, Node 24.24.0, Chromium, local SQLite and synthetic files. The model checks used cached weights, local Ollama and offline model settings. The Python test environment blocked external connections during those checks. No personal account was reset.

| Check | Observed result |
| --- | --- |
| Backend pytest | 82 passed, including concurrent first setup, session invalidation, stale sources and occupied ports |
| Windows file handle regression script on Linux | SQLite WAL snapshot and verification passed |
| Frontend | Clean npm install, TypeScript check, production build and Chromium smoke with synthetic API responses passed |
| Real PDF acceptance | 12 checks passed including BGE, FTS5, FAISS, Ollama, citation page, missing evidence, access isolation, restart and deletion |
| Compiled desktop with real API and models | 42 checks passed including first setup, upload, source viewer, search, 6-character credential replacement, old login/session rejection, guest isolation, backup restore and graceful shutdown |
| Layout | Seven pages at 1280, 768, 390 and 320 pixels with no horizontal document overflow or uncaught browser exceptions |
| Dependency checks | pip check passed. npm audit and pip-audit of the installed Python package versions reported no known vulnerabilities at scan time. This covers the scanned versions only. |

## Reproducible small-corpus benchmark

The benchmark used five synthetic files from demo_data, BGE-small-en-v1.5 on CPU, FTS5, FAISS and local qwen2.5:1.5b-instruct-q4_K_M via Ollama. It used two model threads, an embedding cache warmed during ingestion, no optional reranker and 31 labeled queries. The model chooses passage IDs. The server restricts answers to source spans and verifies references.

| Hybrid measure | This run |
| --- | ---: |
| Labeled source present in top five | 28 of 28 answerable queries |
| MRR@10 | 0.881 |
| Missing-answer questions declined | 3 of 3 |
| Returned answers with a valid citation and supported quotation | 28 of 28 |
| Average coverage of expected terms | 92.86% |
| Median end-to-end time | 2.77 s |
| 95th percentile end-to-end time | 3.56 s |
| Sampled peak backend and Ollama RSS | 1,801 MiB |

Two selections missed expected terms on deployment revision and notification attempts. A faithful quote can still be incomplete or irrelevant. Term coverage and retrieval recall do not measure general answer accuracy. The tiny corpus was used during development. Broader evaluation needs held-out material. Memory sampling excludes the UI, OS and browser and can double count shared pages. Performance will vary with CPU, RAM and document size.

## Repeat the checks

With project dependencies, compiled UI, Playwright and Chromium installed, run these from the repository root using the project Python. Prepare models first for the last three commands.

```text
python -m pytest backend/tests -q
python scripts/test_windows_backup.py
python scripts/desktop-acceptance.py
python scripts/acceptance.py
python scripts/desktop-acceptance.py --models
python scripts/benchmark.py --method hybrid
```

The desktop test intercepts the default browser handoff to consume the private URL in Chromium. The API is real. The PDF and benchmark scripts use isolated storage under data/acceptance. Keep these reports local. Model downloads on a clean Windows machine, double-click file association, physical 8 GB laptop performance, GPU, live SMTP, large-corpus latency, concurrency at scale and independent security review are outside this local test run. The optional email recovery UI used synthetic responses.

The Windows launchers call Python directly and keep failures visible. For the separate PowerShell entry point see [Microsoft's Windows PowerShell exit status documentation](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.core/about/about_powershell_exe?view=powershell-5.1).
