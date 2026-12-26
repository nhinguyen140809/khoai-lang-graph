"""The routes of the artifacts, under one tag: those that read the items and the artifacts, and
those of their versions."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.modules.artifacts.infrastructure.api import reading_router, version_router

router = APIRouter(tags=["artifacts"])
router.include_router(reading_router.router)
router.include_router(version_router.router)
