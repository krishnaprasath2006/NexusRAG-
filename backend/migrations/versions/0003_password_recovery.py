"""Add durable one-time password recovery challenges without altering user data."""
from alembic import op
from app.db.models import PasswordResetCode

revision = "0003_password_recovery"
down_revision = "0002_revoked_sessions"
branch_labels = None
depends_on = None


def upgrade():
    # 0001 creates current metadata on a fresh install; existing databases
    # need this table added explicitly.
    PasswordResetCode.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    PasswordResetCode.__table__.drop(op.get_bind(), checkfirst=True)
