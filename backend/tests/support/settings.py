"""Settings for tests, written with the flat names of the environment variables."""

from __future__ import annotations

from typing import Any

from pydantic_settings import BaseSettings

from khoailanggraph.composition.settings import Settings
from khoailanggraph.shared.settings import AppEnv, LogFormat, LogLevel
from support.postgres import database_for_test

# What every test app runs with unless the test says otherwise.
TEST_DEFAULTS: dict[str, Any] = {
    "app_env": AppEnv.TEST,
    "log_level": LogLevel.WARNING,
    "log_format": LogFormat.JSON,
}


def _concerns() -> dict[str, type[BaseSettings]]:
    concerns = {}
    for name, field in Settings.model_fields.items():
        assert isinstance(field.annotation, type)
        assert issubclass(field.annotation, BaseSettings)
        concerns[name] = field.annotation
    return concerns


def make_settings(**values: Any) -> Settings:
    """Settings whose fields are given by their flat names; each value goes to its concern."""
    values = {**TEST_DEFAULTS, **values}
    if "database_url" in values:
        values["database_url"] = database_for_test(values["database_url"])
    concerns = _concerns()
    known = {key for concern in concerns.values() for key in concern.model_fields}
    unknown = sorted(set(values) - known)
    assert not unknown, f"no setting is named {unknown}"
    return Settings.model_validate(
        {
            name: concern(**{k: v for k, v in values.items() if k in concern.model_fields})
            for name, concern in concerns.items()
        }
    )
