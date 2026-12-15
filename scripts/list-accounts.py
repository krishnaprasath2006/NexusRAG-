"""Local OS owner diagnostic: list registered emails, never password hashes."""
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import settings
from sqlalchemy.engine import make_url

url = make_url(settings.database_url)
if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
    raise SystemExit("This utility requires the configured local SQLite database.")
path = Path(url.database)
if not path.is_absolute():
    path = ROOT / path
with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
    for email, role in db.execute("SELECT email, role FROM users WHERE is_active = 1 ORDER BY email"):
        print(f"{email} ({role})")
