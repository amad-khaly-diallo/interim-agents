"""add reject_application approval type

Revision ID: 6b2e4c9a1f30
Revises: 1d9f7cb9278d
Create Date: 2026-12-01 17:01:00

CHECK constraints are not compared by autogenerate: written by hand.
"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '6b2e4c9a1f30'
down_revision: Union[str, Sequence[str], None] = '1d9f7cb9278d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = "'book_interview', 'send_candidate_message', 'propose_candidates_to_client', 'accept_application'"
NEW = OLD + ", 'reject_application'"


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f('ck_approvals_action_type_valid'), 'approvals', type_='check')
    op.create_check_constraint('action_type_valid', 'approvals', f"action_type IN ({NEW})")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM approvals WHERE action_type = 'reject_application'")
    op.drop_constraint(op.f('ck_approvals_action_type_valid'), 'approvals', type_='check')
    op.create_check_constraint('action_type_valid', 'approvals', f"action_type IN ({OLD})")
