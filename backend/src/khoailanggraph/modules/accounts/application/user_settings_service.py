"""The settings of a user and the model of each agent role, checked against the workflow."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.modules.accounts.domain.user_settings import (
    MODEL_TEMPERATURES,
    default_settings,
)
from khoailanggraph.shared.types.errors import FieldProblem, fields_invalid

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from khoailanggraph.modules.accounts.application.ports import AgentRoles, RunDefaultsRules
    from khoailanggraph.modules.accounts.domain.repositories import (
        ModelSettingRepository,
        UserSettingsRepository,
    )
    from khoailanggraph.modules.accounts.domain.user_settings import (
        ModelSetting,
        Theme,
        UserSettings,
        View,
    )
    from khoailanggraph.shared.types.clock import Clock
    from khoailanggraph.shared.types.language import Language
    from khoailanggraph.shared.types.run_defaults import RunDefaults

_TEMPERATURE_OUT_OF_RANGE = messages.TEMPERATURE_OUT_OF_RANGE.format(
    lowest=MODEL_TEMPERATURES.lowest, highest=MODEL_TEMPERATURES.highest
)


class SettingField(StrEnum):
    """A setting of a user that a change may name, by its name in `UserSettings`."""

    THEME = "theme"
    UI_LANGUAGE = "ui_language"
    PREFERRED_VIEW = "preferred_view"
    DEFAULT_OUTPUT_LANGUAGE = "default_output_language"
    RUN_DEFAULTS = "run_defaults"
    NOTIFY_ON_INTERRUPT = "notify_on_interrupt"
    NOTIFY_ON_RUN_FINISHED = "notify_on_run_finished"


@dataclass(frozen=True, slots=True, kw_only=True)
class SettingsChanges:
    """The settings to change: those that `given` names take the value here, and none of them
    may be None."""

    given: frozenset[SettingField] = frozenset()
    theme: Theme | None = None
    ui_language: Language | None = None
    preferred_view: View | None = None
    default_output_language: Language | None = None
    run_defaults: RunDefaults | None = None
    notify_on_interrupt: bool | None = None
    notify_on_run_finished: bool | None = None

    def values(self) -> dict[SettingField, object]:
        """The value of each setting that `given` names."""
        return {setting: getattr(self, setting) for setting in self.given}


class UserSettingsService:
    """Reads and changes the settings and the model settings of a user. A problem names its
    field as `UserSettings` does, and a model setting by its index in the list given."""

    def __init__(
        self,
        settings: UserSettingsRepository,
        model_settings: ModelSettingRepository,
        *,
        run_defaults_rules: RunDefaultsRules,
        agent_roles: AgentRoles,
        clock: Clock,
    ) -> None:
        self._settings = settings
        self._model_settings = model_settings
        self._run_defaults_rules = run_defaults_rules
        self._agent_roles = agent_roles
        self._clock = clock

    async def settings(self, user_id: UUID) -> UserSettings:
        """The settings of a user, kept with the defaults on the first read."""
        found = await self._settings.of_user(user_id)
        if found is not None:
            return found
        created = default_settings(user_id, self._clock())
        await self._settings.add(created)
        return created

    async def update_settings(self, user_id: UUID, changes: SettingsChanges) -> UserSettings:
        """Change the settings that the changes name, after checking all of them: none is None,
        and the run defaults follow the workflow."""
        values = changes.values()
        problems: list[FieldProblem] = [
            {"field": setting, "message": messages.SETTING_IS_NULL}
            for setting, value in sorted(values.items())
            if value is None
        ]
        if changes.run_defaults is not None and SettingField.RUN_DEFAULTS in changes.given:
            problems += self._run_defaults_rules.run_defaults_problems(
                SettingField.RUN_DEFAULTS, changes.run_defaults
            )
        if problems:
            raise fields_invalid(problems)
        settings = await self.settings(user_id)
        if not values:
            return settings
        for setting, value in values.items():
            setattr(settings, setting, value)
        settings.updated_at = self._clock()
        await self._settings.save(settings)
        return settings

    async def model_settings(self, user_id: UUID) -> Sequence[ModelSetting]:
        """The model the user chose for each agent role, by agent role."""
        return await self._model_settings.of_user(user_id)

    async def replace_model_settings(
        self, user_id: UUID, chosen: Sequence[ModelSetting]
    ) -> Sequence[ModelSetting]:
        """Replace the model of each agent role the user chose. Each role is a role of the
        workflow, given once, with a model that may serve it and a temperature in range."""
        problems = self._model_setting_problems(chosen)
        if problems:
            raise fields_invalid(problems)
        await self._model_settings.replace(user_id, chosen)
        return await self._model_settings.of_user(user_id)

    def _model_setting_problems(self, chosen: Sequence[ModelSetting]) -> list[FieldProblem]:
        roles = set(self._agent_roles.role_names())
        problems: list[FieldProblem] = []
        seen: set[str] = set()
        for index, setting in enumerate(chosen):
            prefix = str(index)
            if setting.agent_role not in roles:
                problems.append({"field": f"{prefix}.agent_role", "message": messages.NOT_A_ROLE})
            elif setting.agent_role in seen:
                problems.append({"field": f"{prefix}.agent_role", "message": messages.GIVEN_TWICE})
            seen.add(setting.agent_role)
            if setting.agent_role in roles:
                problems.extend(
                    {"field": f"{prefix}.model_id", "message": message}
                    for message in self._agent_roles.model_problems(
                        setting.agent_role, setting.model_id
                    )
                )
            temperature = setting.temperature
            if temperature is not None and not MODEL_TEMPERATURES.includes(temperature):
                problems.append(
                    {"field": f"{prefix}.temperature", "message": _TEMPERATURE_OUT_OF_RANGE}
                )
        return problems
