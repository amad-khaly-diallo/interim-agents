"""add portal consent and single use invitation

Revision ID: 28e0d72a27a8
Revises: c7e7ce42173d
Create Date: 2026-12-02 16:56:00.549418

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '28e0d72a27a8'
down_revision: Union[str, Sequence[str], None] = 'c7e7ce42173d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('applications', sa.Column('booking_invitation_used_at', sa.DateTime(timezone=True), nullable=True))
    # Invitations become single-use: those already used (an interview was created since, or the
    # application left the bookable statuses) are consumed; the others stay active.
    op.execute("""
        UPDATE applications AS a
        SET booking_invitation_used_at = COALESCE(
                (SELECT max(i.created_at) FROM interviews i
                 WHERE i.application_id = a.id AND i.created_at >= a.booking_invited_at),
                a.updated_at),
            booking_invited_at = NULL,
            booking_invited_by = NULL
        WHERE a.booking_invited_at IS NOT NULL
          AND (a.status NOT IN ('pending', 'shortlisted')
               OR EXISTS (SELECT 1 FROM interviews i
                          WHERE i.application_id = a.id AND i.created_at >= a.booking_invited_at))
    """)

    op.add_column('portal_accesses', sa.Column('consent_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('portal_accesses', sa.Column('consent_version', sa.String(length=20), nullable=True))
    # The form already required consent, but its text had no version.
    op.execute("UPDATE portal_accesses SET consent_at = created_at, consent_version = 'unversioned'")
    op.alter_column('portal_accesses', 'consent_at', nullable=False)
    op.alter_column('portal_accesses', 'consent_version', nullable=False)


def downgrade() -> None:
    """Downgrade schema.

    Consumed invitations are not restored: they would become active again.
    """
    op.drop_column('portal_accesses', 'consent_version')
    op.drop_column('portal_accesses', 'consent_at')
    op.drop_column('applications', 'booking_invitation_used_at')
