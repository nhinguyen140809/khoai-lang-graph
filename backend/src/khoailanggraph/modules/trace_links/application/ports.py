"""What the trace links need from outside the module."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.artifacts.domain.kinds.links import LinkTypeRules
    from khoailanggraph.modules.trace_links.domain.trace_link import LinkFilter, TraceLink
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import LinkType


class TraceLinkReadRepository(Protocol):
    """The current trace links of the projects."""

    async def current_links(self, project_id: ProjectId, chosen: LinkFilter) -> list[TraceLink]:
        """The current links of a project that the filter keeps, whatever their ends."""
        ...


# The link types of the workflow definition in use.
type WorkflowLinkTypes = Callable[[], Mapping[LinkType, LinkTypeRules]]
