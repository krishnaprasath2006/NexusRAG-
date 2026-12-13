import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, func, select, text

from app.core.config import settings
from app.db.models import Chunk, Document, DocumentVersion, IndexSnapshot, IngestionJob
from app.db.session import SessionLocal
from app.ingestion.chunking import make_chunks
from app.ingestion.parsers import parse_document
from app.retrieval.embeddings import encode
from app.retrieval.index import rebuild_index
from app.retrieval.lifecycle import invalidate_chunks

logger = logging.getLogger("nexusrag.worker")
_wake = asyncio.Event()


def wake_worker() -> None:
    _wake.set()


def _set_progress(job_id: str, progress: int) -> None:
    with SessionLocal() as db:
        job = db.get(IngestionJob, job_id)
        if job and job.state == "running":
            job.progress = progress
            db.commit()


def _process_job(job_id: str) -> None:
    with SessionLocal() as db:
        job = db.get(IngestionJob, job_id)
        if job is None:
            return
        version = db.get(DocumentVersion, job.document_version_id)
        document = db.get(Document, version.document_id) if version else None
        if version is None or document is None:
            job.state = "failed"
            job.error = "The uploaded document record is incomplete."
            job.finished_at = datetime.now(timezone.utc)
            db.commit()
            return
        file_path = Path(version.file_path)
        extension = file_path.suffix.lower()
        kb_id = document.kb_id
        document_id = document.id
        version_id = version.id

    try:
        if not file_path.is_file():
            raise ValueError("The private upload file is missing.")
        units = parse_document(file_path, extension)
        drafts = make_chunks(units, settings.rag_chunk_chars, settings.rag_chunk_overlap_chars)
        if len(drafts) > 20000:
            raise ValueError("The document creates too many chunks for this local profile.")
        _set_progress(job_id, 20)
        vectors = encode([draft.text for draft in drafts])
        _set_progress(job_id, 65)

        with SessionLocal() as db:
            job = db.get(IngestionJob, job_id)
            version = db.get(DocumentVersion, version_id)
            document = db.get(Document, document_id)
            if not job or not version or not document:
                raise ValueError("The document was removed while it was being indexed.")
            previous_ids = db.scalars(
                select(Chunk.id).join(DocumentVersion).where(
                    DocumentVersion.document_id == document_id,
                )
            ).all()
            if previous_ids:
                invalidate_chunks(db, previous_ids)
            db.execute(
                delete(Chunk).where(Chunk.document_version_id == version_id)
            )
            max_id = db.scalar(select(func.max(Chunk.faiss_int_id))) or 0
            for ordinal, (draft, vector) in enumerate(zip(drafts, vectors)):
                chunk = Chunk(
                    document_version_id=version_id,
                    faiss_int_id=max_id + ordinal + 1,
                    ordinal=ordinal,
                    page_number=draft.page_number,
                    section=draft.section,
                    source_row=draft.source_row,
                    excerpt_start=draft.excerpt_start,
                    excerpt_end=draft.excerpt_end,
                    text=draft.text,
                    content_hash=draft.content_hash,
                    token_count=draft.token_count,
                    embedding=vector.astype("float32").tobytes(),
                )
                db.add(chunk)
                db.flush()
                db.execute(text("INSERT INTO fts_chunks (chunk_id, text) VALUES (:chunk_id, :text)"), {"chunk_id": chunk.id, "text": chunk.text})

            version.status = "indexed"
            version.model_version = settings.embedding_model
            document.current_version = version.version
            document.status = "indexed"
            job.state = "completed"
            job.progress = 100
            job.error = None
            job.finished_at = datetime.now(timezone.utc)
            old_versions = db.scalars(
                select(DocumentVersion).where(
                    DocumentVersion.document_id == document_id,
                    DocumentVersion.id != version_id,
                )
            ).all()
            old_file_paths = [Path(old_version.file_path) for old_version in old_versions]
            for old_version in old_versions:
                db.delete(old_version)
            db.commit()
        for old_path in old_file_paths:
            try:
                old_path.unlink(missing_ok=True)
            except OSError:
                pass
        try:
            with SessionLocal() as db:
                rebuild_index(db, kb_id)
            index_status = "active"
        except Exception:
            # SQLite stores the canonical vectors; dense search can rebuild or fall back to them.
            logger.warning("FAISS snapshot refresh failed for knowledge base %s", kb_id)
            index_status = "degraded"
        with SessionLocal() as db:
            previous = db.scalar(select(func.max(IndexSnapshot.generation)).where(IndexSnapshot.kb_id == kb_id)) or 0
            db.add(
                IndexSnapshot(
                    kb_id=kb_id,
                    embedding_model=settings.embedding_model,
                    snapshot_path=str(settings.faiss_index_dir / f"{kb_id}.shared.index"),
                    generation=previous + 1,
                    chunk_count=db.scalar(
                        select(func.count(Chunk.id))
                        .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
                        .join(Document, DocumentVersion.document_id == Document.id)
                        .where(Document.kb_id == kb_id, Document.status == "indexed", Document.current_version == DocumentVersion.version)
                    ) or 0,
                    status=index_status,
                )
            )
            db.commit()
    except Exception as exc:
        # Store only a short user-safe reason. Do not log document or query content.
        safe_error = "Document processing failed. Check the file format and try again."
        if isinstance(exc, (ValueError, RuntimeError)) and str(exc) in {
            "This PDF contains no selectable text; OCR is not enabled.",
            "The CSV file is empty.",
            "The CSV header is missing or too wide (maximum 100 columns).",
            "CSV exceeds the 100,000 row processing limit.",
            "No readable text was found in this document.",
            "The uploaded document record is incomplete.",
            "The private upload file is missing.",
            "The document was removed while it was being indexed.",
            "The document creates too many chunks for this local profile.",
            "The local embedding model is not ready. Connect once to download BGE-small, then retry.",
        }:
            safe_error = str(exc)
        with SessionLocal() as db:
            job = db.get(IngestionJob, job_id)
            version = db.get(DocumentVersion, version_id)
            document = db.get(Document, document_id)
            if job:
                job.state = "failed"
                job.error = safe_error
                job.finished_at = datetime.now(timezone.utc)
            if version:
                version.status = "failed"
            if document and document.status != "indexed":
                document.status = "failed"
            db.commit()
        logger.warning("Ingestion job %s failed: %s", job_id, safe_error)


def _claim_job() -> str | None:
    with SessionLocal() as db:
        job = db.scalar(select(IngestionJob).where(IngestionJob.state == "queued").order_by(IngestionJob.created_at).limit(1))
        if job is None:
            return None
        job.state = "running"
        job.started_at = datetime.now(timezone.utc)
        job.progress = 1
        db.commit()
        return job.id


async def worker_loop() -> None:
    while True:
        try:
            job_id = await asyncio.to_thread(_claim_job)
            if job_id:
                await asyncio.to_thread(_process_job, job_id)
                continue
        except Exception:
            logger.error("Worker database operation failed; retrying in two seconds")
        try:
            await asyncio.wait_for(_wake.wait(), timeout=2)
        except asyncio.TimeoutError:
            pass
        _wake.clear()


def recover_interrupted_jobs() -> None:
    with SessionLocal() as db:
        for job in db.scalars(select(IngestionJob).where(IngestionJob.state == "running")):
            job.state = "queued"
            job.progress = 0
            job.started_at = None
            job.error = "Indexing resumed after the backend restarted."
        db.commit()
