"""What an application keeps for as long as it runs, read with its type.

The state of an application is untyped, so every other module asks for a part of it here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import FastAPI
    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.settings import Settings


def settings_of(app: FastAPI) -> Settings:
    """The settings the application was created with."""
    settings: Settings = app.state.settings
    return settings


def has_started(app: FastAPI) -> bool:
    """Whether the application has opened its database."""
    return hasattr(app.state, "session_factory")


def session_factory_of(app: FastAPI) -> async_sessionmaker[AsyncSession]:
    """What opens the database sessions of an application that has started."""
    factory: async_sessionmaker[AsyncSession] = app.state.session_factory
    return factory


def sync_engine_of(app: FastAPI) -> Engine:
    """The engine that the jobs outside a request write with."""
    engine: Engine = app.state.sync_engine
    return engine


def part_of[T](app: FastAPI, name: str, kind: type[T]) -> T:
    """A part that a module above this one keeps in the application, checked to be of its kind."""
    part: object = getattr(app.state, name)
    if not isinstance(part, kind):
        msg = f"app.state.{name} is not a {kind.__name__}"
        raise TypeError(msg)
    return part
