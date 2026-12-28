"""What the interviewer and the persona agent write at each turn of an interview."""

from __future__ import annotations

from types import GenericAlias
from typing import TYPE_CHECKING, Literal

from pydantic import Field, create_model, model_validator

from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import OutputModel

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.types.open_types import ModelFields, RuntimeType


class InterviewerTurnOutput(OutputModel):  # noqa: D101 - older than the rule
    question: str
    stop: bool = False
    summary: str | None = Field(
        default=None,
        description=(
            "When you stop: one sentence, at most 160 characters, about what the interviewee said "
            "(who they are, then what they care about), using only what they said. Null when you "
            "ask a question."
        ),
    )

    report: str | None = Field(
        default=None,
        description=(
            "When you stop: one to three sentences to the user, in the output language, about "
            "what this interview showed: who the person is and what matters most to them. The "
            "summary is for the document; this is for the user, so say it in your own words and "
            "do not copy the summary. Name things by what they say, never by their key. You may "
            "use Markdown for **bold**, *italic* and a short list; never headings, tables, "
            "links or code. When you name three or more things side by side, put them in a "
            "list with one `- ` bullet per thing. Null when you ask a question."
        ),
    )

    covered_by_last_answer: list[str] = Field(
        default_factory=list,
        description=(
            "The data of the plan that the last answer of the person gave, each copied exactly as "
            "the plan lists it. Judge by what the person actually said, not by what they might "
            "know. Empty on the first turn and when the answer gave none."
        ),
    )
    topic: str | None = Field(
        default=None,
        description="The topic of the plan that your question is about, copied as written.",
    )
    question_kind: Literal["opening", "follow_up", "new_topic"] | None = Field(
        default=None,
        description=(
            "`opening` for the question that starts the interview, `follow_up` when it digs into "
            "what the person just said, `new_topic` when it moves on. Null when you stop."
        ),
    )
    follows_up_on: str | None = Field(
        default=None,
        description=(
            "For a follow-up, the key of the message that it digs into, as it is listed in the "
            "transcript. Null otherwise."
        ),
    )
    top_findings: list[str] = Field(
        default_factory=list,
        description=(
            "When you stop: the three or four problems or wishes that this interview raised, one "
            "plain sentence each, in the output language, using only what the person said."
        ),
    )
    follow_ups: list[str] = Field(
        default_factory=list,
        description=(
            "When you stop: questions that the interview left open for a later round, in the "
            "output language. Empty when nothing is left open."
        ),
    )

    @model_validator(mode="after")
    def _a_question_has_its_kind(self) -> InterviewerTurnOutput:
        if not self.stop and self.question_kind is None:
            msg = "say what kind of question you ask"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _a_stop_comes_with_a_summary_and_a_report(self) -> InterviewerTurnOutput:
        if self.stop and not (self.summary and self.summary.strip()):
            msg = "write the summary of the interview when you stop"
            raise ValueError(msg)
        if self.stop and not (self.report and self.report.strip()):
            msg = "write the report of the interview when you stop"
            raise ValueError(msg)
        return self


def _one_of(keys: Sequence[str]) -> RuntimeType:
    """The type of a field that takes one of these keys."""
    return Literal[tuple(keys)]


def interviewer_output_for(
    data_items: Sequence[str], topics: Sequence[str], message_keys: Sequence[str]
) -> type[InterviewerTurnOutput]:
    """`InterviewerTurnOutput` whose data, topic and message keys can only be the ones given.

    The schema lists them as the allowed values of the fields that name one, so what the
    interviewer ties to the plan and to the transcript always exists there.
    """
    fields: ModelFields = {}
    if data_items:
        fields["covered_by_last_answer"] = (
            GenericAlias(list, (_one_of(data_items),)),
            Field(
                default_factory=list,
                description=InterviewerTurnOutput.model_fields[
                    "covered_by_last_answer"
                ].description,
            ),
        )
    if topics:
        fields["topic"] = (
            _one_of(topics) | None,
            Field(
                default=None, description=InterviewerTurnOutput.model_fields["topic"].description
            ),
        )
    if message_keys:
        fields["follows_up_on"] = (
            _one_of(message_keys) | None,
            Field(
                default=None,
                description=InterviewerTurnOutput.model_fields["follows_up_on"].description,
            ),
        )
    if not fields:
        return InterviewerTurnOutput
    return create_model("InterviewerTurnOutput", __base__=InterviewerTurnOutput, **fields)


class PersonaAnswerOutput(OutputModel):  # noqa: D101 - older than the rule
    answer: str = Field(
        description=(
            "What the person says, in first person, in one to three sentences and at most 400 "
            "characters, as in a real interview. Say more only when asked to walk through "
            "something."
        )
    )
