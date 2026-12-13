"""Read-only Alembic revision guard used by startup and readiness checks.

Schema migrations remain an explicit operator action, never a side effect of a
health request. Importing this module does not modify the database.
"""
from functools import lru_cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session


@lru_cache(maxsize=1)
def expected_revision() -> str:
    config_path = Path(__file__).resolve().parents[2] / "alembic.ini"
    head = ScriptDirectory.from_config(Config(str(config_path))).get_current_head()
    if not head:
        raise RuntimeError("No Alembic migration head is configured.")
    return head


def schema_status(db: Session) -> tuple[bool, str | None, str]:
    """Return (is_current, current_revision, expected_revision); never migrate."""
    expected = expected_revision()
    try:
        current = db.scalar(text("SELECT version_num FROM alembic_version"))
    except SQLAlchemyError:
        current = None
    return current == expected, current, expected
