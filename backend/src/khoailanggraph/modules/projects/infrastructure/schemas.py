"""The request and response shapes of the project routes, and how a project reads in them."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING, Literal, cast

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.modules.projects.application.projects import ProjectChanges, ProjectField
from khoailanggraph.modules.projects.domain.project import ProjectStatus
from khoailanggraph.platform.http.run_defaults import RunDefaultsSchema
from khoailanggraph.platform.serialization import IsoDatetime
from khoailanggraph.shared.types import run_defaults
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.language import Language

if TYPE_CHECKING:
    from khoailanggraph.modules.projects.application.project_summaries import ProjectSummary

# The fields of a project that the API names otherwise than `Project` does, by their name there.
PROJECT_API_NAMES: dict[str, str] = {ProjectField.RUN_DEFAULTS: "run_config"}
# Every field that a change may name, by its name in the API.
_FIELD_OF_API_NAME = {PROJECT_API_NAMES.get(field, field): field for field in ProjectField}

RunStatus = Literal["queued", "running", "interrupted", "succeeded", "failed", "cancelled"]


class UnfinishedRunCountsSchema(BaseModel):
    """How many runs of a project wait, run, or wait for the user."""

    model_config = ConfigDict(extra="forbid")

    queued: int
    running: int
    interrupted: int


class ProjectSummaryResponse(BaseModel):
    """A project with the counts of its items and runs and the status its runs roll up to."""

    model_config = ConfigDict(extra="forbid")

    id: str
    owner_id: str
    name: str | None
    description: str | None
    status: ProjectStatus
    output_language: Language
    run_config: RunDefaultsSchema
    initial_message_id: str | None
    model_overrides: dict[AgentRole, str]
    item_counts: dict[str, int]
    unfinished_run_counts: UnfinishedRunCountsSchema
    rollup_run_status: RunStatus | None
    last_activity_at: IsoDatetime
    created_at: IsoDatetime
    updated_at: IsoDatetime


class CreateProjectBody(BaseModel):
    """A new project; every field may be left out."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None)
    description: str | None = None
    output_language: Language | None = None


class ProjectPatch(BaseModel):
    """PATCH /projects/{id}: the fields to change; a field left out keeps its value."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    description: str | None = None
    status: ProjectStatus | None = None
    run_config: RunDefaultsSchema | None = None
    model_overrides: dict[AgentRole, str] | None = None


def summary_response(summary: ProjectSummary) -> ProjectSummaryResponse:
    """A project with what its items and runs show."""
    project = summary.project
    counts = summary.unfinished_run_counts
    return ProjectSummaryResponse(
        id=str(project.id),
        owner_id=str(project.owner_id),
        name=project.name,
        description=project.description,
        status=project.status,
        output_language=project.output_language,
        run_config=RunDefaultsSchema.model_validate(asdict(project.run_defaults)),
        initial_message_id=(
            None if project.initial_message_id is None else str(project.initial_message_id)
        ),
        model_overrides=project.model_overrides,
        item_counts=dict(summary.item_counts),
        unfinished_run_counts=UnfinishedRunCountsSchema(
            queued=counts.queued, running=counts.running, interrupted=counts.interrupted
        ),
        rollup_run_status=cast("RunStatus | None", summary.rollup_run_status),
        last_activity_at=project.last_activity_at,
        created_at=project.created_at,
        updated_at=project.updated_at,
    )


def project_changes(patch: ProjectPatch) -> ProjectChanges:
    """The changes that a PATCH body names."""
    return ProjectChanges(
        given=frozenset(_FIELD_OF_API_NAME[name] for name in patch.model_fields_set),
        name=patch.name,
        description=patch.description,
        status=patch.status,
        run_defaults=(
            None
            if patch.run_config is None
            else run_defaults.RunDefaults(**patch.run_config.model_dump())
        ),
        model_overrides=patch.model_overrides,
    )
