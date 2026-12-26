"""The output of the intent router: the step that acts on the messages of the user, what it should
do, and the questions to ask when the messages are too unclear to tell."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from pydantic import AfterValidator, Field, JsonValue, create_model

from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    NarratedOutput,
    Report,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
    ReviewQuestionOutput,  # noqa: TC001 - pydantic resolves the annotations of a model at run time
)

if TYPE_CHECKING:
    from collections.abc import Sequence


class IntentDirectiveOutput(NarratedOutput):  # noqa: D101 - older than the rule
    report: Report
    target_node: str
    instruction: str
    about: list[str]
    questions: list[ReviewQuestionOutput] = Field(
        default_factory=list,
        description=(
            "Only when the message is too unclear for you to tell which step should act or what "
            "it should change: at most three questions that settle it, and then the target and "
            "the instruction are only your best guess. Leave the list empty when the message is "
            "clear enough, which is the usual case. Prefer `single_select` or `multi_select` "
            "with two to four choices that you propose and your own assumption in "
            "`default_choice_keys`, so that the user only has to pick. Use `free_text` only "
            "when no set of choices could fit. The user can always answer something else, so "
            "do not add a choice for it."
        ),
    )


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
