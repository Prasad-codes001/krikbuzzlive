"""rate-limit chat attempts without storing rejected message content

Revision ID: 0004_chat_attempt_rate_limit
Revises: 0003_push_subscriptions
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_chat_attempt_rate_limit"
down_revision: Union[str, None] = "0003_push_subscriptions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chat_attempts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("match_id", sa.String(64), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_chat_attempt_user_match_created",
        "chat_attempts",
        ["user_id", "match_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_chat_attempt_user_match_created", table_name="chat_attempts")
    op.drop_table("chat_attempts")
