"""Read-only synthetic RAG demo, isolated from the real database and user sessions."""
from collections import deque
from dataclasses import dataclass
import re
import secrets
import threading
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.security import COOKIE_NAME, verify_csrf
from app.rag.llm import ABSTENTION, generate_grounded_answer

router = APIRouter(prefix="/api/v1/guest")
GUEST_COOKIE = "nexusrag_guest"
TTL = 1800
QUERY_LIMIT = 10
MAX_SESSIONS = 16
MAX_STARTS = 12
START_WINDOW = 60
# Only public, invented examples. Never query owner documents, FTS, FAISS, DB,
# uploaded files, environment secrets or previous conversations in guest mode.
DOCUMENTS = (
    {"source_id": "S1", "filename": "Demo deployment runbook", "section": "HTTP 503", "text":
     "In the fictional Atlas service, an HTTP 503 after deployment requires checking readiness probes and the application error log first. "
     "If readiness remains unhealthy, notify the incident lead and follow the approved rollback runbook."},
    {"source_id": "S2", "filename": "Demo support handbook", "section": "Incident response", "text":
     "For a fictional priority-one incident, acknowledge the alert within 15 minutes and record the incident timeline. "
     "The incident lead coordinates communications and approves any remediation."},
    {"source_id": "S3", "filename": "Demo knowledge policy", "section": "Document review", "text":
     "The fictional Atlas team's knowledge documents are reviewed every 90 days. "
     "A document owner checks accuracy, updates obsolete instructions, and records the review date."},
    {"source_id": "S4", "filename": "Demo backup policy", "section": "Backup retention", "text":
     "The fictional Atlas service keeps daily backups for 14 days. "
     "A monthly restore exercise verifies that a backup can be recovered before it is needed."},
)
STOP = frozenset("what when where which should could would does after about please with from that this have there then how the and for are was were can its into why who they their your our not been has but will documented demo fictional atlas tell give explain first long".split())
ALIASES = {"kept": "keep", "keeps": "keep", "keeping": "keep", "checked": "check", "checking": "check", "reviews": "review", "reviewed": "review", "backups": "backup"}


def terms_of(value: str) -> set[str]:
    return {ALIASES.get(word, word) for word in re.findall(r"[a-z0-9]{2,}", value.lower()) if word not in STOP}


@dataclass
class GuestSession:
    expires: float
    remaining: int = QUERY_LIMIT


_sessions: dict[str, GuestSession] = {}
_starts = deque()
_lock = threading.Lock()
_generating = False


def local(request: Request):
    if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, detail={"code": "local_only", "message": "Guest demo is local only."})


def prune(now: float):
    for key in list(_sessions):
        if _sessions[key].expires <= now:
            del _sessions[key]
    while _starts and _starts[0] <= now - START_WINDOW:
        _starts.popleft()


def session_locked(request: Request) -> GuestSession:
    token = request.cookies.get(GUEST_COOKIE, "")
    prune(time.monotonic())
    current = _sessions.get(token)
    if current is None:
        raise HTTPException(401, detail={"code": "guest_expired", "message": "Guest session expired. Return to sign in and start a new demo."})
    return current


@router.post("/start")
def start(request: Request):
    local(request)
    verify_csrf(request)
    now = time.monotonic()
    with _lock:
        prune(now)
        if len(_starts) >= MAX_STARTS:
            raise HTTPException(429, detail={"code": "guest_rate_limit", "message": "Too many demo starts. Try again in a minute."})
        old = request.cookies.get(GUEST_COOKIE, "")
        if len(_sessions) >= MAX_SESSIONS and old not in _sessions:
            raise HTTPException(429, detail={"code": "guest_capacity", "message": "Guest demo capacity reached. Try again later."})
        _sessions.pop(old, None)
        token = secrets.token_urlsafe(32)
        _sessions[token] = GuestSession(now + TTL)
        _starts.append(now)
    response = JSONResponse({"expires_in": TTL, "remaining": QUERY_LIMIT, "documents": list(DOCUMENTS)})
    response.set_cookie(GUEST_COOKIE, token, httponly=True, secure=settings.app_env == "production",
                        samesite="strict", max_age=TTL, path="/")
    # A demo browser never inherits an owner cookie. A guest cookie is not a JWT
    # and cannot authenticate any ordinary private API route.
    response.delete_cookie(COOKIE_NAME, path="/", secure=settings.app_env == "production", httponly=True, samesite="strict")
    return response


@router.get("/documents")
def documents(request: Request):
    local(request)
    with _lock:
        current = session_locked(request)
        return {"documents": list(DOCUMENTS), "remaining": current.remaining}


@router.post("/logout")
def logout(request: Request):
    local(request)
    verify_csrf(request)
    with _lock:
        _sessions.pop(request.cookies.get(GUEST_COOKIE, ""), None)
    response = JSONResponse({"signed_out": True})
    response.delete_cookie(GUEST_COOKIE, path="/", secure=settings.app_env == "production", httponly=True, samesite="strict")
    return response


class Question(BaseModel):
    query: str = Field(min_length=2, max_length=500)


def retrieve(query: str) -> list[dict]:
    # A tiny, deterministic lexical retriever for four fixed synthetic passages.
    terms = terms_of(query)
    if not terms:
        return []
    identifiers = re.findall(r"\b[A-Za-z][A-Za-z0-9]*[-_][A-Za-z0-9_-]*\d[A-Za-z0-9_-]*\b", query)
    if identifiers or re.search(r"(?i)\b(password|secret|api key|access token|private documents)\b", query):
        return []
    ranked = []
    for doc in DOCUMENTS:
        words = terms_of(doc["filename"] + " " + doc["section"] + " " + doc["text"])
        overlap = len(terms & words)
        if overlap and overlap / len(terms) >= 0.5:
            ranked.append((overlap, doc))
    ranked.sort(key=lambda item: item[0], reverse=True)
    return [dict(doc) for _, doc in ranked[:2]]


@router.post("/ask")
async def ask(payload: Question, request: Request):
    global _generating
    local(request)
    verify_csrf(request)
    if not payload.query.strip():
        raise HTTPException(422, detail={"code": "empty_question", "message": "Enter a question about the demo sources."})
    with _lock:
        current = session_locked(request)
        if current.remaining <= 0:
            raise HTTPException(429, detail={"code": "guest_quota", "message": "The demo question limit has been reached."})
        if _generating:
            raise HTTPException(429, detail={"code": "guest_busy", "message": "The local demo is busy. Try again after the current answer."})
        current.remaining -= 1
        remaining = current.remaining
        _generating = True
    try:
        evidence = retrieve(payload.query)
        if not evidence:
            return {"answer": ABSTENTION, "citations": [], "remaining": remaining}
        try:
            answer = await generate_grounded_answer(payload.query, evidence)
        except RuntimeError:
            raise HTTPException(503, detail={"code": "guest_model_unavailable",
                                            "message": "The local AI model is unavailable or busy. Check Ollama and try again."}) from None
        ids = set(re.findall(r"\[(S\d+)\]", answer))
        citations = [doc for doc in evidence if doc["source_id"] in ids]
        if not citations or not ids.issubset({doc["source_id"] for doc in evidence}):
            answer, citations = ABSTENTION, []
        return {"answer": answer, "citations": citations, "remaining": remaining}
    finally:
        with _lock:
            _generating = False
