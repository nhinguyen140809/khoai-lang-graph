"""The routes of the artifacts, under one tag: those that read the items and the artifacts, and
those that change them."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.modules.artifacts.infrastructure import editing_router, reading_router

router = APIRouter(tags=["artifacts"])
router.include_router(reading_router.router)
router.include_router(editing_router.router)
