"""The guest demo must never grant an owner session or access private documents."""
import pytest

from app.api import guest
from app.db.models import User
from sqlalchemy import func, select
from .conftest import bootstrap_owner, csrf

BASE = "/api/v1/guest"


@pytest.fixture(autouse=True)
def reset_guest():
    guest._sessions.clear()
    guest._starts.clear()
    yield
    guest._sessions.clear()
    guest._starts.clear()


def test_guest_isolated_from_owner_and_admin(client, database):
    bootstrap_owner(client)
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Private owner KB"}).json()
    assert client.post(BASE + "/start").status_code == 403
    response = client.post(BASE + "/start", headers=csrf(client))
    assert response.status_code == 200
    assert len(response.json()["documents"]) == 4
    assert client.cookies.get("nexusrag_access") is None
    assert "Private owner KB" not in response.text
    assert client.get(BASE + "/documents").status_code == 200
    for path in ["/auth/me", "/knowledge-bases", "/knowledge-bases/" + kb["id"], "/documents/unknown/source", "/admin/users", "/settings/models", "/chat/sessions"]:
        assert client.get("/api/v1" + path).status_code == 401
    assert client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Guest write"}).status_code == 401
    with database[1]() as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
    cookie = client.cookies.get(guest.GUEST_COOKIE)
    client.cookies.set("nexusrag_access", cookie)
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post(BASE + "/logout", headers=csrf(client)).status_code == 200
    assert client.get(BASE + "/documents").status_code == 401


def test_demo_answers_only_synthetic_evidence_and_quota(client, monkeypatch):
    calls = []
    async def generate(query, evidence):
        calls.append(evidence)
        return evidence[0]["text"] + " [" + evidence[0]["source_id"] + "]"
    monkeypatch.setattr(guest, "generate_grounded_answer", generate)
    assert client.post(BASE + "/ask", headers=csrf(client), json={"query": "HTTP 503"}).status_code == 401
    client.post(BASE + "/start", headers=csrf(client))
    result = client.post(BASE + "/ask", headers=csrf(client), json={"query": "HTTP 503"}).json()
    assert result["citations"][0]["source_id"] == "S1"
    assert len(calls) == 1 and all(doc in guest.DOCUMENTS for doc in calls[0])
    assert result["remaining"] == guest.QUERY_LIMIT - 1
    unknown = client.post(BASE + "/ask", headers=csrf(client), json={"query": "What is the owner password?"}).json()
    assert unknown["answer"] == guest.ABSTENTION and unknown["citations"] == []
    for _ in range(guest.QUERY_LIMIT - 2):
        assert client.post(BASE + "/ask", headers=csrf(client), json={"query": "Unknown zebra facts"}).status_code == 200
    assert client.post(BASE + "/ask", headers=csrf(client), json={"query": "HTTP 503"}).status_code == 429


def test_guest_sessions_are_distinct_and_expire(client):
    client.post(BASE + "/start", headers=csrf(client))
    first = client.cookies.get(guest.GUEST_COOKIE)
    guest._sessions[first].remaining = 3
    client.cookies.clear()
    client.get("/api/v1/auth/csrf")
    client.post(BASE + "/start", headers=csrf(client))
    second = client.cookies.get(guest.GUEST_COOKIE)
    assert second != first
    assert client.get(BASE + "/documents").json()["remaining"] == guest.QUERY_LIMIT
    guest._sessions[second].expires = 0
    assert client.get(BASE + "/documents").status_code == 401
    client.cookies.clear()
    client.cookies.set(guest.GUEST_COOKIE, first)
    assert client.get(BASE + "/documents").json()["remaining"] == 3


def test_guest_start_rate_limit_and_model_error(client, monkeypatch):
    for _ in range(guest.MAX_STARTS):
        assert client.post(BASE + "/start", headers=csrf(client)).status_code == 200
    assert client.post(BASE + "/start", headers=csrf(client)).status_code == 429
    async def fail(*_args):
        raise RuntimeError("internal test exception")
    monkeypatch.setattr(guest, "generate_grounded_answer", fail)
    result = client.post(BASE + "/ask", headers=csrf(client), json={"query": "HTTP 503"})
    assert result.status_code == 503 and "internal test exception" not in result.text
    assert guest._generating is False


@pytest.mark.parametrize("question,source_id", [("What should I check for HTTP 503?", "S1"), ("How long are backups kept?", "S4"), ("When are knowledge documents reviewed?", "S3")])
def test_suggested_questions_retrieve_expected_source(question, source_id):
    assert guest.retrieve(question)[0]["source_id"] == source_id
