from sqlalchemy import select
import pytest

from app.api.local_launch import issue_launch_grant
from app.core.config import settings
from app.core.owner_credentials import rotate_owner_credentials
from app.core.security import hash_password
from app.db.models import PasswordResetCode, User
from .conftest import bootstrap_owner, csrf


def test_rotation_preserves_owner_kb_rejects_old_password_and_sessions(client, database, monkeypatch):
    owner = bootstrap_owner(client)
    old_session = client.cookies.get("nexusrag_access")
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Existing private archive"}).json()
    with database[1]() as db:
        grant = issue_launch_grant(db.get(User, owner["id"]))
        db.add(PasswordResetCode(user_id=owner["id"], nonce="n"*32, digest="d"*64, sent_at=1, expires_at=9999999999, attempts=0))
        db.commit()
    with database[1]() as db:
        assert rotate_owner_credentials(db, "NewOwner@example.test", "NewStrongSyntheticPassword12") == owner["id"]
        assert db.get(PasswordResetCode, owner["id"]) is None
    assert client.get("/api/v1/auth/me").status_code == 401
    monkeypatch.setattr(settings, "local_workspace_launch", True)
    assert client.post("/api/v1/auth/local-launch", headers=csrf(client), json={"grant": grant}).status_code == 401
    client.cookies.clear()
    client.get("/api/v1/auth/csrf")
    assert client.post("/api/v1/auth/login", headers=csrf(client), json={"email": "owner@example.test", "password": "correct horse battery staple"}).status_code == 401
    assert client.post("/api/v1/auth/login", headers=csrf(client), json={"email": "newowner@example.test", "password": "correct horse battery staple"}).status_code == 401
    result = client.post("/api/v1/auth/login", headers=csrf(client), json={"email": "newowner@example.test", "password": "NewStrongSyntheticPassword12"})
    assert result.status_code == 200 and result.json()["user"]["id"] == owner["id"]
    assert client.get(f"/api/v1/knowledge-bases/{kb['id']}").json()["name"] == "Existing private archive"
    client.cookies.clear()
    client.cookies.set("nexusrag_access", old_session)
    assert client.get("/api/v1/auth/me").status_code == 401


def test_rotation_refuses_duplicate_email_and_weak_password(client, database):
    owner = bootstrap_owner(client)
    with database[1]() as db:
        db.add(User(email="existing@example.test", password_hash=hash_password("AnotherSyntheticPassword"), display_name="Member", role="user"))
        db.commit()
    for email, password in [("Existing@example.test", "NewSyntheticPassword12"), ("bad-email", "NewSyntheticPassword12"), ("new@example.test", "short"), ("new@example.test", "correct horse battery staple")]:
        with database[1]() as db:
            with pytest.raises(ValueError):
                rotate_owner_credentials(db, email, password)
            assert db.get(User, owner["id"]).email == "owner@example.test"
