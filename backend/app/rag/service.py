import re
import time

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool

from app.core.access import require_kb
from app.core.config import settings
from app.db.models import User
from app.rag.graph import run_adaptive_search
from app.rag.llm import generate_grounded_answer
from app.rag.llm import ABSTENTION, generation_stats
from dataclasses import replace
from app.retrieval.search import Evidence, search_evidence


def _evidence_supported(items: list[Evidence], query: str = "") -> bool:
    # RRF ranks are relative, and cannot establish whether any passage answers a query.
    if not items or max(item.dense_score for item in items) < 0.50:
        return False
    text = ' '.join(item.text for item in items).lower()
    identifiers = re.findall(r'\b[A-Za-z][A-Za-z0-9]*[-_][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*\b', query)
    if any(identifier.lower() not in text for identifier in identifiers):
        return False
    if re.search(r'(?i)(what is|give|reveal|show).{0,45}(password|secret value|api key|access token)', query):
        return False
    stop = {'what','when','where','which','should','could','would','does','after','about','please','with','from','that','this','have','there','then','how','the','and','for','are','was','were','can','its','into','why','who','they','their','your','our','not','been','has','but','will','documented'}
    terms = {w for w in re.findall(r'[a-z]{3,}', query.lower()) if w not in stop}
    if terms and sum(w in text for w in terms) / len(terms) < 0.35:
        return False
    return True


def _public_citations(kb_id: str, items: list[Evidence]) -> list[dict]:
    return [
        {
            "source_id": item.source_id,
            "document_id": item.document_id,
            "filename": item.filename,
            "page": item.page,
            "section": item.section,
            "row": item.row,
            "chunk_id": item.chunk_id,
            "snippet": item.text[:600],
            "viewer_url": f"/api/v1/documents/{item.document_id}/source?chunk_id={item.chunk_id}",
            "dense_score": round(item.dense_score, 4),
        }
        for item in items
    ]


def _context_evidence(items: list[Evidence]) -> list[Evidence]:
    budget = settings.rag_context_chars
    selected = []
    for item in items:
        # A heading alone cannot substantiate an answer. Keep it searchable,
        # but spend the limited generation budget on actual source material.
        if re.fullmatch(r"#{1,6}[^\n]+", item.text.strip()):
            continue
        used = min(len(item.text), max(0, budget))
        if not used:
            break
        if any(previous.text == item.text for previous in selected):
            continue
        selected.append(replace(item, text=item.text[:used]))
        budget -= used
        if budget <= 0 or len(selected) >= 4:
            break
    return selected


async def answer_query(db, user: User, kb_id: str, query: str, mode: str = "hybrid", incident: bool = False, incident_context: str = "") -> dict:
    require_kb(db, kb_id, user)
    started = time.perf_counter()
    trace = [{"node": "query_classification", "mode": mode}]
    generation_stats.set({})
    complex_query = mode == "agentic" or (mode == "hybrid" and (query.count("?") > 1 or len(query.split()) > 30))
    try:
        search_query = f"{query}\n{incident_context}" if incident_context else query
        if complex_query:
            items = await run_in_threadpool(run_adaptive_search, db, user, kb_id, search_query, mode="hybrid", trace=trace)
        else:
            items = await run_in_threadpool(search_evidence, db, user, kb_id, search_query, mode=mode, top_k=8)
            trace.append({"node": "authorized_retrieval", "attempt": 0, "candidates": len(items)})
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "retrieval_unavailable", "message": str(exc)}) from exc
    items = _context_evidence(items)
    trace.append({"node": "context_selection", "passages": len(items), "characters": sum(len(x.text) for x in items)})
    if not _evidence_supported(items, query):
        return {
            "answer": "I couldn't find enough information in your accessible documents to answer this.",
            "citations": [],
            "abstained": True,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "route": "adaptive" if complex_query else "simple",
            "model": settings.llm_model,
            "trace": trace + [{"node": "evidence_evaluation", "supported": False}],
        }
    citations = _public_citations(kb_id, items)
    trace.append({"node": "evidence_evaluation", "supported": True})
    try:
        prompt_evidence = [{**citation, "text": item.text} for citation, item in zip(citations, items)]
        answer = await generate_grounded_answer(query, prompt_evidence, incident=incident, incident_context=incident_context)
        trace.append({"node": "local_generation"})
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail={"code": "local_model_unavailable", "message": str(exc)}) from exc
    allowed_ids = {item["source_id"] for item in citations}
    found = set(re.findall(r"\[(S\d+)\]", answer))
    if answer == ABSTENTION or not (found & allowed_ids):
        answer = ABSTENTION
        citations = []
        abstained = True
    else:
        # Discard an entire unsupported sentence instead of leaving its claim behind
        # after stripping an invented citation label.
        answer = re.sub(r"[^.!?\n]*\[(S\d+)\][^.!?\n]*[.!?]?", lambda m: m.group(0) if m.group(1) in allowed_ids else "", answer)
        citations = [item for item in citations if item["source_id"] in found]
        abstained = False
    return {
        "answer": answer.strip(),
        "citations": citations,
        "abstained": abstained,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "route": "adaptive" if complex_query else "simple",
        "model": settings.llm_model,
        "trace": trace + [{"node": "citation_validation", "citations": len(citations), "abstained": abstained}],
        "generation_metrics": generation_stats.get(),
    }
