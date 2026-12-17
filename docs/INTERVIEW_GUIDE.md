# Interview guide

See the [Windows double-click setup and demo](../START-HERE.md) and [current test results](RELEASE_VALIDATION.md).

## 60-second explanation

“NexusRAG Edge is a private, local-first knowledge and incident assistant for support teams. It parses internal PDFs, runbooks, and policies into source-aware passages, combines BGE dense retrieval with SQLite FTS5 and reciprocal-rank fusion, filters results by knowledge-base membership before reranking, and asks a small local model to select passage IDs. The server quotes those passages and attaches verified source links. If the sources are weak, it abstains. I built durable indexing, version-aware deletion, private search shards, a bounded corrective retrieval graph, and a labeled evaluation path so the system can be inspected and measured instead of relying on a PDF-chat demo.”

## 3–5 minute demo

1. Show the model status and explain what has or has not been measured on the current machine.
2. Sign in and upload `demo_data/deployment_runbook.md` and `demo_data/incident_reference.txt`.
3. Ask about a 503 after deployment and open the source passage.
4. Ask for an unsupported fact and show the abstention.
5. Add a second local account, grant viewer access, and show editor-only upload controls.
6. Run the synthetic retrieval evaluation; call out the selected documents, dataset size, and measured latency.
7. Stop Ollama and show that retrieval still works while answer generation reports the local model is unavailable.

## Resume bullets (after target-machine verification)

- Built a local-first RAG system with FAISS, SQLite FTS5, RRF, source-aware PDF/DOCX/CSV ingestion, durable indexing, and verifiable citations.
- Implemented cookie/CSRF authentication, per-KB roles, per-user private vector shards, and authorization checks before reranking and generation.
- Added a bounded LangGraph retrieval correction path, local Qwen inference, explicit abstention, incident log redaction, and a synthetic evaluation suite.

Replace qualitative statements with measured numbers only after running the benchmark on the target laptop and recording its hardware/model configuration.
