"""initial krikbuzz schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False, server_default="fan"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_role", "users", ["role"])

    op.create_table(
        "matches",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("series", sa.String(120), nullable=True),
        sa.Column("format", sa.String(40), nullable=True),
        sa.Column("venue", sa.String(120), nullable=True),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("toss", sa.String(200), nullable=True),
        sa.Column("result", sa.String(300), nullable=True),
        sa.Column("status_text", sa.String(300), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="live"),
        sa.Column("team_a_name", sa.String(120), nullable=False),
        sa.Column("team_a_short", sa.String(8), nullable=False),
        sa.Column("team_b_name", sa.String(120), nullable=False),
        sa.Column("team_b_short", sa.String(8), nullable=False),
        sa.Column("squad_a", sa.JSON(), nullable=False),
        sa.Column("squad_b", sa.JSON(), nullable=False),
        sa.Column("max_overs", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("max_wickets", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("current_innings", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("target", sa.Integer(), nullable=True),
        sa.Column("striker", sa.String(80), nullable=True),
        sa.Column("non_striker", sa.String(80), nullable=True),
        sa.Column("next_batter_index", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("last_seq", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("simulator_state", sa.String(16), nullable=False, server_default="running"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_matches_status", "matches", ["status"])

    op.create_table(
        "balls",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("match_id", sa.String(64), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("over_number", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ball_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("runs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extras", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("extra_type", sa.String(24), nullable=True),
        sa.Column("is_legal", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("is_wicket", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("wicket_type", sa.String(40), nullable=True),
        sa.Column("dismissed_batter", sa.String(80), nullable=True),
        sa.Column("batter", sa.String(80), nullable=False),
        sa.Column("non_striker", sa.String(80), nullable=True),
        sa.Column("bowler", sa.String(80), nullable=False),
        sa.Column("total_runs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_wickets", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("commentary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("match_id", "seq", name="uq_balls_match_seq"),
    )
    op.create_index("ix_balls_match_seq", "balls", ["match_id", "seq"])
    op.create_index("ix_balls_match_innings_over", "balls", ["match_id", "innings", "over_number"])

    op.create_table(
        "predictions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("match_id", sa.String(64), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("over_number", sa.Integer(), nullable=False),
        sa.Column("bucket", sa.String(8), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="open"),
        sa.Column("actual_runs", sa.Integer(), nullable=True),
        sa.Column("points_earned", sa.Integer(), nullable=True),
        sa.Column("is_correct", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scored_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "user_id", "match_id", "innings", "over_number",
            name="uq_predictions_user_match_innings_over",
        ),
    )
    op.create_index("ix_predictions_user_id", "predictions", ["user_id"])
    op.create_index("ix_predictions_match_id", "predictions", ["match_id"])
    op.create_index("ix_predictions_status", "predictions", ["status"])
    op.create_index("ix_predictions_match_over", "predictions", ["match_id", "innings", "over_number"])

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("match_id", sa.String(64), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.String(1000), nullable=False),
        sa.Column("moderation_result", sa.String(24), nullable=False, server_default="approved"),
        sa.Column("moderation_reason", sa.String(300), nullable=True),
        sa.Column("is_accepted", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chat_match_created", "chat_messages", ["match_id", "created_at"])
    op.create_index("ix_chat_user_created", "chat_messages", ["user_id", "created_at"])

    op.create_table(
        "ai_commentary",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("match_id", sa.String(64), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("ball_seq", sa.Integer(), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("commentary_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("provider", sa.String(40), nullable=True),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("match_id", "ball_seq", name="uq_ai_commentary_match_seq"),
    )
    op.create_index("ix_ai_commentary_match_seq", "ai_commentary", ["match_id", "ball_seq"])
    op.create_index("ix_ai_commentary_status", "ai_commentary", ["status"])

    op.create_table(
        "innings_summaries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("match_id", sa.String(64), sa.ForeignKey("matches.id", ondelete="CASCADE"), nullable=False),
        sa.Column("innings", sa.Integer(), nullable=False),
        sa.Column("team", sa.String(120), nullable=False),
        sa.Column("highlights", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("provider", sa.String(40), nullable=True),
        sa.Column("model", sa.String(120), nullable=True),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("match_id", "innings", name="uq_innings_summaries_match_innings"),
    )
    op.create_index("ix_innings_summaries_status", "innings_summaries", ["status"])


def downgrade() -> None:
    for table in (
        "innings_summaries",
        "ai_commentary",
        "chat_messages",
        "predictions",
        "balls",
        "matches",
        "users",
    ):
        op.drop_table(table)
