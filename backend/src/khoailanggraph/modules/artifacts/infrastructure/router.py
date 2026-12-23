"""The routes of the artifacts feature, under one tag: those that read the items and the artifacts,
those that change them, and the trace links."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.modules.artifacts.infrastructure import (
    editing_router,
    reading_router,
    trace_link_router,
)

router = APIRouter(tags=["artifacts"])
router.include_router(reading_router.router)
router.include_router(editing_router.router)
router.include_router(trace_link_router.router)
