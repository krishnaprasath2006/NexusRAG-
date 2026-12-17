import re
import threading
from functools import lru_cache
from dataclasses import asdict, dataclass

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.access import require_kb, visible_document_filter
from app.core.config import settings
from app.db.models import Chunk, Document, DocumentVersion, User
from app.retrieval.embeddings import encode
from app.retrieval.index import dense_search


@dataclass
class Evidence:
    chunk_id: str
    faiss_int_id: int
    document_id: str
    filename: str
    page: int | None
    section: str | None
    row: int | None
    text: str
    dense_score: float
    rrf_score: float
    source_id: str = ""

    def public(self) -> dict:
        return asdict(self)


def _authorized_chunks(db: Session, user: User, kb_id: str, ids: list[int]) -> dict[int, Evidence]:
    if not ids:
        return {}
    rows = db.execute(
        select(Chunk, Document, DocumentVersion)
        .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id)
        .where(
            Chunk.faiss_int_id.in_(ids),
            Document.kb_id == kb_id,
            Document.current_version == DocumentVersion.version,
            Document.status == "indexed",
            visible_document_filter(user.id, user.role == "admin"),
        )
    ).all()
    return {
        int(chunk.faiss_int_id): Evidence(
            chunk_id=chunk.id,
            faiss_int_id=chunk.faiss_int_id,
            document_id=document.id,
            filename=document.original_filename,
            page=chunk.page_number,
            section=chunk.section,
            row=chunk.source_row,
            text=chunk.text,
            dense_score=0.0,
            rrf_score=0.0,
        )
        for chunk, document, _version in rows
    }


def _fts_ids(db: Session, user: User, kb_id: str, query: str, limit: int) -> list[int]:
    terms = re.findall(r"[\w.-]{2,64}", query.lower(), flags=re.UNICODE)[:32]
    if not terms:
        return []
    # Quote each token so user-controlled FTS operators cannot alter the query grammar.
    fts_query = " OR ".join(f'"{term.replace(chr(34), chr(34) * 2)}"' for term in dict.fromkeys(terms))
    rows = db.execute(
        text("""
            SELECT c.faiss_int_id
            FROM fts_chunks
            JOIN chunks c ON c.id = fts_chunks.chunk_id
            JOIN document_versions v ON v.id = c.document_version_id
            JOIN documents d ON d.id = v.document_id
            WHERE fts_chunks MATCH :query
              AND d.kb_id = :kb_id
              AND d.status = 'indexed'
              AND d.current_version = v.version
              AND (:is_admin = 1 OR d.visibility = 'kb' OR d.uploaded_by = :user_id)
            ORDER BY bm25(fts_chunks), c.faiss_int_id
            LIMIT :limit
        """),
        {"query": fts_query, "kb_id": kb_id, "user_id": user.id, "is_admin": int(user.role == "admin"), "limit": limit},
    ).all()
    return [int(row[0]) for row in rows]


def search_evidence(db: Session, user: User, kb_id: str, query: str, mode: str = "hybrid", top_k: int = 8) -> list[Evidence]:
    require_kb(db, kb_id, user)
    vector = encode([query], query=True)[0]
    candidate_count = min(200, max(settings.rag_retrieval_candidates, top_k * 4))
    dense_rows = dense_search(db, kb_id, user.id, vector, candidate_count, user.role == "admin")
    dense_ids = [chunk_id for chunk_id, _score in dense_rows]
    sparse_ids = [] if mode == "dense" else _fts_ids(db, user, kb_id, query, candidate_count)
    authorized = _authorized_chunks(db, user, kb_id, list(dict.fromkeys(dense_ids + sparse_ids)))

    dense_scores = dict(dense_rows)
    dense_authorized = [chunk_id for chunk_id in dense_ids if chunk_id in authorized]
    sparse_authorized = [chunk_id for chunk_id in sparse_ids if chunk_id in authorized]
    fused: dict[int, float] = {}
    for ranking in (dense_authorized, sparse_authorized):
        for rank, chunk_id in enumerate(ranking, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (60 + rank)
    if mode == "dense":
        fused = {chunk_id: 1.0 / (60 + rank) for rank, chunk_id in enumerate(dense_authorized, start=1)}

    ranked_ids = sorted(fused, key=fused.get, reverse=True)
    for chunk_id in ranked_ids:
        authorized[chunk_id].dense_score = dense_scores.get(chunk_id, 0.0)
        authorized[chunk_id].rrf_score = fused[chunk_id]
    rerank_limit = min(candidate_count, 20) if mode == "advanced" and settings.enable_reranker else top_k
    selected_ids = ranked_ids[:rerank_limit]
    evidence = [authorized[chunk_id] for chunk_id in selected_ids]

    if mode == "advanced" and settings.enable_reranker and evidence:
        try:
            model = _reranker()
            scores = model.predict([(query, item.text) for item in evidence], show_progress_bar=False)
            evidence = [item for _score, item in sorted(zip(scores, evidence), key=lambda pair: float(pair[0]), reverse=True)]
        except ImportError:
            raise RuntimeError("Reranking is enabled but the optional reranker package is not installed.") from None
        except Exception as exc:
            raise RuntimeError("The local reranker is not ready. Download its model once, or disable reranking.") from exc
        evidence = evidence[:top_k]

    for index, item in enumerate(evidence, start=1):
        item.source_id = f"S{index}"
    return evidence


_rerank_lock = threading.RLock()


class OnnxReranker:
    """MiniLM cross-encoder using the already installed ONNX runtime, without PyTorch."""
    def __init__(self):
        import onnxruntime
        onnxruntime.disable_telemetry_events()
        from fastembed.rerank.cross_encoder import TextCrossEncoder
        model = settings.reranker_model
        # Explicit compatibility alias for the old configuration; expose this in settings.
        if model in {"cross-encoder/ms-marco-MiniLM-L6-v2", "cross-encoder/ms-marco-MiniLM-L-6-v2"}:
            model = "Xenova/ms-marco-MiniLM-L-6-v2"
        self.model = TextCrossEncoder(model, cache_dir=str(settings.model_cache_dir),
                                     threads=settings.model_threads, providers=["CPUExecutionProvider"],
                                     local_files_only=settings.models_offline)

    def predict(self, pairs, show_progress_bar=False):
        with _rerank_lock:
            return list(self.model.rerank_pairs(pairs, batch_size=8))


@lru_cache(maxsize=1)
def _cached_reranker():
    return OnnxReranker()


def _reranker():
    with _rerank_lock:
        return _cached_reranker()
