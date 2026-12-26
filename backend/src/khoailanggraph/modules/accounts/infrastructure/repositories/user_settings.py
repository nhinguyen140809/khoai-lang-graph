"""The repositories of the settings and the chosen models of a user over their tables, in the
transaction of the caller."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from pydantic import TypeAdapter
from sqlalchemy import delete, select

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
from khoailanggraph.modules.accounts.infrastructure.tables import (
    ModelSettingsRow,
    UserSettingsRow,
)
from khoailanggraph.shared.database.json_bytes import json_bytes, read_object
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.run_defaults import RunDefaults
from khoailanggraph.shared.texts.language import Language
from khoailanggraph.shared.time.utc import assume_utc
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.user_id import UserId


# Reads the run defaults kept as JSON, checking each field.
_RUN_DEFAULTS = TypeAdapter(RunDefaults)


def _settings_of(row: UserSettingsRow) -> UserSettings:
    return UserSettings(
        user_id=row.user_id,
        theme=Theme(row.theme),
        ui_language=Language(row.ui_language),
        preferred_view=None if row.preferred_view is None else View(row.preferred_view),
        default_output_language=Language(row.default_output_language),
        run_defaults=_RUN_DEFAULTS.validate_python(read_object(row.default_run_config_json)),
        notify_on_interrupt=row.notify_on_interrupt,
        notify_on_run_finished=row.notify_on_run_finished,
        created_at=assume_utc(row.created_at),
        updated_at=assume_utc(row.updated_at),
    )


def _write_settings(row: UserSettingsRow, settings: UserSettings) -> None:
    row.theme = settings.theme
    row.ui_language = settings.ui_language
    row.preferred_view = settings.preferred_view
    row.default_output_language = settings.default_output_language
    row.default_run_config_json = json_bytes(asdict(settings.run_defaults))
    row.notify_on_interrupt = settings.notify_on_interrupt
    row.notify_on_run_finished = settings.notify_on_run_finished
    row.created_at = settings.created_at
    row.updated_at = settings.updated_at


class SqlUserSettingsRepository(UserSettingsRepository):
    """The settings, in the table of user settings."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def of_user(self, user_id: UserId) -> UserSettings | None:
        """The settings of a user; None for a user who has none yet."""
        row = await self._db.get(UserSettingsRow, user_id)
        return None if row is None else _settings_of(row)

    async def add(self, settings: UserSettings) -> None:
        """Keep the first settings of a user."""
        row = UserSettingsRow(user_id=settings.user_id)
        _write_settings(row, settings)
        self._db.add(row)
        await self._db.flush()

    async def save(self, settings: UserSettings) -> None:
        """Write the settings of a user."""
        row = await self._db.get_one(UserSettingsRow, settings.user_id)
        _write_settings(row, settings)
        await self._db.flush()


class SqlModelSettingRepository(ModelSettingRepository):
    """The model settings, in the table of user model settings."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def of_user(self, user_id: UserId) -> Sequence[ModelSetting]:
        """The model settings of a user, by agent role."""
        rows = await self._db.scalars(
            select(ModelSettingsRow)
            .where(ModelSettingsRow.user_id == user_id)
            .order_by(ModelSettingsRow.agent_role)
        )
        return [
            ModelSetting(
                agent_role=AgentRole(row.agent_role),
                model_id=ModelId(row.model_id),
                temperature=row.temperature,
            )
            for row in rows
        ]

    async def replace(self, user_id: UserId, model_settings: Sequence[ModelSetting]) -> None:
        """Replace every model setting of a user with these."""
        await self._db.execute(delete(ModelSettingsRow).where(ModelSettingsRow.user_id == user_id))
        self._db.add_all(
            ModelSettingsRow(
                user_id=user_id,
                agent_role=setting.agent_role,
                model_id=setting.model_id,
                temperature=setting.temperature,
            )
            for setting in model_settings
        )
        await self._db.flush()
