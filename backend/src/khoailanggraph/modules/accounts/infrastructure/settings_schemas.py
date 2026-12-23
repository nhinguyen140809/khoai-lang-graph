"""The request and response shapes of the settings of the signed-in user and of the model they
chose for each agent role."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.accounts.application.user_settings_service import (
    SettingField,
    SettingsChanges,
)
from khoailanggraph.modules.accounts.domain import user_settings
from khoailanggraph.modules.accounts.domain.user_settings import Theme, View
from khoailanggraph.platform.http.run_defaults import RunDefaultsSchema
from khoailanggraph.platform.serialization import IsoDatetime
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.language import Language
from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from collections.abc import Sequence

# The settings that the API names otherwise than `UserSettings` does, by their name there.
SETTING_API_NAMES: dict[str, str] = {SettingField.RUN_DEFAULTS: "default_run_config"}
# Every setting, by its name in the API.
_SETTING_OF_API_NAME = {
    SETTING_API_NAMES.get(setting, setting): setting for setting in SettingField
}


class UserSettingsResponse(BaseModel):
    """The settings of the user."""

    model_config = ConfigDict(extra="forbid")

    user_id: str
    theme: Theme
    ui_language: Language
    preferred_view: View | None
    default_output_language: Language
    default_run_config: RunDefaultsSchema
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
    default_run_config: RunDefaultsSchema | None = None
    notify_on_interrupt: bool | None = None
    notify_on_run_finished: bool | None = None


class ModelSettingSchema(BaseModel):
    """The model chosen for one agent role, in a request and in a response."""

    model_config = ConfigDict(extra="forbid")

    agent_role: AgentRole
    model_id: str
    temperature: float | None = None


class ModelSettingsBody(BaseModel):
    """Every model setting of the user, which replaces the ones they had."""

    model_config = ConfigDict(extra="forbid")

    items: list[ModelSettingSchema]


def settings_response(settings: user_settings.UserSettings) -> UserSettingsResponse:
    """The settings of a user."""
    fields = asdict(settings)
    for setting, api_name in SETTING_API_NAMES.items():
        fields[api_name] = fields.pop(setting)
    return UserSettingsResponse.model_validate({**fields, "user_id": str(settings.user_id)})


def settings_changes(patch: UserSettingsPatch) -> SettingsChanges:
    """The settings that a patch names, each with its new value."""
    run_defaults = patch.default_run_config
    return SettingsChanges(
        given=frozenset(_SETTING_OF_API_NAME[name] for name in patch.model_fields_set),
        theme=patch.theme,
        ui_language=patch.ui_language,
        preferred_view=patch.preferred_view,
        default_output_language=patch.default_output_language,
        run_defaults=None if run_defaults is None else RunDefaults(**run_defaults.model_dump()),
        notify_on_interrupt=patch.notify_on_interrupt,
        notify_on_run_finished=patch.notify_on_run_finished,
    )


def model_setting_schemas(chosen: Sequence[user_settings.ModelSetting]) -> list[ModelSettingSchema]:
    """The model settings of a user."""
    return [
        ModelSettingSchema(
            agent_role=setting.agent_role,
            model_id=setting.model_id,
            temperature=setting.temperature,
        )
        for setting in chosen
    ]


def chosen_model_settings(body: ModelSettingsBody) -> list[user_settings.ModelSetting]:
    """The model settings that a body chooses."""
    return [
        user_settings.ModelSetting(
            agent_role=item.agent_role,
            model_id=item.model_id,
            temperature=item.temperature,
        )
        for item in body.items
    ]
