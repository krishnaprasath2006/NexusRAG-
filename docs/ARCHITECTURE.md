# Architecture and data flow

NexusRAG is one localhost FastAPI process, one local React client, one SQLite database, FAISS snapshots, and optional Ollama. It does not use Redis, a hosted vector database, a cloud model, or an autonomous command runner.

```mermaid
flowchart LR
  Browser[React client] -->|HttpOnly session + CSRF| API[FastAPI on 127.0.0.1]
  API --> DB[(SQLite + FTS5)]
  API --> Files[(Private originals + vector snapshots)]
  API --> Worker[Single bounded indexing worker]
  Worker --> Parser[PyMuPDF / DOCX / CSV / text]
  Parser --> Embed[BGE-small on CPU]
  Embed --> FAISS[FAISS shared + per-owner private shards]
  Embed --> FTS[SQLite FTS5]
  API -->|Authorized passages only| Ollama[Ollama on localhost]
  Ollama --> API
```

## Ingestion

The API validates the knowledge-base role, extension, content signature where available, upload size, duplicate hash, and private/shared visibility before writing a private original. A durable SQLite job is claimed by a single worker. Extracted source units retain PDF page numbers, DOCX headings/paragraph anchors, Markdown section names, or CSV row numbers. The v1 chunker keeps each source unit as its parent boundary, uses bounded character windows and overlap, and stores excerpt offsets and content hashes.

Vectors and FTS rows are stored beside source metadata in SQLite. FAISS files are written to a temporary file and atomically replaced. Shared documents and each owner's private documents use separate FAISS shards. Search merges only the current caller's shared and own-private shards; the SQL FTS query applies the same ACL before ranking. SQLite vectors are the recovery source if a FAISS file is missing or corrupt.

## Question answering

Simple questions take the direct dense/hybrid path. Long or explicitly advanced questions pass through a small LangGraph with one deterministic query refinement at most. Retrieval candidates are ACL-filtered before RRF, reranking, prompt construction, citations, or response output. The optional MiniLM cross-encoder loads on CPU only when configured and selected.

The local model receives a strict system instruction, bounded source snippets serialized as JSON data, and no tools. An incident log is redacted for common credential patterns and serialized as untrusted diagnostic context. No code path executes a command. Source IDs are removed unless present in the server-created citation list. A missing/weak match yields an explicit abstention; a citation ID check is not a semantic proof that the model's claim follows from the citation.

The model status view detects installed RAM and logical CPU threads using the host OS, and queries `nvidia-smi` for NVIDIA model names and VRAM when available. Ollama controls its own GPU offload; embeddings and reranking remain CPU-bound. Detection is informational and does not promise that a specific model fits a device.

## Persistence and lifecycle

Alembic owns schema changes. Documents, versions, jobs, messages, citations, audit events, evaluation records, and index snapshots use UTC timestamps and foreign keys. On startup the worker returns interrupted jobs to the queue. Reindex creates a new version while the previous successful version remains searchable, then swaps the active version after extraction and embedding succeed. Delete removes FTS records, source files, chunks, and index entries. Chat citations cascade when their source chunk is removed; old message text remains in the owner's conversation history and is not made accessible to users who lost KB membership.

## API route map

The concrete request shapes and curl examples are in [API.md](API.md). All endpoints are under `/api/v1`.

| Area | Routes |
| --- | --- |
| First run and auth | `GET /auth/status`, `GET /auth/csrf`, `POST /auth/bootstrap`, `POST /auth/login`, `POST /auth/logout`, `POST /auth/refresh`, `GET /auth/me` |
| Knowledge bases | `GET/POST /knowledge-bases`, `GET /knowledge-bases/{id}`, `GET/POST /knowledge-bases/{id}/members` |
| Sources and jobs | `POST /knowledge-bases/{id}/documents`, `GET /knowledge-bases/{id}/documents`, `GET /knowledge-bases/{id}/jobs`, `GET /documents/{id}`, `GET /documents/{id}/source`, `DELETE /documents/{id}`, `POST /documents/{id}/reindex`, `GET /jobs/{id}` |
| Search and assistants | `POST /search`, `POST /chat/sessions`, `GET /chat/sessions`, `GET /chat/sessions/{id}/messages`, `POST /chat/sessions/{id}/messages`, `POST /incidents/analyze` |
| Health and owner tools | `GET /health/live`, `GET /health/ready`, `GET /models/status`, `GET /system/metrics`, `GET /settings/models`, `GET/POST /admin/users`, `GET /admin/audit`, `POST /evaluations/run`, `GET /evaluations/runs` |

## Resource choices

- SQLite keeps operations local and needs no extra server process.
- FTS5 handles exact identifiers; BGE-small handles paraphrase search; RRF combines ranks rather than incomparable scores.
- FAISS `IndexIDMap2(IndexFlatIP)` uses normalized BGE vectors and stable database IDs. Exact search is appropriate for a modest local corpus; an ACL-safe NumPy exact fallback is included.
- One worker and small upload/context limits reduce CPU and RAM contention on an 8 GB target. Actual performance must be measured on that machine.
- Docker is omitted from v1 so native Windows startup remains the default.
