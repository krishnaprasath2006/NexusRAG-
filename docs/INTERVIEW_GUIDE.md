# NexusRAG Edge AI — Interview-day guide

This is a practical walkthrough for the existing repository. GitHub CI verifies project code on its runners; it does not verify a particular laptop, Ollama installation, or confidential production deployment.

## 1. What the project does

NexusRAG is a local-first retrieval-augmented knowledge and incident assistant. A user uploads documents into a knowledge base. The application extracts and indexes source-aware passages, retrieves only passages the current user may access, and uses a local model to answer with citations. When evidence is insufficient, it can abstain rather than invent an answer.

## 2. 60-second project explanation

“NexusRAG Edge AI is a local-first RAG system for private technical knowledge and incident support. It ingests PDF, DOCX, Markdown, text and CSV files while preserving page, section or row references. BGE-small generates 384-dimensional embeddings for semantic search with FAISS. SQLite FTS5 adds exact keyword search, and Reciprocal Rank Fusion combines the rankings. The backend applies knowledge-base membership and document-visibility checks before retrieved evidence reaches reranking or the prompt. A bounded LangGraph flow can refine a complex query once. A local Qwen2.5 model through Ollama selects from authorized evidence; the server validates citation IDs and can abstain when evidence is insufficient. The application also includes authentication, ingestion jobs, source viewing, audit records and a synthetic evaluation suite.”

Explain only components you understand and have personally verified.

## 3. Reproducible 3-minute demo

Use the synthetic sample files committed in `demo_data/` only. Do not upload company, customer or personal documents to an interview machine.

1. Open NexusRAG on localhost and show the model status.
2. Sign in or complete first-owner setup.
3. Create a knowledge base called **Engineering Runbooks**.
4. In **Documents**, upload `demo_data/deployment_runbook.md` and wait until its status is **Indexed**.
5. In **Ask the archive**, select **Hybrid** and ask: `What should I check first for a 503 after deployment?`
6. Open the citation and point to the reverse-proxy upstream health check, configured port and readiness endpoint in the original source.
7. Ask: `What caused the undocumented lunar reactor incident MOON-999?` Show the abstention and explain why evidence-grounded systems need to handle missing facts.
8. Select **Search only** and search for `readiness endpoint`. Explain that retrieval is useful independently of generated chat answers.
9. Stop cleanly with **Stop-NexusRAG.cmd**.

A 90-second version of this flow is also in [START-HERE.md](../START-HERE.md).

## 4. Windows setup — follow the repository quick start

For a source checkout, the documented baseline is Python 3.11 x64 with the Windows py launcher and Node.js 24 for building the frontend. For the compiled Windows ZIP, extract the entire archive into a short writable folder first.

1. Install Python 3.11 x64 and Ollama for Windows. Start Ollama.
2. While online, run **Prepare-Models.cmd** once and wait for both the BGE-small embedding model and the configured Qwen model to be ready. The configured chat model is `qwen2.5:1.5b-instruct-q4_K_M`.
3. Run **Open-NexusRAG.cmd**, keep its window open, and complete first-owner setup in the browser.
4. Create the Engineering Runbooks knowledge base, upload the synthetic deployment runbook and verify **Indexed**.
5. Try the answerable and unsupported demo questions, then close the app with **Stop-NexusRAG.cmd**.

Follow [START-HERE.md](../START-HERE.md), [Windows setup](WINDOWS_SETUP.md) and [local release instructions](LOCAL_RELEASE.md) for the exact supported steps. Do not overwrite an existing `.env` file or delete an existing `data/` directory; they may contain credentials, documents and chat history.

### If generation is unavailable

Do not claim a successful generated-answer demo. Check `ollama list` and `ollama ps`, confirm the configured model is installed, and make sure Ollama is running. After the sample is indexed, demonstrate **Search only** and explain that the local embedding/keyword retrieval path is separate from LLM generation.

## 5. Architecture in interview language

**Ingestion:** validate upload → parse source units → chunk while preserving metadata → embed with BGE-small → store metadata/embeddings → persist FAISS vector snapshots and FTS5 keyword index.

**Retrieval:** encode query → dense FAISS candidates + FTS5 candidates → apply current-user visibility checks → combine rankings using RRF → optional reranking → bounded context selection.

**Generation:** evaluate evidence → call local Ollama with authorized passages → validate returned citation identifiers → expose source viewer links or abstain.

**Complex query path:** LangGraph performs retrieval and at most one bounded query refinement. This is not an unrestricted autonomous agent.

RRF formula used by the implementation:

`RRF(d) = sum(1 / (60 + rank_r(d)))`

## 6. Key concepts to revise

| Concept | Explain it simply |
|---|---|
| RAG | Retrieves relevant external evidence before generating a response. |
| Embeddings | Convert text into vectors that represent semantic similarity. |
| BGE-small | Local embedding model configured for 384-dimensional vectors. |
| FAISS | Searches stored vectors for semantically similar passages. |
| FTS5 | SQLite full-text search for exact terms and identifiers. |
| Hybrid retrieval | Combines semantic and lexical search strengths. |
| RRF | Combines ranked lists using reciprocal rank contributions. |
| Reranker | Scores query-passage pairs to improve candidate ordering. |
| Chunk overlap | Preserves context across adjacent text windows. |
| LangGraph | Defines a bounded stateful workflow using graph nodes and transitions. |
| Abstention | Declines to answer when accessible evidence does not support it. |
| ACL | Restricts data according to user membership and document visibility. |

## 7. Benchmark — state the caveat every time

The committed [release validation report](RELEASE_VALIDATION.md) describes a five-file synthetic corpus and 31 labeled questions (28 answerable, 3 intentionally missing).

| Reported hybrid measure | Value |
|---|---:|
| Labeled source in top five | 28/28 answerable queries |
| MRR@10 | 0.881 |
| Missing-answer questions declined | 3/3 |
| Valid citation and supported quotation | 28/28 |
| Median end-to-end latency | 2.77 s |
| P95 end-to-end latency | 3.56 s |
| Sampled backend + Ollama RSS | 1,801 MiB |

Say: “These are measurements on a small synthetic development fixture, not production accuracy. They need to be repeated on held-out company documents and the target machine.” Term coverage and retrieval recall do not prove general answer accuracy.

## 8. Common interview questions

**Why use both FAISS and FTS5?**  
FAISS finds semantically related wording; FTS5 is good for exact error codes, names and identifiers. Hybrid retrieval combines them.

**Why RRF instead of adding raw scores?**  
Dense similarity and lexical scores are not directly comparable. RRF combines rank positions instead.

**Why local Ollama?**  
It enables local inference and avoids sending document content to a hosted LLM provider in the intended workflow.

**How do you prevent users from seeing other users' documents?**  
The backend checks knowledge-base membership and document visibility. Unauthorized chunks are filtered before fusion, reranking, context construction and citations.

**What happens when the corpus has no answer?**  
The evidence check can abstain instead of prompting the LLM to invent a response.

**Is it fully secure or production-certified?**  
No. It is a local-first prototype with useful security controls, but it still needs independent security review. The app does not encrypt local files at rest.

**Is LangGraph making this an autonomous agent?**  
No. It is used for a bounded retrieval workflow with at most one query refinement. It has no arbitrary command-execution tools.

**What is a key limitation?**  
The evaluation corpus is very small and synthetic. Semantic faithfulness, broader-corpus performance, hardware compatibility and security need further validation.

**Why use a 1.5B model?**  
It is a lightweight local model profile intended to reduce resource needs. Output quality and speed still depend on the target machine and configuration.

## 9. Things not to claim without evidence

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
- [ ] I can show one answer with an openable source citation.
- [ ] I can show one unsupported query abstaining.
- [ ] I can explain the benchmark caveat and security limitations.
- [ ] I have personally tested the app on the machine I will use.
