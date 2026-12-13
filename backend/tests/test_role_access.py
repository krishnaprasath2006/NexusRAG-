"""Cross-role HTTP regression tests for local multi-user workspaces."""
from .conftest import bootstrap_owner, csrf


def _login(client, email):
    client.get("/api/v1/auth/csrf")
    response = client.post("/api/v1/auth/login", headers=csrf(client),
                           json={"email": email, "password": "correct horse battery staple" if email == "owner@example.test" else "synthetic-role-password"})
    assert response.status_code == 200, response.text


def test_viewer_editor_owner_permissions_and_csrf(client):
    owner = bootstrap_owner(client)
    assert owner["role"] == "admin"
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Team Runbooks"}).json()
    kb_id = kb["id"]
    for email, role in [("viewer@example.test", "viewer"), ("editor@example.test", "editor")]:
        created = client.post("/api/v1/admin/users", headers=csrf(client),
                              json={"email": email, "password": "synthetic-role-password", "display_name": role.title()})
        assert created.status_code == 201, created.text
        membership = client.post(f"/api/v1/knowledge-bases/{kb_id}/members", headers=csrf(client),
                                 json={"email": email, "role": role})
        assert membership.status_code == 201, membership.text

    assert len(client.get(f"/api/v1/knowledge-bases/{kb_id}/members").json()) == 3

    client.post("/api/v1/auth/logout", headers=csrf(client))
    _login(client, "viewer@example.test")
    assert client.get(f"/api/v1/knowledge-bases/{kb_id}").json()["role"] == "viewer"
    assert client.post(f"/api/v1/knowledge-bases/{kb_id}/documents", headers=csrf(client),
                       files={"file": ("runbook.txt", b"Readiness uses port 8080.")}).status_code == 403
    assert client.patch(f"/api/v1/knowledge-bases/{kb_id}", headers=csrf(client),
                        json={"name": "Viewer rename"}).status_code == 403
    assert client.get(f"/api/v1/knowledge-bases/{kb_id}/members").status_code == 403
    assert client.delete(f"/api/v1/knowledge-bases/{kb_id}", headers=csrf(client)).status_code == 403
    assert client.post("/api/v1/search", json={"kb_id": kb_id, "query": "readiness"}).status_code == 403
    viewer_chat = client.post("/api/v1/chat/sessions", headers=csrf(client), json={"kb_id": kb_id})
    assert viewer_chat.status_code == 201, viewer_chat.text

    client.post("/api/v1/auth/logout", headers=csrf(client))
    _login(client, "editor@example.test")
    assert client.get(f"/api/v1/knowledge-bases/{kb_id}").json()["role"] == "editor"
    assert client.patch(f"/api/v1/knowledge-bases/{kb_id}", headers=csrf(client),
                        json={"name": "Editor rename"}).status_code == 403
    assert client.post(f"/api/v1/knowledge-bases/{kb_id}/members", headers=csrf(client),
                       json={"email": "viewer@example.test", "role": "editor"}).status_code == 403
    uploaded = client.post(f"/api/v1/knowledge-bases/{kb_id}/documents", headers=csrf(client),
                           data={"visibility": "kb"},
                           files={"file": ("runbook.txt", b"Readiness uses port 8080.")})
    assert uploaded.status_code == 202, uploaded.text
    assert uploaded.json()["status"] == "queued"
    assert len(client.get(f"/api/v1/knowledge-bases/{kb_id}/documents").json()) == 1

    client.post("/api/v1/auth/logout", headers=csrf(client))
    _login(client, "owner@example.test")
    assert client.get(f"/api/v1/chat/sessions/{viewer_chat.json()['id']}/messages").status_code == 404
    renamed = client.patch(f"/api/v1/knowledge-bases/{kb_id}", headers=csrf(client),
                           json={"name": "Updated Team Runbooks"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Updated Team Runbooks"


def test_unauthenticated_api_and_bad_file_type_rejected(client):
    assert client.get("/api/v1/knowledge-bases").status_code == 401
    bootstrap_owner(client)
    kb = client.post("/api/v1/knowledge-bases", headers=csrf(client), json={"name": "Upload rules"}).json()
    rejected = client.post(f"/api/v1/knowledge-bases/{kb['id']}/documents", headers=csrf(client),
                           files={"file": ("malware.exe", b"not-a-document")})
    assert rejected.status_code == 415
    assert client.get(f"/api/v1/knowledge-bases/{kb['id']}/documents").json() == []
