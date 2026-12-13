import os
import threading
from pathlib import Path

import numpy as np
from sqlalchemy import func, select, true
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import Chunk, Document, DocumentVersion

_locks: dict[str, threading.RLock] = {}
_guard = threading.Lock()


def _lock(kb_id: str) -> threading.RLock:
    with _guard:
        return _locks.setdefault(kb_id, threading.RLock())


def index_path(kb_id: str) -> Path:
    settings.faiss_index_dir.mkdir(parents=True, exist_ok=True)
    return settings.faiss_index_dir / f"{kb_id}.shared.index"


def rebuild_index(db: Session, kb_id: str) -> None:
    """Create a complete index snapshot and replace the active file atomically."""
    with _lock(kb_id):
        rows = db.execute(
            select(Chunk.faiss_int_id, Chunk.embedding, Document.visibility, Document.uploaded_by)
            .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(Document.kb_id == kb_id, Document.status == "indexed", Document.current_version == DocumentVersion.version)
            .order_by(Chunk.faiss_int_id)
        ).all()
        groups: dict[str, list[tuple[int, np.ndarray]]] = {}
        for faiss_id, vector, visibility, owner_id in rows:
            if vector:
                audience = "shared" if visibility == "kb" else f"private.{owner_id}"
                groups.setdefault(audience, []).append((int(faiss_id), np.frombuffer(vector, dtype=np.float32).copy()))
        prefix = f"{kb_id}."
        for stale in settings.faiss_index_dir.glob(f"{kb_id}.*.index"):
            if stale.name[len(prefix):-6] not in groups:
                stale.unlink(missing_ok=True)
        try:
            import faiss
        except (ImportError, OSError):
            for old in settings.faiss_index_dir.glob(f"{kb_id}.*.index"):
                old.unlink(missing_ok=True)
            return
        for audience, vectors in groups.items():
            path = settings.faiss_index_dir / f"{kb_id}.{audience}.index"
            temp_path = path.with_suffix(".tmp")
            index = faiss.IndexIDMap2(faiss.IndexFlatIP(384))
            if vectors:
                index.add_with_ids(
                    np.stack([item[1] for item in vectors]).astype(np.float32),
                    np.asarray([item[0] for item in vectors], dtype=np.int64),
                )
            faiss.write_index(index, str(temp_path))
            os.replace(temp_path, path)


def dense_search(db: Session, kb_id: str, user_id: str, query: np.ndarray, limit: int, is_admin: bool = False) -> list[tuple[int, float]]:
    with _lock(kb_id):
        audiences = ["shared", f"private.{user_id}"]
        if is_admin:
            owners = db.scalars(
                select(func.distinct(Document.uploaded_by)).where(Document.kb_id == kb_id, Document.visibility == "private")
            ).all()
            audiences = ["shared", *(f"private.{owner_id}" for owner_id in owners)]
        paths = [(settings.faiss_index_dir / f"{kb_id}.{audience}.index") for audience in audiences]
        expected_ids = [
            db.scalars(
                select(Chunk.faiss_int_id)
                .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
                .join(Document, DocumentVersion.document_id == Document.id)
                .where(
                    Document.kb_id == kb_id,
                    Document.status == "indexed",
                    Document.current_version == DocumentVersion.version,
                    Document.visibility == ("kb" if audience == "shared" else "private"),
                    *([] if audience == "shared" else [Document.uploaded_by == audience.removeprefix("private.")]),
                )
                .order_by(Chunk.faiss_int_id)
            ).all()
            for audience in audiences
        ]
        try:
            import faiss

            rebuild_needed = False
            for path, expected in zip(paths, expected_ids):
                if expected and not path.exists():
                    rebuild_needed = True
                elif path.exists():
                    index = faiss.read_index(str(path))
                    index_ids = faiss.vector_to_array(index.id_map).tolist()
                    if sorted(index_ids) != list(expected):
                        rebuild_needed = True
            if rebuild_needed:
                rebuild_index(db, kb_id)
            results: list[tuple[int, float]] = []
            for path in paths:
                if path.exists():
                    index = faiss.read_index(str(path))
                    scores, ids = index.search(np.asarray(query, dtype=np.float32).reshape(1, -1), limit)
                    results.extend((int(chunk_id), float(score)) for chunk_id, score in zip(ids[0], scores[0]) if int(chunk_id) >= 0)
            if results or all(path.exists() for path in paths):
                return sorted(results, key=lambda item: item[1], reverse=True)[:limit]
        except (ImportError, RuntimeError, OSError, ValueError):
            pass
        # The fallback queries only this user's ACL slice, then ranks it with normalized cosine.
        rows = db.execute(
            select(Chunk.faiss_int_id, Chunk.embedding)
            .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(
                Document.kb_id == kb_id,
                Document.status == "indexed",
                Document.current_version == DocumentVersion.version,
                true() if is_admin else ((Document.visibility == "kb") | (Document.uploaded_by == user_id)),
            )
        ).all()
        if not rows:
            return []
        candidates = [(int(chunk_id), np.frombuffer(blob, dtype=np.float32)) for chunk_id, blob in rows if blob]
        if not candidates:
            return []
        matrix = np.stack([item[1] for item in candidates])
        scores = matrix @ np.asarray(query, dtype=np.float32)
        order = np.argsort(scores)[::-1][:limit]
        return [(candidates[int(i)][0], float(scores[int(i)])) for i in order]
