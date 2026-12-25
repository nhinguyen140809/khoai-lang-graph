"""The tables of the accounts: users, their sessions, their settings and their model settings."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.modules.accounts.domain.user import UserRole, UserStatus
from khoailanggraph.modules.accounts.domain.user_settings import DEFAULT_LANGUAGE, Theme
from khoailanggraph.shared.database.db import Base, StrEnumType
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.aggregate_ids import UserId


class UserRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "users"

    id: Mapped[UserId] = mapped_column(Uuid(), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String, unique=True, index=True, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[UserRole] = mapped_column(
        StrEnumType(UserRole), default=UserRole.USER, nullable=False
    )
    status: Mapped[UserStatus] = mapped_column(
        StrEnumType(UserStatus), default=UserStatus.ACTIVE, nullable=False
    )
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    monthly_budget_usd: Mapped[float | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SessionRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    user_id: Mapped[UserId] = mapped_column(Uuid(), ForeignKey("users.id"), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class UserSettingsRow(Base):  # noqa: D101 - older than the rule
    __tablename__ = "user_settings"

    user_id: Mapped[UserId] = mapped_column(Uuid(), ForeignKey("users.id"), primary_key=True)
    theme: Mapped[str] = mapped_column(String, default=Theme.SYSTEM, nullable=False)
    ui_language: Mapped[str] = mapped_column(String, default=DEFAULT_LANGUAGE, nullable=False)
    # Null until the user chooses one.
    preferred_view: Mapped[str | None] = mapped_column(String, nullable=True)
    default_output_language: Mapped[str] = mapped_column(
        String, default=DEFAULT_LANGUAGE, nullable=False
    )
    default_run_config_json: Mapped[bytes] = mapped_column(default=b"{}", nullable=False)
    notify_on_interrupt: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notify_on_run_finished: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class ModelSettingsRow(Base):
    """The model a user chose for one agent role (a role without a row uses the server default)."""

    __tablename__ = "user_model_settings"

    user_id: Mapped[UserId] = mapped_column(Uuid(), ForeignKey("users.id"), primary_key=True)
    agent_role: Mapped[AgentRole] = mapped_column(String, primary_key=True)
    model_id: Mapped[str] = mapped_column(String, nullable=False)
    temperature: Mapped[float | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


__all__ = [
    "ModelSettingsRow",
    "SessionRow",
    "UserRow",
    "UserSettingsRow",
]
