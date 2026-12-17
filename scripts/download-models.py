"""Explicit first-time download. Normal desktop startup does not fetch models."""
import argparse
import os
from pathlib import Path
import sys

os.environ.update(HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))


def prepare_ollama():
    import json
    import httpx
    from app.core.config import settings

    try:
        with httpx.Client(base_url=settings.ollama_base_url, timeout=180, trust_env=False) as client:
            tags = client.get("/api/tags").raise_for_status().json()["models"]
            if not any(tag["name"] == settings.llm_model for tag in tags):
                print(f"Downloading {settings.llm_model} through local Ollama...", flush=True)
                with client.stream("POST", "/api/pull", json={"model": settings.llm_model}) as stream:
                    stream.raise_for_status()
                    for line in stream.iter_lines():
                        event = json.loads(line)
                        if "error" in event:
                            raise SystemExit("Ollama could not download the model. Check internet and disk space.")
                        if event.get("total"):
                            print(f"\r{event['status']} {100 * event.get('completed', 0) / event['total']:.0f}%", end="", flush=True)
                print()
            tags = client.get("/api/tags").raise_for_status().json()["models"]
            if not any(tag["name"] == settings.llm_model for tag in tags):
                raise SystemExit("The configured Ollama model is still missing.")
            print("Ollama model available locally.")
    except (httpx.HTTPError, ValueError, KeyError):
        raise SystemExit("Open the Ollama desktop app and retry Prepare-Models.cmd. Check the model name and connection.") from None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ollama", action="store_true")
    parser.add_argument("--reranker", action="store_true")
    args = parser.parse_args()
    from app.core.config import settings
    from app.retrieval.embeddings import encode
    print("Checking the local BGE-small model...", flush=True)
    try:
        vectors = encode(["AsterRelay readiness probe port mismatch."])
        if vectors.shape != (1, 384):
            raise RuntimeError
    except RuntimeError:
        raise SystemExit("BGE-small is unavailable. Check internet access and the model cache, then retry.") from None
    print("BGE-small CPU embedding verified (384 dimensions).", flush=True)
    if args.ollama:
        prepare_ollama()
    if args.reranker or settings.enable_reranker:
        from app.retrieval.search import _reranker
        scores = _reranker().predict([
            ("readiness port mismatch", "The readiness probe uses the wrong application port."),
            ("readiness port mismatch", "Bananas are a yellow fruit."),
        ])
        if len(scores) != 2 or scores[0] <= scores[1]:
            raise SystemExit("Reranker verification failed.")
        print("ONNX reranker verified.")


if __name__ == "__main__":
    main()
