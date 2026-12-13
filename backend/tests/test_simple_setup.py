"""Short-code first-run tests, lower password minimum, and setup throttling."""
from app.core.config import settings
from app.core.pairing import owner_setup_code, _failures
from .conftest import csrf


def test_short_code_is_deterministic_and_does_not_echo_secret():
    secret = "independent-private-test-secret-value-123456789"
    code = owner_setup_code(secret)
    assert code and len(code) == 13 and code[6] == "-"
    assert code == owner_setup_code(secret) and secret not in code
    assert owner_setup_code("replace-with-a-random-token") is None


def test_eight_character_password_and_short_code(client):
    _failures.clear()
    secret = settings.nexusrag_bootstrap_token
    response = client.post("/api/v1/auth/bootstrap", headers=csrf(client), json={
        "bootstrap_token": owner_setup_code(secret).lower().replace("-", ""),
        "display_name": "Owner", "email": "owner@example.test", "password": "Abc12345",
    })
    assert response.status_code == 201, response.text
    assert client.get("/api/v1/auth/me").status_code == 200
    second = client.post("/api/v1/auth/bootstrap", headers=csrf(client), json={
        "bootstrap_token": owner_setup_code(secret), "display_name": "Other",
        "email": "other@example.test", "password": "Abc12345",
    })
    assert second.status_code == 409
    _failures.clear()


def test_existing_long_secret_still_works(client):
    _failures.clear()
    result = client.post("/api/v1/auth/bootstrap", headers=csrf(client), json={
        "bootstrap_token": settings.nexusrag_bootstrap_token, "display_name": "Owner",
        "email": "owner@example.test", "password": "Abc12345",
    })
    assert result.status_code == 201, result.text
    _failures.clear()


def test_wrong_code_rate_limited(client):
    _failures.clear()
    for _ in range(5):
        response = client.post("/api/v1/auth/bootstrap", headers=csrf(client), json={
            "bootstrap_token": "AAAAAAAAAAAA", "display_name": "Owner",
            "email": "owner@example.test", "password": "Abc12345",
        })
        assert response.status_code == 403
    blocked = client.post("/api/v1/auth/bootstrap", headers=csrf(client), json={
        "bootstrap_token": owner_setup_code(settings.nexusrag_bootstrap_token),
        "display_name": "Owner", "email": "owner@example.test", "password": "Abc12345",
    })
    assert blocked.status_code == 429
    assert client.get("/api/v1/auth/status").json()["needs_bootstrap"]
    _failures.clear()


def test_short_password_rejected(client):
    _failures.clear()
    response = client.post("/api/v1/auth/bootstrap", headers=csrf(client), json={
        "bootstrap_token": owner_setup_code(settings.nexusrag_bootstrap_token),
        "display_name": "Owner", "email": "owner@example.test", "password": "short77",
    })
    assert response.status_code == 422
    _failures.clear()
