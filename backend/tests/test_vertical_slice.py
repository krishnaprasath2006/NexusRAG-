from io import BytesIO
from pathlib import Path

import pymupdf
import numpy as np
from docx import Document as WordDocument
from sqlalchemy import select, text

from app.core.config import settings
from app.db.models import Chunk, Document, DocumentVersion, User
from app.ingestion import worker
from app.retrieval import search as retrieval
from .conftest import bootstrap_owner, csrf


def _pdf_bytes() -> bytes:
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), "Page one is introductory text for the synthetic guide.")
    pdf.new_page().insert_text((72, 72), "Runtime alert RUNTIME-43 points to an unhealthy upstream readiness probe.")
    data = pdf.tobytes()
    pdf.close()
    return data


def _docx_bytes() -> bytes:
    doc = WordDocument()
    doc.add_heading("Rollback playbook", level=1)
    doc.add_paragraph("Canary rollback identifier ROLLBACK-9 restores the prior release.")
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def test_upload_index_search_sources_persist_reindex_and_delete(client, database, monkeypatch):
    owner = bootstrap_owner(client)
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Vertical slice", "description": "Synthetic fixture"}).json()
    engine, factory = database
    monkeypatch.setattr(worker, "SessionLocal", factory)
    monkeypatch.setattr(worker, "encode", lambda texts: np.tile(np.ones(384, dtype=np.float32), (len(texts), 1)))
    monkeypatch.setattr(worker, "rebuild_index", lambda _db, _kb_id: None)

    def upload(filename: str, content: bytes) -> dict:
        response = client.post(
            f"/api/v1/knowledge-bases/{kb['id']}/documents",
            headers=csrf(client),
            data={"visibility": "kb"},
            files={"file": (filename, content, "application/octet-stream")},
        )
        assert response.status_code == 202, response.text
        result = response.json()
        worker._process_job(result["job_id"])
        assert client.get(f"/api/v1/jobs/{result['job_id']}").json()["state"] == "completed"
        return result

    pdf = upload("runbook.pdf", _pdf_bytes())
    docx = upload("rollback.docx", _docx_bytes())
    csv = upload("support_sla.csv", b"service,incident_id\napi,INC-401\nsearch,INC-402\n")

    def all_current_chunks(db, kb_id, _user_id, _query, limit, _is_admin=False):
        ids = db.scalars(
            select(Chunk.faiss_int_id)
            .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
            .join(Document, DocumentVersion.document_id == Document.id)
            .where(Document.kb_id == kb_id, Document.current_version == DocumentVersion.version, Document.status == "indexed")
        ).all()
        return [(int(item), 0.9 - index / 1000) for index, item in enumerate(ids[:limit])]

    monkeypatch.setattr(retrieval, "encode", lambda _texts, query=True: np.ones((1, 384), dtype=np.float32))
    monkeypatch.setattr(retrieval, "dense_search", all_current_chunks)

    def find(query: str, filename: str) -> dict:
        response = client.post("/api/v1/search", headers=csrf(client), json={"kb_id": kb["id"], "query": query, "mode": "hybrid", "top_k": 8})
        assert response.status_code == 200, response.text
        return next(item for item in response.json()["results"] if item["filename"] == filename)

    pdf_source = find("RUNTIME-43 readiness probe", "runbook.pdf")
    docx_source = find("ROLLBACK-9 prior release", "rollback.docx")
    csv_source = find("INC-401", "support_sla.csv")
    assert pdf_source["page"] == 2
    assert docx_source["section"] == "Rollback playbook"
    assert csv_source["row"] == 2

    dense = client.post("/api/v1/search", headers=csrf(client), json={"kb_id": kb["id"], "query": "RUNTIME-43", "mode": "dense", "top_k": 5})
    assert dense.status_code == 200 and dense.json()["results"]
    with factory() as db:
        reader = db.get(User, owner["id"])
        sparse_ids = retrieval._fts_ids(db, reader, kb["id"], "INC-401", 25)
        assert csv_source["faiss_int_id"] in sparse_ids

    rerank_calls = []

    class MockReranker:
        def predict(self, pairs, show_progress_bar=False):
            rerank_calls.append(len(pairs))
            return np.arange(len(pairs), dtype=np.float32)

    monkeypatch.setattr(settings, "enable_reranker", True)
    monkeypatch.setattr(retrieval, "_reranker", lambda: MockReranker())
    with factory() as db:
        reader = db.get(User, owner["id"])
        ranked = retrieval.search_evidence(db, reader, kb["id"], "RUNTIME-43 readiness", mode="advanced", top_k=1)
    assert len(ranked) == 1 and rerank_calls and rerank_calls[0] > 1

    source = client.get(f"/api/v1/documents/{pdf_source['document_id']}/source?chunk_id={pdf_source['chunk_id']}")
    assert source.status_code == 200 and "RUNTIME-43" in source.json()["source_text"]

    # Dispose the pool to simulate a backend restart, then reconnect to the same file-backed database.
    engine.dispose()
    assert client.get(f"/api/v1/knowledge-bases/{kb['id']}/jobs").status_code == 200
    with factory() as db:
        original_ids = set(db.scalars(select(Chunk.id).join(DocumentVersion).where(DocumentVersion.document_id == pdf["document_id"])).all())
        document = db.get(Document, pdf["document_id"])
        assert document and document.status == "indexed"
        original_file_path = db.scalar(select(DocumentVersion.file_path).where(DocumentVersion.document_id == document.id, DocumentVersion.version == 1))
        assert db.scalar(select(DocumentVersion.id).where(DocumentVersion.document_id == document.id, DocumentVersion.version == 1))
        assert db.execute(text("SELECT chunk_id FROM fts_chunks WHERE text LIKE :needle"), {"needle": "%INC-401%"}).first()

    session = client.post("/api/v1/chat/sessions", headers=csrf(client), json={"kb_id": kb["id"], "title": "New conversation"}).json()
    import app.api.routes as routes

    async def mock_answer(_db, _user, _kb_id, _query, mode="hybrid", **_kwargs):
        return {"answer": "Incident INC-401 is listed in the source [S1].", "citations": [{"source_id": "S1", "document_id": csv_source["document_id"], "filename": csv_source["filename"], "page": csv_source["page"], "section": csv_source["section"], "row": csv_source["row"], "chunk_id": csv_source["chunk_id"], "snippet": csv_source["text"]}], "model": "test-only", "latency_ms": 1, "abstained": False, "route": "simple"}

    monkeypatch.setattr(routes, "answer_query", mock_answer)
    response = client.post(f"/api/v1/chat/sessions/{session['id']}/messages", headers=csrf(client), json={"query": "What is INC-401?", "mode": "hybrid"})
    assert response.status_code == 201, response.text
    history = client.get(f"/api/v1/chat/sessions/{session['id']}/messages").json()
    assert history[-1]["citations"][0]["row"] == 2
    assert history[-1]["citations"][0]["viewer_url"].endswith(csv_source["chunk_id"])

    reindex = client.post(f"/api/v1/documents/{pdf['document_id']}/reindex", headers=csrf(client))
    assert reindex.status_code == 202, reindex.text
    worker._process_job(reindex.json()["job_id"])
    with factory() as db:
        assert not (original_ids & set(db.scalars(select(Chunk.id).join(DocumentVersion).where(DocumentVersion.document_id == pdf["document_id"])).all()))
        assert db.get(Document, pdf["document_id"]).current_version == 2
    assert original_file_path and not Path(original_file_path).exists()

    deleted = client.delete(f"/api/v1/documents/{csv['document_id']}", headers=csrf(client))
    assert deleted.status_code == 204
    assert client.get(f"/api/v1/documents/{csv['document_id']}").status_code == 404
    assert not any(item["filename"] == "support_sla.csv" for item in client.post("/api/v1/search", headers=csrf(client), json={"kb_id": kb["id"], "query": "INC-401", "mode": "hybrid", "top_k": 8}).json()["results"])
