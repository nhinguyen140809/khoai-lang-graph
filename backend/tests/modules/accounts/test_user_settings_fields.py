"""The settings that a change may name, under their names in the domain and in the API."""

from __future__ import annotations

from dataclasses import fields

from khoailanggraph.modules.accounts.application.profile.user_settings_service import SettingField
from khoailanggraph.modules.accounts.domain.user_settings import UserSettings
from khoailanggraph.modules.accounts.infrastructure.user_settings.schemas import (
    SETTING_API_NAMES,
    UserSettingsPatch,
)


def test_every_setting_that_a_change_names_is_a_field_of_the_settings() -> None:
    assert {str(setting) for setting in SettingField} <= {
        field.name for field in fields(UserSettings)
    }


def test_every_field_of_a_patch_is_a_setting_under_its_name_in_the_api() -> None:
    api_names = {SETTING_API_NAMES.get(setting, setting) for setting in SettingField}
    assert set(UserSettingsPatch.model_fields) == api_names
