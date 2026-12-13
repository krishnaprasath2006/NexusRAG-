# Local model profiles

## Lite (default)

- Ollama tag: `qwen2.5:1.5b-instruct-q4_K_M` (official Q4_K_M variant; approximately 986 MB download size as listed by the registry).
- Upstream weights: Qwen2.5 1.5B Instruct, Apache-2.0 model card/license. Confirm the actual local `ollama show --license qwen2.5:1.5b-instruct-q4_K_M` output before redistribution.
- Embedding: `BAAI/bge-small-en-v1.5`, 384 dimensions, MIT model card; loaded on CPU through FastEmbed/ONNX Runtime.
- Context is capped at 4,096 Ollama tokens with a 4,500-character source budget, up to 2,500 incident-log characters, and a 450-token answer cap. These are starting limits, not measured optima.
- The application does not automatically switch profiles or assume a GPU.

## Balanced (manual configuration)

The blueprint lists `qwen2.5:3b`, but the current Ollama registry says the Qwen2.5 3B model uses the separate Qwen License Agreement rather than Apache-2.0. Review that agreement before use or redistribution. Set `LLM_MODEL` and `RAG_PROFILE` explicitly in `.env`; 3B is not assumed to fit an 8 GB machine.

## Optional reranker

`cross-encoder/ms-marco-MiniLM-L6-v2` is a 22.7M parameter Apache-2.0 model card. Install the optional `rerank` extra and download the model before enabling `ENABLE_RERANKER=true`. It runs on CPU; no latency or relevance gain is claimed without a local benchmark.

From the repository root in PowerShell, install the optional package with `./backend/.venv/Scripts/python.exe -m pip install -e "backend[rerank]"`, then warm its local cache with `./backend/.venv/Scripts/python.exe -c "from sentence_transformers import CrossEncoder; CrossEncoder('cross-encoder/ms-marco-MiniLM-L6-v2', device='cpu')"`. Run with networking disabled afterward to verify that the model is cached.

## Offline and measurement guidance

Initial Python/Node package installs and model downloads require internet. Once installed and cached, set up and run with networking disabled to confirm the offline path. The first BGE/model load may download weights and be slower. Record the Windows version, CPU, available RAM, GPU/VRAM, exact Ollama tag, model checksum, indexing time, p50/p95 latency, and process/system memory. The current agent environment could not read the target laptop hardware or download/run local weights, so no speed, RAM, or answer quality figure is reported.

Weight-size information is not a RAM estimate: runtime context cache, tokenizer, Python, index, and Windows all contribute to memory use. Use `ollama show --license <tag>` and the upstream model card to record the exact artifact license on the machine that downloads it.

Upstream references: [Ollama Qwen2.5 tags](https://ollama.com/library/qwen2.5), [Qwen2.5 1.5B Instruct model card](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct), [Qwen2.5 3B model card](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct), [BGE-small model card](https://huggingface.co/BAAI/bge-small-en-v1.5), and [MiniLM cross-encoder model card](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2).
