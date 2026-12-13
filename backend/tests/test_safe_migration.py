"""Prove that backups contain WAL data and corrupt input is rejected."""
import importlib.util
from pathlib import Path
import sqlite3

import pytest


def _script():
    path = Path(__file__).resolve().parents[2] / "scripts" / "backup-and-migrate.py"
    spec = importlib.util.spec_from_file_location("nexusrag_safe_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_backup_snapshots_uncheckpointed_wal_and_preserves_source(tmp_path):
    source = tmp_path / "source.db"
    with sqlite3.connect(source) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.execute("CREATE TABLE notes (body TEXT NOT NULL)")
        db.execute("INSERT INTO notes (body) VALUES ('keep my data')")
        db.commit()
        backed_up = _script().backup_database(source, tmp_path / "backups")
        assert backed_up.is_file()
        with sqlite3.connect(backed_up) as copy:
            assert copy.execute("SELECT body FROM notes").fetchone()[0] == "keep my data"
        assert db.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 1


def test_bad_database_never_creates_a_successful_backup(tmp_path):
    source = tmp_path / "invalid.db"
    source.write_bytes(b"not an sqlite database")
    with pytest.raises(sqlite3.DatabaseError):
        _script().backup_database(source, tmp_path / "backups")
    assert not list((tmp_path / "backups").glob("*.sqlite3"))
    assert source.read_bytes() == b"not an sqlite database"
