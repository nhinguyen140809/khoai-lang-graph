"""The output of the intent router: the step that acts on the messages of the user, and what it
should do."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import AfterValidator, Field, JsonValue, create_model

from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    NarratedOutput,
    Report,
)

if TYPE_CHECKING:
    from collections.abc import Sequence


class IntentDirectiveOutput(NarratedOutput):  # noqa: D101 - older than the rule
    report: Report
    target_node: str
    instruction: str
    about: list[str]


def intent_directive_output_for(targets: Sequence[str]) -> type[IntentDirectiveOutput]:
    """`IntentDirectiveOutput` whose target can only be one of the steps given, so that the router
    always names a step that the graph leads to."""
    allowed = list(targets)
    listed: list[JsonValue] = [*allowed]

    def one_of_the_targets(target: str) -> str:
        if target not in allowed:
            msg = f"name one of these steps: {', '.join(allowed)}"
            raise ValueError(msg)
        return target

    return create_model(
        "IntentDirectiveOutput",
        __base__=IntentDirectiveOutput,
        target_node=(
            Annotated[str, AfterValidator(one_of_the_targets)],
            Field(json_schema_extra={"enum": listed}),
        ),
    )
