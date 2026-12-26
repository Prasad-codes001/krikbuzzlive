"""admin role change audit log

Revision ID: 0002_admin_audit
Revises: 0001_initial
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_admin_audit"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "role_change_audits",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("actor_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("target_user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("previous_role", sa.String(16), nullable=False),
        sa.Column("new_role", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_role_change_audits_target",
        "role_change_audits",
        ["target_user_id"],
    )
    op.create_index(
        "ix_role_change_audits_created_at",
        "role_change_audits",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_role_change_audits_created_at", table_name="role_change_audits")
    op.drop_index("ix_role_change_audits_target", table_name="role_change_audits")
    op.drop_table("role_change_audits")
