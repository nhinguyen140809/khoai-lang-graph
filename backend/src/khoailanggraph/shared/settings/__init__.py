"""The settings of the platform, one class per concern, and what every class of settings shares:
the environment, the config file and durations. Each module keeps the class of its own settings,
and the composition root puts them together with these."""

from khoailanggraph.shared.observability.logging import LogFormat, LogLevel
from khoailanggraph.shared.quantities.duration import Duration
from khoailanggraph.shared.settings.app import SCHEMA_ON_START, AppEnv, AppSettings
from khoailanggraph.shared.settings.config_file import InFile
from khoailanggraph.shared.settings.database import DatabaseSettings
from khoailanggraph.shared.settings.env import BACKEND_DIR, EnvSettings, env_value
from khoailanggraph.shared.settings.http import HttpSettings
from khoailanggraph.shared.settings.logging import LoggingSettings
from khoailanggraph.shared.settings.platform import PlatformSettings
from khoailanggraph.shared.settings.rate_limits import RateLimitSettings, RateLimitStoreKind
from khoailanggraph.shared.settings.research import ResearchSettings
from khoailanggraph.shared.settings.storage import StorageSettings

__all__ = [
    "BACKEND_DIR",
    "SCHEMA_ON_START",
    "AppEnv",
    "AppSettings",
    "DatabaseSettings",
    "Duration",
    "EnvSettings",
    "HttpSettings",
    "InFile",
    "LogFormat",
    "LogLevel",
    "LoggingSettings",
    "PlatformSettings",
    "RateLimitSettings",
    "RateLimitStoreKind",
    "ResearchSettings",
    "StorageSettings",
    "env_value",
]
