"""What a user chose for themselves: the look of the app, their defaults for new projects and
runs, and the model of each agent role."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.types.agent_role import AgentRole


@dataclass(slots=True, kw_only=True)
class RunDefaults:
    """The settings of a new run that the user set; None means not set."""

    review_checkpoints: list[str] | None = None
    max_steps: int | None = None
    max_cost_usd: float | None = None
    parameters: dict[str, object] | None = None


class Theme(StrEnum):
    """The colors of the app: light, dark, or those of the system of the device."""

    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class Language(StrEnum):
    """A language of the app and of the documents it writes."""

    EN = "en"
    VI = "vi"


# The language of the app and of the documents of a user who never chose one.
DEFAULT_LANGUAGE = Language.EN


class View(StrEnum):
    """How much of the work of the agents the app shows."""

    USER = "user"
    DEVELOPER = "developer"


@dataclass(slots=True, kw_only=True)
class UserSettings:
    """The settings of one user; a user who never changed one has the defaults."""

    user_id: UUID
    theme: Theme
    ui_language: Language
    preferred_view: View | None
    default_output_language: Language
    run_defaults: RunDefaults = field(default_factory=RunDefaults)
    notify_on_interrupt: bool
    notify_on_run_finished: bool
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelSetting:
    """The model a user chose for one agent role; a role without one uses the server default."""

    agent_role: AgentRole
    model_id: str
    temperature: float | None = None


@dataclass(frozen=True, slots=True)
class TemperatureRange:
    """The temperatures, both ends included, that a user may choose for a model."""

    lowest: float
    highest: float

    def includes(self, temperature: float) -> bool:
        """Whether the temperature is in the range."""
        return self.lowest <= temperature <= self.highest


MODEL_TEMPERATURES = TemperatureRange(lowest=0.0, highest=1.0)


def default_settings(user_id: UUID, now: datetime) -> UserSettings:
    """The settings of a user who never changed one, as of `now`."""
    return UserSettings(
        user_id=user_id,
        theme=Theme.SYSTEM,
        ui_language=DEFAULT_LANGUAGE,
        preferred_view=None,
        default_output_language=DEFAULT_LANGUAGE,
        notify_on_interrupt=True,
        notify_on_run_finished=True,
        created_at=now,
        updated_at=now,
    )
