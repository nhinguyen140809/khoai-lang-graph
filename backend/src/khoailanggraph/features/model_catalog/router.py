"""The route of the catalog of models."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from khoailanggraph.features import me  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.model_catalog.catalog import catalog_entries
from khoailanggraph.features.model_catalog.dependencies import ServedModels  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.model_catalog.schemas import ModelCatalogEntry  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.pages import MAX_LIMIT, Cursor, Page
from khoailanggraph.platform.paging import page_of

router = APIRouter()


@router.get("/models")
async def list_models(
    user: me.CurrentUser,  # noqa: ARG001 - the catalog is for signed-in users only
    registry: ServedModels,
    cursor: Cursor = 0,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
) -> Page[ModelCatalogEntry]:
    """The models a user may pick, ordered by `model_id`."""
    window, next_cursor = page_of(catalog_entries(registry), cursor=cursor, limit=limit)
    return Page(items=window, next_cursor=next_cursor)
