"""Persist session revocation across backend restarts."""
from alembic import op
from app.db.models import RevokedSession

revision = "0002_revoked_sessions"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    RevokedSession.__table__.create(op.get_bind(), checkfirst=True)


def downgrade():
    RevokedSession.__table__.drop(op.get_bind(), checkfirst=True)
