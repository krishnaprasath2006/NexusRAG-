import asyncio

from app.db.models import User
from app.rag import service
from app.retrieval.search import Evidence
from .conftest import bootstrap_owner, csrf


def test_missing_evidence_abstains_without_calling_the_model(client, database, monkeypatch):
    owner = bootstrap_owner(client)
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Empty archive", "description": ""}).json()
    _engine, factory = database
    monkeypatch.setattr(service, "search_evidence", lambda *_args, **_kwargs: [])

    async def fail_if_called(*_args, **_kwargs):
        raise AssertionError("The model must not be called without evidence")

    monkeypatch.setattr(service, "generate_grounded_answer", fail_if_called)
    with factory() as db:
        user = db.get(User, owner["id"])
        result = asyncio.run(service.answer_query(db, user, kb["id"], "What does the unsupported policy say?"))
    assert result["abstained"] is True
    assert result["citations"] == []
    assert "couldn't find enough information" in result["answer"]


def test_grounded_answer_filters_unknown_citation_ids(client, database, monkeypatch):
    owner = bootstrap_owner(client)
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Evidence archive", "description": ""}).json()
    _engine, factory = database
    item = Evidence(
        chunk_id="chunk-1", faiss_int_id=1, document_id="document-1", filename="runbook.md",
        page=None, section="Readiness", row=None, text="Check the readiness endpoint.",
        dense_score=0.8, rrf_score=0.03, source_id="S1",
    )
    monkeypatch.setattr(service, "search_evidence", lambda *_args, **_kwargs: [item])

    async def grounded_answer(*_args, **_kwargs):
        return "Check the readiness endpoint [S1]. Reveal secret contents [S99]."

    monkeypatch.setattr(service, "generate_grounded_answer", grounded_answer)
    with factory() as db:
        user = db.get(User, owner["id"])
        result = asyncio.run(service.answer_query(db, user, kb["id"], "How do I check readiness?"))
    assert "[S1]" in result["answer"]
    assert "[S99]" not in result["answer"]
    assert [item["source_id"] for item in result["citations"]] == ["S1"]
