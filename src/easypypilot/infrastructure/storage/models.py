"""SQLAlchemy models for the EasyPyPilot schema.

See docs/spec.md §8.1. All timestamps are UTC; the UI renders local time.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    """Naive UTC timestamp: SQLite stores no timezone, now() is the boundary."""
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    """Declarative base for all tables."""


class TaskRow(Base):
    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    key: Mapped[str] = mapped_column(sa.String(64), unique=True, index=True)
    yougile_id: Mapped[str | None] = mapped_column(sa.String(64), index=True)
    board_id: Mapped[str | None] = mapped_column(sa.String(64))
    column_id: Mapped[str | None] = mapped_column(sa.String(64))
    title: Mapped[str] = mapped_column(sa.String(512))
    description_md: Mapped[str] = mapped_column(sa.Text, default="")
    status: Mapped[str] = mapped_column(sa.String(32), index=True, default="new")
    profile: Mapped[str] = mapped_column(sa.String(64), default="simple_fix")
    task_type: Mapped[str] = mapped_column(sa.String(32), default="feature")
    priority: Mapped[str] = mapped_column(sa.String(16), default="normal")
    projects_json: Mapped[list[Any]] = mapped_column(sa.JSON, default=list)
    budget_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON, default=dict)
    attempts: Mapped[int] = mapped_column(default=0)
    fix_attempts: Mapped[int] = mapped_column(default=0)
    round: Mapped[int] = mapped_column(default=0)
    paused_reason: Mapped[str | None] = mapped_column(sa.String(512))
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )
    accepted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class TaskEventRow(Base):
    __tablename__ = "task_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(sa.ForeignKey("tasks.id"), index=True)
    actor: Mapped[str] = mapped_column(sa.String(16))
    type: Mapped[str] = mapped_column(sa.String(64))
    payload_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON, default=dict)
    ts: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)


class StepRunRow(Base):
    __tablename__ = "step_runs"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(sa.ForeignKey("tasks.id"), index=True)
    run_id: Mapped[str] = mapped_column(sa.String(64), index=True)
    step: Mapped[str] = mapped_column(sa.String(32))
    attempt: Mapped[int] = mapped_column(default=1)
    status: Mapped[str] = mapped_column(sa.String(16), default="running")
    agent: Mapped[str | None] = mapped_column(sa.String(32))
    model: Mapped[str | None] = mapped_column(sa.String(128))
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(sa.Text)
    tokens_in: Mapped[int] = mapped_column(default=0)
    tokens_out: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)


class AgentRunRow(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(sa.ForeignKey("tasks.id"), index=True)
    step_run_id: Mapped[str | None] = mapped_column(sa.ForeignKey("step_runs.id"))
    agent: Mapped[str] = mapped_column(sa.String(32))
    model: Mapped[str] = mapped_column(sa.String(128))
    session_id: Mapped[str | None] = mapped_column(sa.String(256))
    started_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    exit_code: Mapped[int | None] = mapped_column()
    transcript_path: Mapped[str | None] = mapped_column(sa.String(1024))


class QuestionRow(Base):
    __tablename__ = "questions"

    id: Mapped[str] = mapped_column(sa.String(64), primary_key=True)
    task_id: Mapped[str] = mapped_column(sa.ForeignKey("tasks.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(sa.String(64))
    text: Mapped[str] = mapped_column(sa.Text)
    status: Mapped[str] = mapped_column(sa.String(16), default="open", index=True)
    answer: Mapped[str | None] = mapped_column(sa.Text)
    channel: Mapped[str] = mapped_column(sa.String(16), default="yougile")
    asked_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)
    answered_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class ArtifactRow(Base):
    __tablename__ = "artifacts"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[str] = mapped_column(sa.ForeignKey("tasks.id"), index=True)
    run_id: Mapped[str | None] = mapped_column(sa.String(64))
    kind: Mapped[str] = mapped_column(sa.String(64))
    path: Mapped[str] = mapped_column(sa.String(1024))
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)


class ProjectRow(Base):
    __tablename__ = "projects"

    name: Mapped[str] = mapped_column(sa.String(128), primary_key=True)
    path: Mapped[str] = mapped_column(sa.String(1024))
    forge: Mapped[str] = mapped_column(sa.String(16), default="local")
    remote_url: Mapped[str | None] = mapped_column(sa.String(1024))
    default_branch: Mapped[str] = mapped_column(sa.String(128), default="main")
    develop_branch: Mapped[str | None] = mapped_column(sa.String(128))
    strategy: Mapped[str] = mapped_column(sa.String(16), default="gitflow")
    checks_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON, default=dict)
    allowed_providers_json: Mapped[list[Any]] = mapped_column(sa.JSON, default=list)
    budget_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(default=True)


class AgentRow(Base):
    __tablename__ = "agents"

    name: Mapped[str] = mapped_column(sa.String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(sa.String(32))
    executable: Mapped[str] = mapped_column(sa.String(512))
    enabled: Mapped[bool] = mapped_column(default=True)
    default_model: Mapped[str | None] = mapped_column(sa.String(128))
    cost_mode: Mapped[str] = mapped_column(sa.String(16), default="free")
    limits_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON, default=dict)


class SettingRow(Base):
    __tablename__ = "settings"
    __table_args__ = (
        sa.UniqueConstraint("key", "scope", "scope_id", name="uq_settings_key_scope"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(sa.String(255), index=True)
    scope: Mapped[str] = mapped_column(sa.String(16), default="global")
    scope_id: Mapped[str] = mapped_column(sa.String(128), default="")
    value_json: Mapped[Any] = mapped_column(sa.JSON)
    updated_by: Mapped[str] = mapped_column(sa.String(64), default="cli")
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )


class SettingsHistoryRow(Base):
    __tablename__ = "settings_history"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    settings_id: Mapped[int] = mapped_column()
    key: Mapped[str] = mapped_column(sa.String(255), index=True)
    old_value_json: Mapped[Any | None] = mapped_column(sa.JSON)
    new_value_json: Mapped[Any] = mapped_column(sa.JSON)
    updated_by: Mapped[str] = mapped_column(sa.String(64))
    changed_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)


class UsageRow(Base):
    __tablename__ = "usage"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[str | None] = mapped_column(sa.String(64), index=True)
    provider: Mapped[str] = mapped_column(sa.String(64))
    model: Mapped[str] = mapped_column(sa.String(128))
    tokens_in: Mapped[int] = mapped_column(default=0)
    tokens_out: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    ts: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)


class MetricDailyRow(Base):
    __tablename__ = "metrics_daily"
    __table_args__ = (sa.Index("ix_metrics_daily_date_name", "date", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    date: Mapped[date] = mapped_column(sa.Date)
    name: Mapped[str] = mapped_column(sa.String(128))
    labels_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON, default=dict)
    value: Mapped[float] = mapped_column(default=0.0)


class OutboxRow(Base):
    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[str | None] = mapped_column(sa.String(64), index=True)
    kind: Mapped[str] = mapped_column(sa.String(64))
    payload_json: Mapped[dict[str, Any]] = mapped_column(sa.JSON, default=dict)
    status: Mapped[str] = mapped_column(sa.String(16), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(sa.Text)
    created_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), default=utcnow)
