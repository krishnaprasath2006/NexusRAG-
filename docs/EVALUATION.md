# Evaluation plan and interpretation

`demo_data/gold_queries.json` contains synthetic source labels, paraphrases, exact identifiers, injection and missing-answer probes. The API owner action runs four retrieval paths against the active knowledge base: dense, dense+FTS5+RRF, advanced hybrid with optional reranking, and the bounded adaptive graph. Metrics are actual retrieval measurements from that invocation: Recall@5/10, MRR@10, p50/p95 retrieval latency, and a missing-answer evidence-threshold abstention proxy. The embedding model is included in elapsed time; the first run may include weight loading. Hybrid+reranker runs are only actually reranked when `ENABLE_RERANKER=true`; otherwise the settings card discloses that the optional reranker is disabled.

These are not answer faithfulness or citation precision scores. No LLM judge is used. The backend reports process RSS sampled after the full run; it includes cached models and is not isolated per method. The labeled source filename must match the uploaded synthetic file for a relevant result to count.

The committed fixture set has 31 queries, suitable for a smoke comparison. Expand and manually review it before using any number as an interview claim. Keep private documents out of the demo corpus.
