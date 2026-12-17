# NexusRAG Edge AI — Interview-day guide

This guide is a practical run sheet for the existing repository. It does not claim that a remote CI run validates a particular laptop, local model installation, or production deployment.

## 1. What the project does

NexusRAG is a local-first retrieval-augmented knowledge and incident assistant. A user uploads source documents into a knowledge base, the application extracts and indexes source-aware passages, and a local model answers questions using passages that the current user is allowed to access. Responses include source citations; insufficient evidence causes an explicit abstention.

## 2. 60-second explanation

“NexusRAG Edge AI is a local-first RAG system for private technical knowledge and incident support. It ingests PDF, DOCX, Markdown, text and CSV files, preserving page, section or row references. I generate 384-dimensional embeddings with BGE-small and store them in FAISS for semantic retrieval. I also use SQLite FTS5 for exact keyword retrieval and combine the two ranked lists with Reciprocal Rank Fusion. Before results reach the prompt, the backend applies knowledge-base membership and document-visibility checks. For complex questions, a bounded LangGraph flow can refine the query once. A local Qwen2.5 model through Ollama selects from authorized evidence; the server checks citation IDs and returns an abstention when evidence is insufficient. The project also includes authentication, ingestion jobs, source viewing, audit records and a synthetic evaluation suite.”

Only describe implementation details you understand and have personally verified.

## 3. Recommended 3-minute demo

Use synthetic sample data only.

1. Open the application on localhost and show the model status.
2. Create or sign into the local owner account.
3. Create a knowledge base named **Engineering Runbooks**.
4. Upload `demo_data/deployment_runbook.md` and wait until its status is **Indexed**.
5. In **Ask the archive**, choose **Hybrid** and ask:  
   `What should I check first for a 503 after deployment?`
6. Open the returned citation. Show the relevant reverse-proxy upstream health check, configured port and readiness endpoint in the original source.
7. Ask:  
   `What caused the undocumented lunar reactor incident MOON-999?`
   Show the explicit abstention. Explain that a useful RAG system must know when its accessible corpus has no answer.
8. Select **Search only** and search for `readiness endpoint`. Explain that retrieval does not need answer generation.
9. Stop the demo cleanly with **Stop-NexusRAG.cmd**.

If the model is not ready, do not pretend the generation demo works. Use the search-only path and explain the missing local dependency honestly.

## 4. Architecture in interview language

**Ingestion:** validate upload → parse source units → chunk while preserving source metadata → embed with BGE-small → store metadata/embeddings in SQLite and vector snapshots in FAISS → index terms in FTS5.

**Retrieval:** encode query → dense FAISS candidates + FTS5 candidates → filter candidates for current user visibility → combine rankings using RRF → optionally rerank → select bounded context.

**Generation:** evaluate evidence → call local Ollama with authorized passages → validate returned citation identifiers → expose source viewer links or abstain.

**Complex query path:** LangGraph performs retrieval and at most one deterministic query refinement. It is a bounded workflow, not an unrestricted autonomous agent.

## 5. Key concepts to revise

| Concept | Explain in one sentence |
|---|---|
| RAG | Retrieves external evidence before generating a response. |
| Embeddings | Convert text into vectors whose geometry represents semantic similarity. |
| BGE-small | Local embedding model configured for 384-dimensional vectors. |
| FAISS | Performs vector similarity search over stored embeddings. |
| FTS5 | SQLite full-text search for words and identifiers. |
| Hybrid retrieval | Combines semantic and lexical retrieval strengths. |
| RRF | Fuses rankings using reciprocal rank contributions. |
| Reranker | Scores query-passage pairs to refine candidate order. |
| Chunk overlap | Preserves context across adjacent text windows. |
| LangGraph | Defines a stateful graph with nodes and conditional transitions. |
| Abstention | Refuses to answer when evidence checks do not support the query. |
| ACL | Restricts results based on knowledge-base membership and visibility. |

RRF formula used by the implementation:

`RRF(d) = sum(1 / (60 + rank_r(d)))`

## 6. Benchmark figures — use with the caveat

The committed 17 December 2026 release report describes a five-file synthetic corpus and 31 labeled questions (28 answerable, 3 intentionally missing).

| Reported hybrid measure | Value |
|---|---:|
| Labeled source in top five | 28/28 answerable queries |
| MRR@10 | 0.881 |
| Missing-answer questions declined | 3/3 |
| Valid citation and supported quotation | 28/28 |
| Median end-to-end latency | 2.77 s |
| P95 end-to-end latency | 3.56 s |
| Sampled backend + Ollama RSS | 1,801 MiB |

Say: “These are measurements on a small synthetic development fixture, not a claim of production accuracy. They need to be repeated on held-out company documents and the target machine.”

## 7. Common interview questions

**Why use both FAISS and FTS5?**  
FAISS finds semantically related wording; FTS5 is useful for exact terms, error codes and identifiers. Hybrid retrieval combines them.

**Why RRF instead of adding raw scores?**  
Dense similarity and lexical scores are not directly comparable. RRF combines rank positions instead.

**Why local Ollama?**  
It supports a local inference path and avoids sending document content to a hosted LLM provider in the intended workflow.

**How do you prevent users from seeing other users' documents?**  
The backend checks knowledge-base membership and document visibility. Unauthorized chunks are filtered before fusion, reranking, context construction and citations.

**What happens when the corpus has no answer?**  
The evidence check can abstain instead of asking the LLM to invent an answer.

**Is it fully secure or production-certified?**  
No. It is a local-first prototype with security controls, but the repository explicitly calls for independent security review. Local files are not encrypted at rest by the app.

**Is LangGraph making it an autonomous agent?**  
No. It is used for a bounded retrieval workflow with at most one query refinement. It has no arbitrary command-execution tools.

**What is a limitation?**  
The evaluation corpus is very small and synthetic. Semantic faithfulness, broad-corpus performance, hardware compatibility and security need more validation.

**Why only 1.5B model?**  
It is a lightweight local model profile intended to reduce local resource needs. Output quality and speed still depend on the target machine and model configuration.

## 8. Things you must verify on your own laptop

- Python 3.11 x64 and the Windows py launcher are available.
- Ollama is running and `ollama list` shows `qwen2.5:1.5b-instruct-q4_K_M`.
- Run **Prepare-Models.cmd** once while online; confirm BGE-small and Ollama model readiness.
- Run **Open-NexusRAG.cmd** and complete first-owner setup.
- Upload the synthetic runbook and confirm **Indexed**.
- Try both the answerable and unsupported queries.
- Test **Stop-NexusRAG.cmd** and reopen the app.
- Keep the browser and server on localhost. Do not expose the app to a shared network.

## 9. Do not claim these without evidence

- “100% accurate” or “hallucination-free.”
- “Enterprise certified” or “penetration tested.”
- “Works on every laptop” or “GPU accelerated.”
- “31 questions prove production accuracy.”
- “All data is encrypted at rest.”
- “Autonomous AI agent with unrestricted actions.”

## 10. Final presentation checklist

- [ ] I can explain the problem and intended users.
- [ ] I can draw ingestion, retrieval and generation flow.
- [ ] I can explain BGE, FAISS, FTS5 and RRF.
- [ ] I can explain why ACL filtering happens before prompting.
- [ ] I can show one answer with a source citation.
- [ ] I can show one unsupported query abstaining.
- [ ] I can explain the benchmark caveat and security limitations.
- [ ] I have personally tested the app on the machine I will use.

