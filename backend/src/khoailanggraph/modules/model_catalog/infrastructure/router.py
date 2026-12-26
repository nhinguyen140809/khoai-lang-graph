"""The route of the catalog of models."""

from __future__ import annotations

from fastapi import APIRouter

from khoailanggraph.modules.model_catalog.infrastructure.dependencies import Catalog  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.modules.model_catalog.infrastructure.schemas import (
    ModelCatalogEntry,
    catalog_entry_response,
)
from khoailanggraph.shared.database.paging import page_of
from khoailanggraph.shared.http.responses.pages import DEFAULT_LIMIT, Cursor, Page, PageLimit

router = APIRouter(tags=["models"])


@router.get("/models")
async def list_models(
    catalog: Catalog,
    cursor: Cursor = 0,
    limit: PageLimit = DEFAULT_LIMIT,
) -> Page[ModelCatalogEntry]:
    """The models a user may pick, ordered by `model_id`."""
    entries = [catalog_entry_response(entry) for entry in catalog.entries()]
    window, next_cursor = page_of(entries, cursor=cursor, limit=limit)
    return Page.by_position(items=window, next_position=next_cursor)
