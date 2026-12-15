import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from sqlalchemy import delete

from app.core.config import settings
from app.db.models import User, RevokedSession
from app.db.session import get_db

ALGORITHM = "HS256"
COOKIE_NAME = "nexusrag_access"
CSRF_COOKIE = "nexusrag_csrf"
password_hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1)
_login_failures: dict[str, deque[float]] = defaultdict(deque)


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, encoded: str) -> bool:
    try:
        return password_hasher.verify(encoded, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def password_binding(user: User) -> str:
    # A keyed fingerprint, never the password hash itself, invalidates sessions
    # after a password change without keeping a list of all issued JWTs.
    return hmac.new(settings.nexus_secret_key.encode("utf-8"),
                    f"session-password-v1:{user.id}:{user.password_hash}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def issue_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": user.id, "iat": now, "exp": now + timedelta(minutes=30), "jti": secrets.token_hex(12), "pwd": password_binding(user)},
        settings.nexus_secret_key,
        algorithm=ALGORITHM,
    )


def csrf_token() -> str:
    return secrets.token_urlsafe(32)


def verify_csrf(request: Request) -> None:
    cookie = request.cookies.get(CSRF_COOKIE)
    header = request.headers.get("x-csrf-token")
    if not cookie or not header or not cookie.isascii() or not header.isascii() or not secrets.compare_digest(cookie, header):
        raise HTTPException(status_code=403, detail={"code": "csrf_failed", "message": "Refresh the page and try again."})


def login_allowed(request: Request) -> bool:
    now = time.monotonic()
    key = request.client.host if request.client else "unknown"
    failures = _login_failures[key]
    while failures and failures[0] < now - 900:
        failures.popleft()
    return len(failures) < 5


def record_login_failure(request: Request) -> None:
    key = request.client.host if request.client else "unknown"
    _login_failures[key].append(time.monotonic())


def clear_login_failures(request: Request) -> None:
    key = request.client.host if request.client else "unknown"
    _login_failures.pop(key, None)


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail={"code": "login_required", "message": "Sign in to continue."})
    try:
        payload = jwt.decode(token, settings.nexus_secret_key, algorithms=[ALGORITHM], options={"require": ["sub", "exp", "iat"]})
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail={"code": "session_expired", "message": "Your session expired. Sign in again."}) from None
    user = db.get(User, payload.get("sub"))
    if user is None or not user.is_active or not payload.get("jti") or db.get(RevokedSession, payload["jti"]):
        raise HTTPException(status_code=401, detail={"code": "login_required", "message": "Sign in to continue."})
    binding = payload.get("pwd")
    if not isinstance(binding, str) or not binding.isascii() or not secrets.compare_digest(binding, password_binding(user)):
        raise HTTPException(status_code=401, detail={"code": "session_expired", "message": "Sign in again."})
    return user


def revoke_session(request: Request, db: Session):
    payload = jwt.decode(request.cookies[COOKIE_NAME], settings.nexus_secret_key, algorithms=[ALGORITHM])
    db.execute(delete(RevokedSession).where(RevokedSession.expires_at < int(time.time())))
    if payload.get("jti") and not db.get(RevokedSession, payload["jti"]):
        db.add(RevokedSession(jti=payload["jti"], expires_at=payload["exp"]))


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail={"code": "admin_required", "message": "An install owner must perform this action."})
    return user
