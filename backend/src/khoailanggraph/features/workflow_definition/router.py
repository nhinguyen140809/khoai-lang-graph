"""The routes of the workflow definition: the definition itself and the catalog of the acts that
it names."""

from __future__ import annotations

import json as jsonlib
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from khoailanggraph.agents import requirements_engineering as workflow
from khoailanggraph.agents import shared, workflows
from khoailanggraph.features import me  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.workflow_definition import messages
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import not_found

router = APIRouter()


@router.get("/workflow/definition")
async def get_workflow_definition(
    user: me.CurrentUser,  # noqa: ARG001 - older than the rule
    cache: deps.PublishedFileCache,
    version: Annotated[int | None, Query()] = None,
    name: Annotated[str | None, Query()] = None,
) -> JSONResponse:
    """The definition JSON of a workflow (the requirements workflow without `?name=`); a
    client may keep the one that ?version= pins (§5).

    API.md: a past run is shown with the definition it ran with — the
    pinned version serves that definition's own file, 404 when the workflow or the version
    was never published.
    """
    chosen = workflows.workflow_named(name or workflow.WORKFLOW_NAME)
    if chosen is None:
        raise not_found(messages.WORKFLOW_NOT_FOUND)
    raw = chosen.definition_bytes_for(version)
    if raw is None:
        raise not_found(messages.WORKFLOW_VERSION_NOT_FOUND)
    headers = {"Cache-Control": cache} if version is not None else {}
    return JSONResponse(content=jsonlib.loads(raw.decode("utf-8")), headers=headers)


@router.get("/workflow/acts")
async def get_act_catalog(user: me.CurrentUser) -> dict[str, object]:  # noqa: ARG001 - older than the rule
    """The acts a client may show around the face of an agent while it works.

    A stage and a tool name acts by key in their `acts`, so the catalog belongs to the same
    contract as the definition and is served with it, instead of shipping a copy that drifts.
    """
    catalog = shared.act_catalog()
    return {
        "acts": list(catalog.values()),
        "keys_by_stage": {
            str(stage["key"]): list(stage.get("acts", []))
            for stage in workflow.DEFINITION["stages"]
            if stage.get("acts")
        },
        "keys_by_tool": {
            str(tool["key"]): list(tool.get("acts", []))
            for tool in workflow.DEFINITION.get("tools", [])
        },
    }
