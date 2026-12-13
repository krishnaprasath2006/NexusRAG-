from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app


@asynccontextmanager
async def no_lifespan(_app):
    yield


@pytest.fixture
def database(tmp_path: Path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(text("CREATE VIRTUAL TABLE fts_chunks USING fts5(chunk_id UNINDEXED, text, tokenize='unicode61 remove_diacritics 2')"))
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    yield engine, factory
    engine.dispose()


@pytest.fixture
def client(database, tmp_path: Path, monkeypatch):
    _engine, factory = database
    monkeypatch.setattr(settings, "nexus_secret_key", "test-secret-key-" * 3)
    monkeypatch.setattr(settings, "nexusrag_bootstrap_token", "test-bootstrap-token-" * 3)
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    monkeypatch.setattr(settings, "faiss_index_dir", tmp_path / "faiss")
    monkeypatch.setattr(settings, "model_cache_dir", tmp_path / "models")
    monkeypatch.setattr(app.router, "lifespan_context", no_lifespan)

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        test_client.get("/api/v1/auth/csrf")
        yield test_client
    app.dependency_overrides.clear()


def csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("nexusrag_csrf", "")}


def bootstrap_owner(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/auth/bootstrap",
        headers=csrf(client),
        json={"bootstrap_token": "test-bootstrap-token-" * 3, "email": "owner@example.test", "password": "correct horse battery staple", "display_name": "Local Owner"},
    )
    assert response.status_code == 201, response.text
    return response.json()["user"]
