"""Explicit desktop launch, authorized by access to the local OS configuration.

No unauthenticated endpoint can issue a grant. The trusted local launcher
creates a short-lived, single-use grant; ordinary API sessions remain protected.
"""
import hashlib
import hmac
import secrets
import time

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import password_binding, verify_csrf
from app.api.routes import set_auth_cookies, user_public
from app.db.models import AuditEvent, RevokedSession, User
from app.db.session import get_db

router = APIRouter(prefix="/api/v1/auth")
AUDIENCE = "nexusrag-local-workspace-v1"
GRANT_TTL = 90


def launch_key() -> bytes:
    return hmac.new(settings.nexus_secret_key.encode("utf-8"), b"local-workspace-launch-v1", hashlib.sha256).digest()


def issue_launch_grant(user: User) -> str:
    settings.validate_secrets()
    if not user.is_active or user.role != "admin":
        raise ValueError("Only an active installation owner can use local workspace launch.")
    now = int(time.time())
    return jwt.encode({"sub": user.id, "aud": AUDIENCE, "iat": now, "exp": now + GRANT_TTL,
                       "jti": secrets.token_hex(16), "pwd": password_binding(user)}, launch_key(), algorithm="HS256")


class LaunchRequest(BaseModel):
    grant: str = Field(min_length=40, max_length=2048)


def invalid_grant():
    return HTTPException(401, detail={"code": "invalid_launch_grant",
                                      "message": "Workspace link expired or was already used. Restart using scripts/start-workspace.ps1."})


@router.post("/local-launch")
def exchange_launch(payload: LaunchRequest, request: Request, db: Session = Depends(get_db)):
    verify_csrf(request)
    if not settings.local_workspace_launch:
        raise HTTPException(403, detail={"code": "local_launch_disabled", "message": "Start the local workspace launcher first."})
    if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, detail={"code": "local_only", "message": "Workspace launch is local only."})
    try:
        claims = jwt.decode(payload.grant, launch_key(), algorithms=["HS256"], audience=AUDIENCE,
                            options={"require": ["sub", "aud", "iat", "exp", "jti", "pwd"]})
        nonce, binding = claims["jti"], claims["pwd"]
        if (not isinstance(nonce, str) or len(nonce) != 32 or not nonce.isascii()
                or not isinstance(binding, str) or not binding.isascii()
                or claims["exp"] - claims["iat"] > GRANT_TTL):
            raise invalid_grant()
    except (jwt.PyJWTError, TypeError, ValueError):
        raise invalid_grant() from None
    user = db.get(User, claims["sub"])
    if not user or not user.is_active or user.role != "admin" or not secrets.compare_digest(binding, password_binding(user)):
        raise invalid_grant()
    # Use the existing durable revocation table as a one-use nonce ledger.
    db.execute(delete(RevokedSession).where(RevokedSession.expires_at < int(time.time())))
    consumed = db.execute(insert(RevokedSession).values(
        jti="launch:" + nonce, expires_at=claims["exp"]
    ).on_conflict_do_nothing(index_elements=[RevokedSession.jti])).rowcount
    if consumed != 1:
        db.rollback()
        raise invalid_grant()
    db.add(AuditEvent(actor_id=user.id, action="auth.local_workspace_launch", target_type="user", target_id=user.id, success=True))
    db.commit()
    response = JSONResponse({"user": user_public(user), "open_account_setup": settings.owner_setup_on_launch})
    set_auth_cookies(response, user)
    return response
