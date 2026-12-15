"""Regression coverage for local release security and resource controls."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.pairing import _failures
from app.main import mount_frontend
from app.rag import llm
from .conftest import bootstrap_owner, csrf


def test_loopback_host_and_security_headers(client):
    ok = client.get("/api/v1/health/live", headers={"Host": "127.0.0.1:8000", "X-Request-ID": "safe-id"})
    assert ok.status_code == 200
    assert ok.headers["x-request-id"] == "safe-id"
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert ok.headers["x-frame-options"] == "DENY"
    assert ok.headers["referrer-policy"] == "no-referrer"
    assert ok.headers["cache-control"] == "no-store"
    blocked = client.get("/api/v1/auth/csrf", headers={"Host": "external.example"})
    assert blocked.status_code == 400
    assert blocked.json()["detail"]["code"] == "invalid_host"
    assert "set-cookie" not in blocked.headers
    unsafe = client.get("/api/v1/health/live", headers={"X-Request-ID": "unsafe id"})
    assert unsafe.headers["x-request-id"] != "unsafe id"
    assert client.get("/api/v1/health/live", headers={"Host": "[::1]:8000"}).status_code == 200


def test_unicode_setup_code_is_rejected_not_server_error(client):
    _failures.clear()
    try:
        result = client.post("/api/v1/auth/bootstrap", headers=csrf(client), json={
            "bootstrap_token": "த" * 12, "email": "owner@example.test",
            "display_name": "Owner", "password": "Abc12345",
        })
        assert result.status_code == 403
        assert result.json()["detail"]["code"] == "invalid_bootstrap_token"
    finally:
        _failures.clear()


def test_non_ascii_csrf_is_rejected(client):
    bootstrap_owner(client)
    response = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": b"\xff"})
    assert response.status_code == 403


@pytest.mark.parametrize("url", ["file://localhost/path", "http://localhost@outside.test", "http://user:pass@localhost:11434", "http://localhost:11434/?x=1", "http://localhost:99999"])
def test_invalid_ollama_origins_rejected(url):
    with pytest.raises(ValidationError):
        Settings(ollama_base_url=url)


def test_malformed_model_citation_abstains():
    evidence = [{"source_id": "S1", "text": "The readiness probe uses port 8080."}]
    for source_id in ([], {}, 42, None):
        assert llm.validated_quotes({"quotes": [{"source_id": source_id, "quote": evidence[0]["text"]}]}, evidence) == llm.ABSTENTION


def test_busy_generation_queue_has_deadline(monkeypatch):
    async def scenario():
        lock = asyncio.Lock()
        monkeypatch.setattr(llm, "_generation_lock", lock)
        monkeypatch.setattr(llm, "GENERATION_QUEUE_TIMEOUT_SECONDS", 0.01)
        async with llm._generation_slot():
            with pytest.raises(RuntimeError, match="busy"):
                async with llm._generation_slot():
                    pytest.fail("busy generation must not enter the slot")
        async with llm._generation_slot():
            assert lock.locked()
        assert not lock.locked()
    asyncio.run(scenario())


def test_incident_summary_and_logs_redacted_before_inference(client, monkeypatch):
    import app.api.routes as routes
    bootstrap_owner(client)
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Synthetic"}).json()
    captured = {}
    async def fake_answer(db, user, kb_id, query, **kwargs):
        captured.update(query=query, logs=kwargs["incident_context"])
        return {"answer": "No evidence.", "abstained": True, "citations": []}
    monkeypatch.setattr(routes, "answer_query", fake_answer)
    result = client.post("/api/v1/incidents/analyze", headers=csrf(client), json={
        "kb_id": kb["id"], "description": "Failure password=synthetic-only-secret",
        "redacted_logs": "token=synthetic-only-token",
    })
    assert result.status_code == 200
    assert "synthetic-only-secret" not in captured["query"]
    assert "synthetic-only-token" not in captured["logs"]
    assert "[REDACTED]" in captured["query"] and "[REDACTED]" in captured["logs"]


def test_compiled_frontend_mount_preserves_api_and_blocks_path_traversal(tmp_path):
    web = FastAPI()
    @web.get("/api/v1/health/live")
    def live():
        return {"status": "alive"}
    with pytest.raises(RuntimeError, match="build missing"):
        mount_frontend(web, tmp_path / "missing")
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<h1>NexusRAG</h1>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("not served", encoding="utf-8")
    mount_frontend(web, dist)
    with TestClient(web) as browser:
        assert "NexusRAG" in browser.get("/").text
        assert browser.get("/api/v1/health/live").json() == {"status": "alive"}
        assert browser.get("/api/v1/missing").status_code == 404
        assert browser.get("/%2e%2e/secret.txt").status_code == 404


def test_release_headers_include_csp(client, monkeypatch):
    monkeypatch.setattr(settings, "serve_frontend", True)
    response = client.get("/api/v1/health/live")
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert "connect-src 'self'" in response.headers["content-security-policy"]
