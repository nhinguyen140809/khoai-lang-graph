"""The types of the database sessions and engines, for the code that takes one and hands it on
without a query of its own."""

from __future__ import annotations

from sqlalchemy import Engine
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

__all__ = ["AsyncSession", "Engine", "Session"]
