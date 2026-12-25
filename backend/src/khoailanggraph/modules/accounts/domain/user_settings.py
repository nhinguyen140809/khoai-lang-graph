"""What a user chose for themselves: the look of the app, their defaults for new projects and
runs, and the model of each agent role."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.shared.types.language import Language
from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.model_id import ModelId


class Theme(StrEnum):
    """The colors of the app: light, dark, or those of the system of the device."""

    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class View(StrEnum):
    """How much of the work of the agents the app shows."""

    USER = "user"
    DEVELOPER = "developer"


# The language of the app and of the documents of a user who never chose one.
DEFAULT_LANGUAGE = Language.EN


@dataclass(slots=True, kw_only=True)
class UserSettings:
    """The settings of one user; a user who never changed one has the defaults."""

    user_id: UserId
    theme: Theme
    ui_language: Language
    preferred_view: View | None
    default_output_language: Language
    run_defaults: RunDefaults = field(default_factory=RunDefaults)
    notify_on_interrupt: bool
    notify_on_run_finished: bool
    created_at: datetime
    updated_at: datetime

    def change[Setting: str](self, values: Mapping[Setting, object], now: datetime) -> bool:
        """Give each setting that `values` names, by its attribute name, the new value; True when
        one differs from the value it had, and only then the time of the last change moves."""
        changed = {name: value for name, value in values.items() if getattr(self, name) != value}
        for name, value in changed.items():
            setattr(self, name, value)
        if changed:
            self.updated_at = now
        return bool(changed)


@dataclass(frozen=True, slots=True, kw_only=True)
class ModelSetting:
    """The model a user chose for one agent role; a role without one uses the server default."""

    agent_role: AgentRole
    model_id: ModelId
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


def default_settings(user_id: UserId, now: datetime) -> UserSettings:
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
