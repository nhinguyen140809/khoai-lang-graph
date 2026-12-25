"""The rework of the elicitation: the directive that sends the open issues of the analysis back to
the interviews."""

from typing import Any

from khoailanggraph.modules.artifacts.domain.content.issues import IssueStatus
from khoailanggraph.modules.workflow.application.ports import (
    DirectiveItem,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.domain.directive_item_role import DirectiveItemRole
from khoailanggraph.modules.workflow.domain.directive_kind import DirectiveKind
from khoailanggraph.modules.workflow.domain.directive_source import DirectiveSource
from khoailanggraph.modules.workflow.requirements_engineering import (
    kinds,
    node_ids,
)
from khoailanggraph.modules.workflow.requirements_engineering.live_items import (
    live_items,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.model_calls import (
    directive_sink,
)
from khoailanggraph.modules.workflow.requirements_engineering.state import (
    REState,
)
from khoailanggraph.modules.workflow.requirements_engineering.step import (
    ReadingStep,
    safe_reading_node,
)


def _rework_items(step: ReadingStep, open_issues: list[dict[str, Any]]) -> list[DirectiveItem]:
    """The items a rework directive refers to: the open issues that caused it, and the personas that
    those issues involve, to interview again."""
    items: list[DirectiveItem] = [
        {"item_id": str(issue["item_id"]), "role": DirectiveItemRole.ABOUT} for issue in open_issues
    ]
    catalog = step.entries.read_artifact(step.project_id, kinds.PERSONA_CATALOG)
    if catalog is None:
        return items
    personas = {entry["key"]: str(entry["item_id"]) for entry in live_items(step.entries, catalog)}
    involved = dict.fromkeys(
        key
        for issue in open_issues
        for link in issue["links"]
        if link["link_type"] == kinds.INVOLVES
        for key in link["targets"]
    )
    items += [
        {"item_id": personas[key], "role": DirectiveItemRole.ADDRESSED_TO}
        for key in involved
        if key in personas
    ]
    return items


@safe_reading_node(node_ids.REWORK_ELICITATION)
def rework_elicitation_node(
    state: REState,
    context: RunContext,
    step: ReadingStep,
) -> dict[str, Any]:
    """The control node behind `analyst --not OK-->` (mapping §2.1).

    Gathers the open issues of the requirements analysis and records a rework
    directive for the interviewer; every later round of the interview appends
    to the same artifacts (the state gains the directive id only).
    """
    entries = step.entries
    analysis = entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    open_issues: list[dict[str, Any]] = []
    if analysis is not None:
        open_issues = [
            dict(entry)
            for entry in live_items(entries, analysis)
            if entry["content"].get("status") == IssueStatus.OPEN
        ]

    if open_issues:
        listing = "; ".join(
            f"{entry['key']} ({entry['content'].get('description', '')})" for entry in open_issues
        )
        instruction = f"Interview the stakeholders again to settle the open issues: {listing}."
    else:
        instruction = "Interview the stakeholders again to gather more evidence."
    directive_id = directive_sink(context).create_directive(
        context.run_id,
        DirectiveKind.REWORK,
        target_node=node_ids.INTERVIEWER,
        source=DirectiveSource.REWORK,
        iteration=int(state["iteration_count"]),
        instruction=instruction,
        items=_rework_items(step, open_issues),
    )
    return {"rework_directives": [directive_id], "current_stage": "rework_planning"}
