"""Pydantic shapes of the account feature (frontend Zod contracts)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from khoailanggraph.platform.serialization import IsoDatetime

# The values of the settings that a user chooses from.
Theme = Literal["light", "dark", "system"]
Language = Literal["en", "vi"]
View = Literal["user", "developer"]


class Me(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    id: str
    email: str
    display_name: str
    avatar_url: str | None
    role: str
    status: str
    email_verified_at: IsoDatetime | None
    last_login_at: IsoDatetime | None
    monthly_budget_usd: float | None
    created_at: IsoDatetime
    updated_at: IsoDatetime


class RegisterBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1)
    display_name: str = Field(min_length=1)


class LoginBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    email: str
    password: str


class PatchMeBody(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None
    avatar_url: str | None = None


class RunDefaultsShape(BaseModel):
    """RunDefaults: any subset; null means 'not set' (frontend contract)."""

    model_config = ConfigDict(extra="forbid")

    review_checkpoints: list[str] | None = None
    max_steps: int | None = None
    max_cost_usd: float | None = None
    parameters: dict[str, object] | None = None


class UserSettings(BaseModel):  # noqa: D101 - older than the rule
    model_config = ConfigDict(extra="forbid")

    user_id: str
    theme: Theme
    ui_language: Language
    preferred_view: View | None
    default_output_language: Language
    default_run_config: RunDefaultsShape
    notify_on_interrupt: bool
    notify_on_run_finished: bool
    created_at: IsoDatetime
    updated_at: IsoDatetime


class UserSettingsPatch(BaseModel):
    """The settings to change; a field left out keeps its value, and none can be null."""

    model_config = ConfigDict(extra="forbid")

    theme: Theme | None = None
    ui_language: Language | None = None
    preferred_view: View | None = None
    default_output_language: Language | None = None
    default_run_config: RunDefaultsShape | None = None
    notify_on_interrupt: bool | None = None
    notify_on_run_finished: bool | None = None
