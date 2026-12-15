"""No real user data or browser credentials in automated tests."""
import time

import jwt
import pytest

from app.api import local_launch
from app.core.config import settings
from app.core.security import hash_password
from app.db.models import User
from .conftest import bootstrap_owner, csrf

PATH = "/api/v1/auth/local-launch"


@pytest.fixture
def owner_grant(client, database):
    owner = bootstrap_owner(client)
    with database[1]() as db:
        grant = local_launch.issue_launch_grant(db.get(User, owner["id"]))
    client.cookies.clear()
    client.get("/api/v1/auth/csrf")
    return owner, grant


def test_local_launch_disabled_by_default(client, owner_grant, monkeypatch):
    monkeypatch.setattr(settings, "local_workspace_launch", False)
    assert client.post(PATH, headers=csrf(client), json={"grant": owner_grant[1]}).status_code == 403


def test_local_launch_keeps_auth_and_is_single_use(client, owner_grant, monkeypatch):
    monkeypatch.setattr(settings, "local_workspace_launch", True)
    owner, grant = owner_grant
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post(PATH, json={"grant": grant}).status_code == 403
    client.cookies.set("nexusrag_access", grant)
    assert client.get("/api/v1/auth/me").status_code == 401
    client.cookies.delete("nexusrag_access")
    result = client.post(PATH, headers=csrf(client), json={"grant": grant})
    assert result.status_code == 200 and result.json()["user"]["id"] == owner["id"]
    assert client.get("/api/v1/auth/me").status_code == 200
    assert client.post(PATH, headers=csrf(client), json={"grant": grant}).status_code == 401


def test_expired_and_password_changed_grants_fail(client, database, owner_grant, monkeypatch):
    monkeypatch.setattr(settings, "local_workspace_launch", True)
    owner, grant = owner_grant
    claims = jwt.decode(grant, local_launch.launch_key(), algorithms=["HS256"], audience=local_launch.AUDIENCE)
    claims["iat"] = int(time.time()) - 200
    claims["exp"] = claims["iat"] + local_launch.GRANT_TTL
    expired = jwt.encode(claims, local_launch.launch_key(), algorithm="HS256")
    assert client.post(PATH, headers=csrf(client), json={"grant": expired}).status_code == 401
    with database[1]() as db:
        db.get(User, owner["id"]).password_hash = hash_password("DifferentSyntheticPassword")
        db.commit()
    assert client.post(PATH, headers=csrf(client), json={"grant": grant}).status_code == 401


def test_non_owner_cannot_mint_grant():
    user = User(id="synthetic", email="viewer@example.test", display_name="Viewer",
                role="user", is_active=True, password_hash="synthetic")
    # Validate secrets first, so use a known non-secret test key.
    from unittest.mock import patch
    with patch.object(settings, "nexus_secret_key", "synthetic-key-" * 4):
        with pytest.raises(ValueError):
            local_launch.issue_launch_grant(user)
