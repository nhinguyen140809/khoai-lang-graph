"""Which deployment the process runs in."""

from __future__ import annotations

from enum import StrEnum

from khoailanggraph.shared.settings.env import EnvSettings


class AppEnv(StrEnum):
    """The deployment of the process."""

    LOCAL = "local"
    DEV = "dev"
    TEST = "test"
    PRODUCTION = "production"


# The deployments that create the database schema at start instead of running migrations.
SCHEMA_ON_START = frozenset({AppEnv.LOCAL, AppEnv.DEV, AppEnv.TEST})


class AppSettings(EnvSettings):
    """The deployment the process runs in."""

    app_env: AppEnv = AppEnv.LOCAL
