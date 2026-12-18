"""An app for a test, opened with the same resources as the app that serves."""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from khoailanggraph.main import app_resources, create_app

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

    from khoailanggraph.settings import Settings


@asynccontextmanager
async def open_app(settings: Settings) -> AsyncIterator[FastAPI]:
    """The app of these settings with its engines, session factory and run executor open."""
    application = create_app(settings)
    async with app_resources(application):
        yield application
