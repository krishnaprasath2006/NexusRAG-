"""Download and smoke-test the configured CPU embedding/reranking models."""
import os
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['DO_NOT_TRACK'] = '1'
from app.retrieval.embeddings import encode
from app.retrieval.search import _reranker

vectors = encode(['AsterRelay readiness probe port mismatch.'])
assert vectors.shape == (1, 384)
print('BGE-small CPU embedding: (1, 384)', flush=True)
scores = _reranker().predict([
    ('readiness port mismatch', 'The readiness probe uses the wrong application port.'),
    ('readiness port mismatch', 'Bananas are a yellow fruit.'),
])
assert len(scores) == 2 and scores[0] > scores[1]
print('ONNX MiniLM cross-encoder scores:', scores, flush=True)
