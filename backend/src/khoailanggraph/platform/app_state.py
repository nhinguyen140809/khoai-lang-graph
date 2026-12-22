"""What an application keeps for as long as it runs, read with its type.

The application keeps one container of its parts. Every other module asks for a part here, by the
name of its provider in the container, and gets it checked to be of its kind.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Engine
from sqlalchemy.ext.asyncio import async_sessionmaker

from khoailanggraph.settings import Settings

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession


def state_of[T](app: FastAPI, name: str, kind: type[T]) -> T:
    """The part that the container of the application provides under this name."""
    part: object = getattr(app.state.container, name)()
    if not isinstance(part, kind):
        msg = f"the container gives {name} that is not a {kind.__name__}"
        raise TypeError(msg)
    return part


def settings_of(app: FastAPI) -> Settings:
    """The settings the application was created with."""
    return state_of(app, "settings", Settings)


def mark_started(app: FastAPI) -> None:
    """Record that the application has opened its database."""
    app.state.started = True


def has_started(app: FastAPI) -> bool:
    """Whether the application has opened its database."""
    return getattr(app.state, "started", False) is True


def session_factory_of(app: FastAPI) -> async_sessionmaker[AsyncSession]:
    """What opens the database sessions of an application that has started."""
    factory: async_sessionmaker[AsyncSession] = state_of(app, "session_factory", async_sessionmaker)
    return factory


def sync_engine_of(app: FastAPI) -> Engine:
    """The engine that the jobs outside a request write with."""
    return state_of(app, "sync_engine", Engine)
