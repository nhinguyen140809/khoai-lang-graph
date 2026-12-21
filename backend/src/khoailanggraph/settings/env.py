"""What every class of settings shares: where the backend lives and how the environment is read."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import dotenv_values
from pydantic_settings import BaseSettings, SettingsConfigDict

# src/khoailanggraph/settings/env.py -> parents[3] is the backend/ directory.
BACKEND_DIR = Path(__file__).resolve().parents[3]


def env_value(name: str) -> str | None:
    """The value of a variable that a file names (for example the `api_key_env` of a model).

    The process environment wins, then `backend/.env`; a variable that is not set, or is empty,
    gives None. Such a variable has no field in the settings, so it is read by name.
    """
    value = os.environ.get(name) or dotenv_values(BACKEND_DIR / ".env").get(name)
    return value or None


class EnvSettings(BaseSettings):
    """The base of each class of settings: one concern, read from the environment.

    Values come from environment variables or a `.env` file next to the backend (never
    committed). The name of a variable is the name of its field, so splitting the settings by
    concern changes no variable. Every field pins a development default that needs no setup.
    """

    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )
