"""Passage-labeled retrieval evaluation. No generated or invented benchmark scores."""
import time
from statistics import median
from sqlalchemy import select
from app.db.models import Chunk, Document, DocumentVersion
from app.retrieval.search import search_evidence
from app.rag.graph import run_adaptive_search
from app.rag.service import _evidence_supported
from app.core.config import settings


def metric_summary(db, user, kb_id, method, dataset):
    if method == 'hybrid_rerank' and not settings.enable_reranker:
        return dict(method=method, queries=0, status='NOT MEASURED', reason='Reranking is disabled',
                    recall_at_5=None, recall_at_10=None, precision_at_5=None, mrr_at_10=None,
                    latency_p50_ms=None, latency_p95_ms=None, abstention_on_labeled_missing=None)
    corpus = db.execute(select(Chunk.id, Chunk.text, Document.original_filename).select_from(Chunk)
        .join(DocumentVersion, Chunk.document_version_id == DocumentVersion.id)
        .join(Document, DocumentVersion.document_id == Document.id).where(
        Document.kb_id == kb_id, Document.status == 'indexed', Document.current_version == DocumentVersion.version)).all()
    normalize = lambda s: ' '.join(s.lower().split())
    rows = []
    for sample in dataset:
        relevant = {row.id for row in corpus if row.original_filename == sample.get('expected_filename')
                    and normalize(sample.get('source_phrase') or '') in normalize(row.text)}
        start = time.perf_counter()
        if method == 'adaptive':
            results = run_adaptive_search(db, user, kb_id, sample['query'], mode='hybrid')
        else:
            results = search_evidence(db, user, kb_id, sample['query'], mode={'hybrid_rerank':'advanced'}.get(method, method), top_k=10)
        ids = [item.chunk_id for item in results[:10]]
        expected_missing = bool(sample.get('should_abstain'))
        row = {'query': sample['query'], 'latency_ms': round((time.perf_counter()-start)*1000, 3),
               'expected_missing': expected_missing, 'labeled_chunks': len(relevant),
               'evidence_abstained': not _evidence_supported(results, sample['query'])}
        if not expected_missing:
            row.update(recall_at_5=len(relevant.intersection(ids[:5])) / len(relevant) if relevant else 0,
                       recall_at_10=len(relevant.intersection(ids)) / len(relevant) if relevant else 0,
                       precision_at_5=len(relevant.intersection(ids[:5])) / 5,
                       mrr_at_10=next((1/(i+1) for i, value in enumerate(ids) if value in relevant), 0))
        rows.append(row)
    answerable = [row for row in rows if not row['expected_missing']]
    missing = [row for row in rows if row['expected_missing']]
    latency = sorted(row['latency_ms'] for row in rows)
    result = {key: round(sum(row[key] for row in answerable)/len(answerable), 4) if answerable else None
              for key in ('recall_at_5','recall_at_10','precision_at_5','mrr_at_10')}
    result.update(method=method, queries=len(rows), answerable_queries=len(answerable), status='MEASURED',
                  missing_labeled_sources=sum(row['labeled_chunks']==0 for row in answerable),
                  latency_p50_ms=round(median(latency), 3), latency_p95_ms=latency[min(len(latency)-1, int(.95*len(latency)))],
                  abstention_on_labeled_missing=sum(row['evidence_abstained'] for row in missing)/len(missing) if missing else None,
                  rows=rows)
    return result
