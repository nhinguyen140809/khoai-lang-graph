"""The routes of the settings of the signed-in user and of the model they chose for each agent
role."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.modules.accounts.infrastructure.dependencies import (
    SettingsService,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.accounts.infrastructure.user_settings.schemas import (
    SETTING_API_NAMES,
    ModelSettingsBody,
    ModelSettingSchema,
    UserSettingsPatch,
    UserSettingsResponse,
    chosen_model_settings,
    model_setting_schemas,
    settings_changes,
    settings_response,
)
from khoailanggraph.shared.http.responses.field_names import (
    api_field_names,
    nested_under,
    renamed_first_part,
)
from khoailanggraph.shared.http.responses.pages import Page
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time

router = APIRouter(tags=["account"])

# The settings and the model settings under the names of the fields of their requests.
_SETTING_FIELDS = renamed_first_part(SETTING_API_NAMES)
_MODEL_SETTING_FIELDS = nested_under("items")


@router.get("/me/settings")
async def get_settings(
    user: CurrentUser, settings_service: SettingsService
) -> UserSettingsResponse:
    """The settings; the theme follows the user across devices."""
    return settings_response(await settings_service.settings(user.id))


@router.patch("/me/settings")
async def patch_settings(
    body: UserSettingsPatch, user: CurrentUser, settings_service: SettingsService
) -> UserSettingsResponse:
    """Change the settings that the body names; the others keep their values."""
    with api_field_names(_SETTING_FIELDS):
        changed = await settings_service.update_settings(user.id, settings_changes(body))
    return settings_response(changed)


@router.get("/me/model-settings")
async def get_model_settings(
    user: CurrentUser, settings_service: SettingsService
) -> Page[ModelSettingSchema]:
    """The model the user chose for each agent role."""
    chosen = await settings_service.model_settings(user.id)
    return Page(items=model_setting_schemas(chosen), next_cursor=None)


@router.put("/me/model-settings")
async def put_model_settings(
    body: ModelSettingsBody, user: CurrentUser, settings_service: SettingsService
) -> Page[ModelSettingSchema]:
    """Replace the model settings of the user."""
    with api_field_names(_MODEL_SETTING_FIELDS):
        replaced = await settings_service.replace_model_settings(
            user.id, chosen_model_settings(body)
        )
    return Page(items=model_setting_schemas(replaced), next_cursor=None)
