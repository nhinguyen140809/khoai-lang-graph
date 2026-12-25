"""What the trace links need from outside the module."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.trace_links.domain.traceability import LinkTypeEntries

if TYPE_CHECKING:
    from khoailanggraph.modules.trace_links.domain.trace_link import LinkFilter, TraceLink
    from khoailanggraph.shared.types.aggregate_ids import ProjectId


class TraceLinkReadRepository(Protocol):
    """The current trace links of the projects."""

    async def current_links(self, project_id: ProjectId, chosen: LinkFilter) -> list[TraceLink]:
        """The current links of a project that the filter keeps, whatever their ends."""
        ...


# The link types of the workflow definition in use.
type WorkflowLinkTypes = Callable[[], LinkTypeEntries]
