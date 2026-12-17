from functools import lru_cache
import threading
import os
import hashlib
from collections import OrderedDict

import numpy as np

from app.core.config import settings

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_model_lock = threading.RLock()
_vectors: OrderedDict[str, np.ndarray] = OrderedDict()
# Model downloads are explicit first-use operations; telemetry is never needed.
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("DO_NOT_TRACK", "1")


@lru_cache(maxsize=1)
def _model():
    import onnxruntime
    onnxruntime.disable_telemetry_events()
    from fastembed import TextEmbedding

    settings.model_cache_dir.mkdir(parents=True, exist_ok=True)
    return TextEmbedding(model_name=settings.embedding_model, cache_dir=str(settings.model_cache_dir),
                         threads=settings.model_threads, providers=["CPUExecutionProvider"],
                         local_files_only=settings.models_offline)


def encode(texts: list[str], query: bool = False) -> np.ndarray:
    if not texts:
        return np.empty((0, 384), dtype=np.float32)
    prepared = [QUERY_PREFIX + text for text in texts] if query else texts
    try:
        with _model_lock:
            keys = [hashlib.sha256((settings.embedding_model + '\0' + value).encode()).hexdigest() for value in prepared]
            missing = list(dict.fromkeys(key for key in keys if key not in _vectors))
            lookup = dict(zip(keys, prepared))
            fresh = list(_model().embed([lookup[key] for key in missing], batch_size=settings.embedding_batch_size)) if missing else []
            computed = dict(zip(missing, fresh))
            vectors = np.asarray([_vectors[key] if key in _vectors else computed[key] for key in keys], dtype=np.float32)
            for key, value in zip(keys, vectors):
                _vectors[key] = value.copy()
                _vectors.move_to_end(key)
            while len(_vectors) > 256:
                _vectors.popitem(last=False)
        if vectors.shape != (len(texts), 384) or not np.isfinite(vectors).all():
            raise ValueError("Unexpected embedding shape or non-finite values")
    except Exception as exc:
        raise RuntimeError("The local embedding model is not ready. Connect once to download BGE-small, then retry.") from exc
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    vectors = vectors / np.maximum(norms, 1e-12)
    return vectors
