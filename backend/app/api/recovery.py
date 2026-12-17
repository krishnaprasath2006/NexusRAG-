"""Optional email-based recovery for the existing local installation.

No password reset authority is provided by a browser response alone.
Only the inbox of the registered active account receives the random code.
"""
import hashlib
import hmac
import logging
import re
import secrets
import smtplib
import ssl
import threading
import time
from collections import deque
from email.message import EmailMessage

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, text, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import COOKIE_NAME, hash_password, verify_csrf
from app.db.models import AuditEvent, PasswordResetCode, User
from app.db.session import get_db
from app.schemas import NewPassword

router = APIRouter(prefix="/api/v1/auth")
logger = logging.getLogger("nexusrag.recovery")
CODE_TTL = 600
RESEND_SECONDS = 60
MAX_ATTEMPTS = 5
REQUEST_LIMIT = 8
REQUEST_WINDOW = 900
_request_times = deque()
_request_lock = threading.Lock()
GENERIC_MESSAGE = "If that email is registered and email delivery is available, a six-digit code will arrive shortly."
EMAIL_PATTERN = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", re.ASCII)


class RecoveryRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not EMAIL_PATTERN.fullmatch(value):
            raise ValueError("Enter your registered email address")
        return value


class RecoveryConfirm(RecoveryRequest, NewPassword):
    code: str = Field(pattern=r"^[0-9]{6}$", min_length=6, max_length=6)


def recovery_configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_username and
                settings.smtp_password.get_secret_value() and
                EMAIL_PATTERN.fullmatch(settings.smtp_from or settings.smtp_username))


def require_local_recovery(request: Request) -> None:
    verify_csrf(request)
    if request.client and request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, detail={"code": "local_only", "message": "Use the local NexusRAG application."})
    if not recovery_configured():
        raise HTTPException(503, detail={"code": "recovery_unavailable",
                                        "message": "Email recovery is not configured. Run scripts/configure-recovery-email.py locally and restart NexusRAG."})


def allow_request() -> bool:
    # Shared loopback budget also covers unknown addresses. The account-specific
    # cooldown and attempt count below survive process restarts.
    with _request_lock:
        now = time.monotonic()
        while _request_times and _request_times[0] <= now - REQUEST_WINDOW:
            _request_times.popleft()
        if len(_request_times) >= REQUEST_LIMIT:
            return False
        _request_times.append(now)
        return True


def code_digest(user_id: str, nonce: str, code: str) -> str:
    return hmac.new(settings.nexus_secret_key.encode("utf-8"),
                    f"password-recovery-v1:{user_id}:{nonce}:{code}".encode("ascii"),
                    hashlib.sha256).hexdigest()


def deliver_code(recipient: str, code: str) -> None:
    """Use authenticated TLS SMTP. Never log the address, code or credentials."""
    try:
        message = EmailMessage()
        sender = settings.smtp_from or settings.smtp_username
        message["From"] = sender
        message["To"] = recipient
        message["Subject"] = "NexusRAG password reset code"
        message.set_content(
            f"Your NexusRAG password reset code is {code}.\n\n"
            "It expires in 10 minutes and can be used only once. "
            "Do not share this code. If you did not request it, ignore this email."
        )
        context = ssl.create_default_context()
        if settings.smtp_security == "ssl":
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=context) as smtp:
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                smtp.send_message(message, from_addr=sender, to_addrs=[recipient])
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                smtp.send_message(message, from_addr=sender, to_addrs=[recipient])
    except (OSError, smtplib.SMTPException, ValueError):
        logger.warning("Recovery email delivery failed; check SMTP configuration and connectivity.")


@router.post("/password-reset/request", status_code=202)
def request_reset(payload: RecoveryRequest, request: Request, background: BackgroundTasks,
                  db: Session = Depends(get_db)):
    require_local_recovery(request)
    if not allow_request():
        raise HTTPException(429, detail={"code": "recovery_rate_limited", "message": "Too many recovery requests. Try again in 15 minutes."})
    # Serialize address lookup with local owner rotation, including code issuance.
    db.execute(text("BEGIN IMMEDIATE"))
    user = db.scalar(select(User).where(User.email == payload.email, User.is_active.is_(True)))
    if user is not None:
        now = int(time.time())
        code = f"{secrets.randbelow(1_000_000):06d}"
        nonce = secrets.token_hex(16)
        values = dict(nonce=nonce, digest=code_digest(user.id, nonce, code),
                      sent_at=now, expires_at=now + CODE_TTL, attempts=0)
        # The conditional upsert serializes competing requests in SQLite.
        statement = insert(PasswordResetCode).values(user_id=user.id, **values)
        statement = statement.on_conflict_do_update(
            index_elements=[PasswordResetCode.user_id], set_=values,
            where=PasswordResetCode.sent_at <= now - RESEND_SECONDS,
        )
        changed = db.execute(statement).rowcount
        db.commit()
        if changed == 1:
            background.add_task(deliver_code, user.email, code)
    # Identical status/body for nonexistent accounts, cooldown and successful requests.
    return {"message": GENERIC_MESSAGE, "expires_in": CODE_TTL, "resend_after": RESEND_SECONDS}


@router.post("/password-reset/confirm")
def confirm_reset(payload: RecoveryConfirm, request: Request, db: Session = Depends(get_db)):
    require_local_recovery(request)
    # Serialize address lookup with local owner rotation, including code issuance.
    db.execute(text("BEGIN IMMEDIATE"))
    user = db.scalar(select(User).where(User.email == payload.email, User.is_active.is_(True)))
    if user is not None:
        now = int(time.time())
        # Acquire the SQLite write lock and reserve one attempt before checking
        # the digest. Competing submissions cannot consume the same code twice.
        changed = db.execute(update(PasswordResetCode).where(
            PasswordResetCode.user_id == user.id,
            PasswordResetCode.expires_at > now,
            PasswordResetCode.attempts < MAX_ATTEMPTS,
        ).values(attempts=PasswordResetCode.attempts + 1)).rowcount
        if changed == 1:
            record = db.get(PasswordResetCode, user.id)
            if record and secrets.compare_digest(record.digest, code_digest(user.id, record.nonce, payload.code)):
                user.password_hash = hash_password(payload.password)
                record.digest = ""
                record.expires_at = 0
                db.add(AuditEvent(actor_id=user.id, action="auth.password_reset", target_type="user",
                                  target_id=user.id, success=True))
                db.commit()
                response = JSONResponse({"reset": True, "message": "Password updated. Sign in with your new password."})
                response.delete_cookie(COOKIE_NAME, path="/")
                return response
        db.commit()
    raise HTTPException(400, detail={"code": "invalid_recovery_code",
                                    "message": "Incorrect or expired code. Request a new code if needed."})
