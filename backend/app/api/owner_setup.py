"""Authenticated browser credential replacement; never grant anonymous owner access."""
from pathlib import Path
import runpy

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.owner_credentials import rotate_owner_credentials
from app.core.security import COOKIE_NAME, CSRF_COOKIE, clear_login_failures, get_current_user, password_binding, verify_csrf
from app.db.models import User
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/auth")


class NewOwnerCredentials(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=6, max_length=200)


def backup_current_database(db: Session):
    url = db.get_bind().url
    if url.get_backend_name() != "sqlite" or not url.database or url.database == ":memory:":
        raise RuntimeError("File-based SQLite is required.")
    database = Path(url.database).resolve()
    root = Path(__file__).resolve().parents[3]
    backup = runpy.run_path(str(root / "scripts" / "backup-and-migrate.py"))["backup_database"]
    # SQLite online backup includes committed WAL content and verifies integrity.
    return backup(database, database.parent / "backups")


@router.post("/owner-credentials")
def change_owner(payload: NewOwnerCredentials, request: Request,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    verify_csrf(request)
    if user.role != "admin" or not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, detail={"code": "owner_required", "message": "Only the signed-in local owner can replace these credentials."})
    owner_id, binding = user.id, password_binding(user)
    db.rollback()
    try:
        backup_current_database(db)
    except Exception:
        raise HTTPException(503, detail={"code": "backup_failed", "message": "Could not verify a database backup. No credentials changed."}) from None
    try:
        rotate_owner_credentials(db, payload.email, payload.password,
                                 expected_owner_id=owner_id, expected_binding=binding)
    except ValueError as exc:
        raise HTTPException(400, detail={"code": "credentials_rejected", "message": str(exc)}) from None
    clear_login_failures(request)
    response = JSONResponse({"changed": True})
    response.delete_cookie(COOKIE_NAME, path="/", secure=settings.app_env == "production", httponly=True, samesite="strict")
    response.delete_cookie(CSRF_COOKIE, path="/", secure=settings.app_env == "production", samesite="strict")
    return response
