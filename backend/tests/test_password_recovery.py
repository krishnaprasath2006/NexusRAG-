"""Use isolated SQLite and fake mail delivery; never send real email in CI."""
import time

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.api import recovery
from app.core.config import settings
from app.db.models import PasswordResetCode, User
from .conftest import bootstrap_owner, csrf

EMAIL = "owner@example.test"
NEW = "NewSyntheticPassword12"
REQUEST = "/api/v1/auth/password-reset/request"
CONFIRM = "/api/v1/auth/password-reset/confirm"


@pytest.fixture
def mailbox(monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_username", "sender@example.test")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("synthetic-test-only"))
    monkeypatch.setattr(settings, "smtp_from", "sender@example.test")
    messages = []
    monkeypatch.setattr(recovery, "deliver_code", lambda email, code: messages.append((email, code)))
    recovery._request_times.clear()
    yield messages
    recovery._request_times.clear()


def request_code(client, email=EMAIL):
    return client.post(REQUEST, headers=csrf(client), json={"email": email})


def confirm(client, code, email=EMAIL):
    return client.post(CONFIRM, headers=csrf(client), json={"email": email, "code": code, "password": NEW})


def test_recovery_changes_password_revokes_sessions_and_keeps_kb(client, database, mailbox):
    owner = bootstrap_owner(client)
    previous = client.cookies.get("nexusrag_access")
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Keep this archive"}).json()
    reply = request_code(client)
    assert reply.status_code == 202 and len(mailbox) == 1
    recipient, code = mailbox[0]
    assert recipient == EMAIL and len(code) == 6 and code not in reply.text
    with database[1]() as db:
        record = db.get(PasswordResetCode, owner["id"])
        assert record.digest != code and len(record.digest) == 64
    wrong = "000000" if code != "000000" else "111111"
    assert confirm(client, wrong).status_code == 400
    assert confirm(client, code).status_code == 200
    assert confirm(client, code).status_code == 400
    client.cookies.set("nexusrag_access", previous)
    assert client.get("/api/v1/auth/me").status_code == 401
    client.cookies.clear()
    client.get("/api/v1/auth/csrf")
    assert client.post("/api/v1/auth/login", headers=csrf(client), json={"email": EMAIL, "password": "correct horse battery staple"}).status_code == 401
    assert client.post("/api/v1/auth/login", headers=csrf(client), json={"email": EMAIL, "password": NEW}).status_code == 200
    assert client.get(f"/api/v1/knowledge-bases/{kb['id']}").json()["name"] == "Keep this archive"


def test_unknown_email_and_cooldown_are_generic(client, mailbox):
    bootstrap_owner(client)
    known = request_code(client)
    unknown = request_code(client, "unknown@example.test")
    repeated = request_code(client)
    assert known.status_code == unknown.status_code == repeated.status_code == 202
    assert known.json() == unknown.json() == repeated.json()
    assert len(mailbox) == 1
    assert confirm(client, mailbox[0][1], "unknown@example.test").status_code == 400


def test_attempt_limit_survives_new_requests_and_expiry(client, database, mailbox):
    owner = bootstrap_owner(client)
    assert request_code(client).status_code == 202
    code = mailbox[0][1]
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        assert confirm(client, wrong).status_code == 400
    assert confirm(client, code).status_code == 400
    assert request_code(client).status_code == 202 and len(mailbox) == 1
    with database[1]() as db:
        record = db.get(PasswordResetCode, owner["id"])
        assert record.attempts == 5
        record.sent_at = int(time.time()) - 61
        db.commit()
    assert request_code(client).status_code == 202 and len(mailbox) == 2
    with database[1]() as db:
        record = db.get(PasswordResetCode, owner["id"])
        record.expires_at = int(time.time()) - 1
        db.commit()
    assert confirm(client, mailbox[1][1]).status_code == 400


def test_disabled_recovery_and_missing_csrf(client, monkeypatch, mailbox):
    bootstrap_owner(client)
    assert client.post(REQUEST, json={"email": EMAIL}).status_code == 403
    monkeypatch.setattr(settings, "smtp_host", "")
    assert request_code(client).status_code == 503
    assert not mailbox


def test_global_request_rate_limit_includes_unknown_emails(client, mailbox):
    for _ in range(recovery.REQUEST_LIMIT):
        assert request_code(client, "unknown@example.test").status_code == 202
    assert request_code(client, "unknown@example.test").status_code == 429
    assert not mailbox


def test_delivery_uses_authenticated_tls_and_registered_recipient(monkeypatch):
    class SMTP:
        def __init__(self, host, port, **kwargs):
            assert host == "smtp.example.test" and port == 465 and kwargs["context"].check_hostname
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def login(self, username, password):
            assert username == "sender@example.test" and password == "fake-secret"
        def send_message(self, message, from_addr, to_addrs):
            assert to_addrs == [EMAIL] and "012345" in message.get_content()
            assert from_addr == "sender@example.test"
            assert "fake-secret" not in message.get_content()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.test")
    monkeypatch.setattr(settings, "smtp_port", 465)
    monkeypatch.setattr(settings, "smtp_security", "ssl")
    monkeypatch.setattr(settings, "smtp_username", "sender@example.test")
    monkeypatch.setattr(settings, "smtp_from", "sender@example.test")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("fake-secret"))
    monkeypatch.setattr(recovery.smtplib, "SMTP_SSL", SMTP)
    recovery.deliver_code(EMAIL, "012345")
