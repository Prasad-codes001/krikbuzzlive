from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    # Store naive UTC for consistent comparisons across SQLite and PostgreSQL.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=new_id)
    name = Column(String(80), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(16), nullable=False, default="fan", index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    predictions = relationship("Prediction", back_populates="user")
    chat_messages = relationship("ChatMessage", back_populates="user")


class Match(Base):
    __tablename__ = "matches"

    id = Column(String(64), primary_key=True)
    title = Column(String(160), nullable=False)
    series = Column(String(120), nullable=True)
    format = Column(String(40), nullable=True, default="T20")
    venue = Column(String(120), nullable=True)
    start_time = Column(DateTime(timezone=True), nullable=True)
    toss = Column(String(200), nullable=True)
    result = Column(String(300), nullable=True)
    status_text = Column(String(300), nullable=True)
    status = Column(String(16), nullable=False, default="live", index=True)

    team_a_name = Column(String(120), nullable=False)
    team_a_short = Column(String(8), nullable=False)
    team_b_name = Column(String(120), nullable=False)
    team_b_short = Column(String(8), nullable=False)
    squad_a = Column(JSON, nullable=False, default=list)
    squad_b = Column(JSON, nullable=False, default=list)

    max_overs = Column(Integer, nullable=False, default=20)
    max_wickets = Column(Integer, nullable=False, default=10)
    current_innings = Column(Integer, nullable=False, default=1)
    target = Column(Integer, nullable=True)

    striker = Column(String(80), nullable=True)
    non_striker = Column(String(80), nullable=True)
    next_batter_index = Column(Integer, nullable=False, default=2)

    last_seq = Column(Integer, nullable=False, default=0)
    simulator_state = Column(String(16), nullable=False, default="running")

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    balls = relationship("Ball", back_populates="match", cascade="all, delete-orphan")
    predictions = relationship("Prediction", back_populates="match", cascade="all, delete-orphan")
    chat_messages = relationship("ChatMessage", back_populates="match", cascade="all, delete-orphan")
    ai_commentary = relationship("AICommentary", back_populates="match", cascade="all, delete-orphan")
    innings_summaries = relationship("InningsSummary", back_populates="match", cascade="all, delete-orphan")


class Ball(Base):
    __tablename__ = "balls"
    __table_args__ = (
        UniqueConstraint("match_id", "seq", name="uq_balls_match_seq"),
        Index("ix_balls_match_seq", "match_id", "seq"),
        Index("ix_balls_match_innings_over", "match_id", "innings", "over_number"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    match_id = Column(String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    innings = Column(Integer, nullable=False, default=1)
    seq = Column(Integer, nullable=False)
    over_number = Column(Integer, nullable=False, default=0)
    ball_number = Column(Integer, nullable=False, default=1)
    runs = Column(Integer, nullable=False, default=0)
    extras = Column(Integer, nullable=False, default=0)
    extra_type = Column(String(24), nullable=True)
    is_legal = Column(Boolean, nullable=False, default=True)
    is_wicket = Column(Boolean, nullable=False, default=False)
    wicket_type = Column(String(40), nullable=True)
    dismissed_batter = Column(String(80), nullable=True)
    batter = Column(String(80), nullable=False)
    non_striker = Column(String(80), nullable=True)
    bowler = Column(String(80), nullable=False)
    total_runs = Column(Integer, nullable=False, default=0)
    total_wickets = Column(Integer, nullable=False, default=0)
    commentary = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    match = relationship("Match", back_populates="balls")


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "match_id", "innings", "over_number",
            name="uq_predictions_user_match_innings_over",
        ),
        Index("ix_predictions_match_over", "match_id", "innings", "over_number"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    match_id = Column(String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False, index=True)
    innings = Column(Integer, nullable=False, default=1)
    over_number = Column(Integer, nullable=False)
    predicted_over = Column(Integer, nullable=True, comment="The over this prediction is for")
    bucket = Column(String(8), nullable=False)
    status = Column(String(16), nullable=False, default="open", index=True)
    actual_runs = Column(Integer, nullable=True)
    points_earned = Column(Integer, nullable=True)
    is_correct = Column(Boolean, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    locked_at = Column(DateTime(timezone=True), nullable=True)
    scored_at = Column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="predictions")
    match = relationship("Match", back_populates="predictions")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_match_created", "match_id", "created_at"),
        Index("ix_chat_user_created", "user_id", "created_at"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    match_id = Column(String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    text = Column(String(1000), nullable=False)
    moderation_result = Column(String(24), nullable=False, default="approved")
    moderation_reason = Column(String(300), nullable=True)
    is_accepted = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    match = relationship("Match", back_populates="chat_messages")
    user = relationship("User", back_populates="chat_messages")


class ChatAttempt(Base):
    __tablename__ = "chat_attempts"
    __table_args__ = (
        Index("ix_chat_attempt_user_match_created", "user_id", "match_id", "created_at"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    match_id = Column(String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class AICommentary(Base):
    __tablename__ = "ai_commentary"
    __table_args__ = (
        UniqueConstraint("match_id", "ball_seq", name="uq_ai_commentary_match_seq"),
        Index("ix_ai_commentary_match_seq", "match_id", "ball_seq"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    match_id = Column(String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    ball_seq = Column(Integer, nullable=False)
    innings = Column(Integer, nullable=False, default=1)
    commentary_text = Column(Text, nullable=True)
    status = Column(String(16), nullable=False, default="pending", index=True)
    provider = Column(String(40), nullable=True)
    model = Column(String(120), nullable=True)
    error = Column(String(500), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    match = relationship("Match", back_populates="ai_commentary")


class InningsSummary(Base):
    __tablename__ = "innings_summaries"
    __table_args__ = (
        UniqueConstraint("match_id", "innings", name="uq_innings_summaries_match_innings"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    match_id = Column(String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    innings = Column(Integer, nullable=False)
    team = Column(String(120), nullable=False)
    highlights = Column(JSON, nullable=False, default=list)
    status = Column(String(16), nullable=False, default="pending", index=True)
    provider = Column(String(40), nullable=True)
    model = Column(String(120), nullable=True)
    error = Column(String(500), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    match = relationship("Match", back_populates="innings_summaries")


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    __table_args__ = (
        UniqueConstraint("match_id", "endpoint", name="uq_push_subscription_match_endpoint"),
        Index("ix_push_subscriptions_user_id", "user_id"),
        Index("ix_push_subscriptions_match_id", "match_id"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    match_id = Column(String(64), ForeignKey("matches.id", ondelete="CASCADE"), nullable=False)
    endpoint = Column(String(2048), nullable=False)
    p256dh = Column(String(256), nullable=False)
    auth = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class RoleChangeAudit(Base):
    __tablename__ = "role_change_audits"
    __table_args__ = (
        Index("ix_role_change_audits_target", "target_user_id"),
        Index("ix_role_change_audits_created_at", "created_at"),
    )

    id = Column(String(36), primary_key=True, default=new_id)
    actor_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    target_user_id = Column(String(36), ForeignKey("users.id"), nullable=False)
    previous_role = Column(String(16), nullable=False)
    new_role = Column(String(16), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
