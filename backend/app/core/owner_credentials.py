"""Local OS-authorized credential rotation, not an HTTP endpoint."""
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.api.recovery import EMAIL_PATTERN
from app.core.security import hash_password, verify_password
from app.db.models import AuditEvent, PasswordResetCode, User


def rotate_owner_credentials(db: Session, email: str, password: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        raise ValueError("Enter a valid new email address.")
    if not 12 <= len(password) <= 200 or not password.strip() or email in password.lower():
        raise ValueError("Use a unique password of 12 to 200 characters, without your email address.")
    # Serialize concurrent SQLite credential changes. Caller uses a fresh session.
    db.execute(text("BEGIN IMMEDIATE"))
    try:
        owners = db.scalars(select(User).where(User.role == "admin", User.is_active.is_(True)).limit(2)).all()
        if len(owners) != 1:
            raise ValueError("Credential rotation requires exactly one active installation owner.")
        owner = owners[0]
        if owner.email.lower() == email:
            raise ValueError("Enter a different email address from the current one.")
        if db.scalar(select(User.id).where(func.lower(User.email) == email, User.id != owner.id)):
            raise ValueError("This email address is already assigned to another account.")
        if verify_password(password, owner.password_hash):
            raise ValueError("Choose a different password from the old password.")
        owner.email = email
        owner.password_hash = hash_password(password)
        db.execute(delete(PasswordResetCode).where(PasswordResetCode.user_id == owner.id))
        db.add(AuditEvent(actor_id=owner.id, action="auth.owner_credentials_rotated",
                          target_type="user", target_id=owner.id, success=True))
        db.commit()
        return owner.id
    except Exception:
        db.rollback()
        raise
