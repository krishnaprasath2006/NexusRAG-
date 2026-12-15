import sqlite3
from sqlalchemy import select
from app.api import owner_setup
from app.core.config import settings
from app.api.local_launch import issue_launch_grant
from app.db.models import User, PasswordResetCode
from .conftest import bootstrap_owner, csrf

PATH = "/api/v1/auth/owner-credentials"
NEW = {"email": "newowner@example.test", "password": "New123"}


def test_browser_rotation_requires_owner_and_csrf(client, database):
    owner = bootstrap_owner(client)
    assert client.post(PATH, json=NEW).status_code == 403
    assert client.post(PATH, headers=csrf(client), json={**NEW, "password": "short"}).status_code == 422
    member = client.post("/api/v1/admin/users", headers=csrf(client), json={"email": "member@example.test", "display_name": "Member", "password": "Test12"})
    assert member.status_code == 201
    client.cookies.clear()
    client.get("/api/v1/auth/csrf")
    assert client.post(PATH, headers=csrf(client), json=NEW).status_code == 401
    assert client.post("/api/v1/auth/login", headers=csrf(client), json={"email": "member@example.test", "password": "Test12"}).status_code == 200
    assert client.post(PATH, headers=csrf(client), json=NEW).status_code == 403
    with database[1]() as db:
        assert db.get(User, owner["id"]).email == "owner@example.test"


def test_browser_rotation_after_desktop_grant_preserves_data_and_backup(client, database, monkeypatch):
    owner = bootstrap_owner(client)
    old_token = client.cookies.get("nexusrag_access")
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Preserve this"}).json()
    with database[1]() as db:
        grant = issue_launch_grant(db.get(User, owner["id"]))
        db.add(PasswordResetCode(user_id=owner["id"], nonce="a"*32, digest="b"*64, sent_at=1, expires_at=9999999999, attempts=0))
        db.commit()
    monkeypatch.setattr(settings, "local_workspace_launch", True)
    monkeypatch.setattr(settings, "owner_setup_on_launch", True)
    client.cookies.clear()
    client.get("/api/v1/auth/csrf")
    exchanged = client.post("/api/v1/auth/local-launch", headers=csrf(client), json={"grant": grant})
    assert exchanged.status_code == 200 and exchanged.json()["open_account_setup"] is True
    assert client.post(PATH, headers=csrf(client), json=NEW).status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    with database[1]() as db:
        assert db.get(PasswordResetCode, owner["id"]) is None
        assert db.get(User, owner["id"]).email == NEW["email"]
    from pathlib import Path
    snapshots = list((Path(database[0].url.database).parent / "backups").glob("*.sqlite3"))
    assert len(snapshots) == 1
    with sqlite3.connect(snapshots[0]) as backup:
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert backup.execute("SELECT email FROM users WHERE id=?", (owner["id"],)).fetchone()[0] == "owner@example.test"
    client.cookies.clear()
    client.cookies.set("nexusrag_access", old_token)
    assert client.get("/api/v1/auth/me").status_code == 401
    client.cookies.clear()
    client.get("/api/v1/auth/csrf")
    assert client.post("/api/v1/auth/login", headers=csrf(client), json={"email":"owner@example.test","password":"correct horse battery staple"}).status_code == 401
    assert client.post("/api/v1/auth/login", headers=csrf(client), json=NEW).json()["user"]["id"] == owner["id"]
    assert client.get("/api/v1/knowledge-bases/" + kb["id"]).json()["name"] == "Preserve this"


def test_backup_failure_leaves_credentials_unchanged(client, database, monkeypatch):
    owner = bootstrap_owner(client)
    def fail(_db):
        raise OSError("synthetic backup error")
    monkeypatch.setattr(owner_setup, "backup_current_database", fail)
    assert client.post(PATH, headers=csrf(client), json=NEW).status_code == 503
    assert client.get("/api/v1/auth/me").status_code == 200
    with database[1]() as db:
        assert db.get(User, owner["id"]).email == "owner@example.test"
