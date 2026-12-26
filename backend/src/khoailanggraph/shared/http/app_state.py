"""What an application keeps for as long as it runs, read by a key that names the type of the value.

The composition root provides each value under its key once, when it builds the application; every
other module reads a value by its key and gets it with the type the key names, so a value read
under the wrong type fails the type check, not a request.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from weakref import WeakKeyDictionary

from fastapi import Request  # noqa: TC002 - FastAPI reads the annotation at run time

if TYPE_CHECKING:
    from collections.abc import Callable

    from fastapi import FastAPI
    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.shared.settings import PlatformSettings


class AppState:
    """The typed state of one application. Each key keeps the provider of its value for each
    application that provides it, so a value comes back with the type of its key."""


@dataclass(eq=False)
class AppKey[T]:
    """The key of one value of the state of an application; `T` is the type of the value."""

    name: str
    _providers: WeakKeyDictionary[AppState, Callable[[], T]] = field(
        default_factory=WeakKeyDictionary, repr=False
    )

    def provide(self, state: AppState, provider: Callable[[], T]) -> None:
        """Give the value of this key in an application by what builds it."""
        self._providers[state] = provider

    def of(self, state: AppState) -> T:
        """The value of this key in an application; one never provided is a fault of the root."""
        provider = self._providers.get(state)
        if provider is None:
            msg = f"the application provides no value under the key {self.name}"
            raise LookupError(msg)
        return provider()


PLATFORM_SETTINGS: AppKey[PlatformSettings] = AppKey("platform_settings")
SESSION_FACTORY: AppKey[async_sessionmaker[AsyncSession]] = AppKey("session_factory")
SYNC_ENGINE: AppKey[Engine] = AppKey("sync_engine")


def keep_state(app: FastAPI, state: AppState) -> None:
    """Keep the typed state of the application for as long as it runs."""
    app.state.typed = state


def state_of[T](app: FastAPI, key: AppKey[T]) -> T:
    """The value of the state of the application under this key."""
    state: AppState = app.state.typed
    return key.of(state)


def platform_settings_of(app: FastAPI) -> PlatformSettings:
    """The settings of the platform that the application was created with."""
    return state_of(app, PLATFORM_SETTINGS)


def state_dependency[T](key: AppKey[T]) -> Callable[[Request], T]:
    """A dependency of a route that gives the value of the state of the application under `key`."""

    def value_of_key(request: Request) -> T:
        return state_of(request.app, key)

    return value_of_key


def mark_started(app: FastAPI) -> None:
    """Record that the application has opened its database."""
    app.state.started = True


def has_started(app: FastAPI) -> bool:
    """Whether the application has opened its database."""
    return getattr(app.state, "started", False) is True


def session_factory_of(app: FastAPI) -> async_sessionmaker[AsyncSession]:
    """What opens the database sessions of an application that has started."""
    return state_of(app, SESSION_FACTORY)


def sync_engine_of(app: FastAPI) -> Engine:
    """The engine that the jobs outside a request write with."""
    return state_of(app, SYNC_ENGINE)
