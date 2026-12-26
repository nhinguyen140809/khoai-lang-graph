"""Where the data of the application is stored."""

from __future__ import annotations

from khoailanggraph.shared.settings.env import BACKEND_DIR, EnvSettings


class DatabaseSettings(EnvSettings):
    """The database of the application."""

    # Development uses a SQLite file under backend/data (no setup); a deployment points
    # DATABASE_URL at Postgres. Both go through SQLAlchemy async engines.
    database_url: str = (
        f"sqlite+aiosqlite:///{(BACKEND_DIR / 'data' / 'khoailanggraph.db').as_posix()}"
    )
