import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.db.models import User
from app.core.config import settings
import time
from app.retrieval.search import Evidence, search_evidence


class RetrievalState(TypedDict):
    query: str
    kb_id: str
    mode: str
    attempt: int
    evidence: list[Evidence]
    retry: bool


def _alternative_query(query: str) -> str:
    stop = {"what", "when", "where", "which", "should", "could", "would", "does", "after", "about", "please", "with", "from", "that", "this", "have", "there", "then"}
    words = re.findall(r"[\w.-]{2,}", query.lower())
    key_terms = [word for word in words if word not in stop]
    return " ".join(dict.fromkeys(key_terms))[:1000] or query


def run_adaptive_search(db, user: User, kb_id: str, query: str, mode: str = "advanced", trace: list | None = None) -> list[Evidence]:
    """One search plus at most one deterministic query refinement; recursion is capped."""

    def retrieve(state: RetrievalState) -> RetrievalState:
        started = time.perf_counter()
        state["evidence"] = search_evidence(db, user, kb_id, state["query"], state["mode"], top_k=12)
        state["retry"] = state["attempt"] < settings.rag_max_retry and (not state["evidence"] or max(x.dense_score for x in state["evidence"]) < .50)
        if trace is not None:
            trace.append({"node": "authorized_retrieval", "attempt": state['attempt'], "candidates": len(state['evidence']), "duration_ms": round((time.perf_counter() - started) * 1000, 2)})
        return state

    def rewrite(state: RetrievalState) -> RetrievalState:
        state["query"] = _alternative_query(state["query"])
        state["attempt"] += 1
        if trace is not None:
            trace.append({"node": "query_rewrite", "attempt": state['attempt']})
        return state

    def route(state: RetrievalState) -> str:
        return "rewrite" if state["retry"] else "done"

    graph = StateGraph(RetrievalState)
    graph.add_node("retrieve", retrieve)
    graph.add_node("rewrite", rewrite)
    graph.add_edge(START, "retrieve")
    graph.add_conditional_edges("retrieve", route, {"rewrite": "rewrite", "done": END})
    graph.add_edge("rewrite", "retrieve")
    result = graph.compile().invoke(
        {"query": query, "kb_id": kb_id, "mode": mode, "attempt": 0, "evidence": [], "retry": False},
        config={"recursion_limit": 6},
    )
    return result["evidence"]
