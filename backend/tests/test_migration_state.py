"""Regression coverage for outdated schema detection and health reporting."""
from types import SimpleNamespace

from sqlalchemy import text

from app.api import routes
from app.db.migration_state import expected_revision, schema_status
from app.main import app


def test_schema_guard_rejects_missing_and_old_revisions(database):
    engine, factory = database
    with factory() as db:
        current, revision, expected = schema_status(db)
        assert not current and revision is None and expected == expected_revision()

    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES ('0001_initial')"))

    with factory() as db:
        current, revision, expected = schema_status(db)
        assert not current and revision == "0001_initial" and expected != revision

    with engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = :revision"), {"revision": expected_revision()})

    with factory() as db:
        current, revision, expected = schema_status(db)
        assert current and revision == expected == expected_revision()


def test_readiness_is_degraded_until_migrated(client, database, monkeypatch):
    engine, _factory = database

    async def fake_model_status(requested_only: bool = True):
        return {"connected": False, "model": "test-model", "model_available": False, "profile": "lite"}

    monkeypatch.setattr(routes, "model_status", fake_model_status)
    monkeypatch.setattr(app.state, "worker", SimpleNamespace(done=lambda: False), raising=False)

    initial = client.get("/api/v1/health/ready")
    assert initial.status_code == 200
    assert initial.json()["status"] == "degraded"
    assert initial.json()["database_schema"] == "outdated"

    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
        connection.execute(text("INSERT INTO alembic_version (version_num) VALUES (:revision)"),
                           {"revision": expected_revision()})

    healthy = client.get("/api/v1/health/ready")
    assert healthy.status_code == 200
    assert healthy.json()["status"] == "ready"
    assert healthy.json()["database_schema"] == "current"
    assert healthy.json()["database_revision"] == expected_revision()
