"""Fail-safe SQLite backup before any Alembic upgrade.

Run from the repository root with the project's Python environment:
    python scripts/backup-and-migrate.py
    python scripts/backup-and-migrate.py --backup-only

No user data is deleted. The process refuses an invalid database, and the
snapshot remains in data/backups if migration fails. Supports DATABASE_URL
through the existing application Settings.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def backup_database(source: Path, directory: Path) -> Path:
    """Create a transactionally consistent copy, including uncheckpointed WAL pages."""
    source = source.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Database to back up not found: {source}")
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = directory / f"{source.stem}.{stamp}.{uuid4().hex[:8]}.sqlite3"
    temporary = directory / (target.name + ".partial")
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=30)) as original:
            check = original.execute("PRAGMA integrity_check").fetchone()
            if not check or check[0] != "ok":
                raise RuntimeError("Source SQLite integrity check failed; migration cancelled.")
            with closing(sqlite3.connect(temporary)) as snapshot:
                original.backup(snapshot)
                if snapshot.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Backup SQLite integrity check failed; migration cancelled.")
        os.replace(temporary, target)
        return target
    finally:
        if temporary.exists():
            temporary.unlink()


def run() -> int:
    parser = argparse.ArgumentParser(description="Back up SQLite then apply Alembic migrations.")
    parser.add_argument("--backup-only", action="store_true", help="Back up without migrating")
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "backend"))
    from app.core.config import settings
    from sqlalchemy.engine import make_url

    url = make_url(settings.database_url)
    if url.get_backend_name() != "sqlite" or url.database in (None, "", ":memory:"):
        raise RuntimeError("Safe migration supports a file-based SQLite DATABASE_URL only.")
    database = Path(url.database)
    if not database.is_absolute():
        database = ROOT / database
    database.parent.mkdir(parents=True, exist_ok=True)
    if database.exists():
        backup = backup_database(database, ROOT / "data" / "backups")
        print(f"Verified SQLite backup: {backup}", flush=True)
    elif args.backup_only:
        raise FileNotFoundError(f"Cannot back up a nonexistent database: {database}")
    else:
        print("New SQLite database: no existing data to back up.", flush=True)
    if args.backup_only:
        return 0
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", "upgrade", "head"],
        cwd=ROOT,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Alembic upgrade failed (exit {result.returncode}); original database was not deleted.")
    print("Database schema migrated to current Alembic head.", flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run())
    except Exception as exc:
        print(f"SAFE MIGRATION STOPPED: {exc}", file=sys.stderr)
        raise SystemExit(1)
