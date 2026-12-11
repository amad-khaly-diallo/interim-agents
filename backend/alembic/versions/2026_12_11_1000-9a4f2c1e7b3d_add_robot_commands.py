"""add robot_commands and robot_announce approval type

Revision ID: 9a4f2c1e7b3d
Revises: 28e0d72a27a8
Create Date: 2026-12-11 10:00:00

CHECK constraints are not compared by autogenerate: written by hand.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '9a4f2c1e7b3d'
down_revision: Union[str, Sequence[str], None] = '28e0d72a27a8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = (
    "'book_interview', 'send_candidate_message', 'propose_candidates_to_client', "
    "'accept_application', 'reject_application'"
)
NEW = OLD + ", 'robot_announce'"


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint(op.f('ck_approvals_action_type_valid'), 'approvals', type_='check')
    op.create_check_constraint('action_type_valid', 'approvals', f"action_type IN ({NEW})")

    op.create_table(
        'robot_commands',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('command', sa.String(length=20), nullable=False),
        sa.Column('payload_json', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('text', sa.String(length=300), nullable=False),
        sa.Column('status', sa.String(length=20), server_default='pending', nullable=False),
        sa.Column('created_by', sa.String(length=50), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('approval_id', sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "command IN ('greet', 'announce', 'guide', 'idle')",
            name=op.f('ck_robot_commands_command_valid'),
        ),
        sa.CheckConstraint(
            "status IN ('pending', 'done', 'failed', 'expired')",
            name=op.f('ck_robot_commands_status_valid'),
        ),
        sa.ForeignKeyConstraint(
            ['approval_id'], ['approvals.id'],
            name=op.f('fk_robot_commands_approval_id_approvals'), ondelete='SET NULL',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_robot_commands')),
    )
    op.create_index(op.f('ix_robot_commands_approval_id'), 'robot_commands', ['approval_id'], unique=False)
    op.create_index(op.f('ix_robot_commands_status'), 'robot_commands', ['status'], unique=False)
    op.create_index('ix_robot_commands_created_by_created_at', 'robot_commands', ['created_by', 'created_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_robot_commands_created_by_created_at', table_name='robot_commands')
    op.drop_index(op.f('ix_robot_commands_status'), table_name='robot_commands')
    op.drop_index(op.f('ix_robot_commands_approval_id'), table_name='robot_commands')
    op.drop_table('robot_commands')

    op.execute("DELETE FROM approvals WHERE action_type = 'robot_announce'")
    op.drop_constraint(op.f('ck_approvals_action_type_valid'), 'approvals', type_='check')
    op.create_check_constraint('action_type_valid', 'approvals', f"action_type IN ({OLD})")
