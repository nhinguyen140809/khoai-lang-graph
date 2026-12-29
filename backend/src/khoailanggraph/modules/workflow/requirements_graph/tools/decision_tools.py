"""The tools with which an agent reads what the user decided in the project and asks the user.

The agent itself judges whether a question was asked before: two questions may differ in words and
mean the same thing, which no comparison of keys sees. So the answers are a source that it reads,
like the entries, and `ask_user` only asks. A question is put to the user as the questions of a
review are, so that the user answers it in the same way and the answer joins the decisions of the
project.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, Field, create_model

from khoailanggraph.modules.workflow.application.ports import DecisionRequest
from khoailanggraph.modules.workflow.domain.role_execution import ASK_USER_TOOL
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
    ReviewQuestionOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.step import review
from khoailanggraph.modules.workflow.requirements_graph.step.decision_ledger import ledger_lines
from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
    asked_questions_of,
    question_answers_of,
)
from khoailanggraph.shared.agents.tools import (
    AgentTool,
    ToolError,
    ToolErrorCode,
    ask_tool,
    read_tool,
)
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        DecisionLedger,
        DecisionLedgerEntry,
        UserDecisions,
    )
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        QuestionAnswer,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
        AskedQuestion,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId

# The names of the tools, as the definition names them and the model calls them.
DECISIONS_OVERVIEW = "decisions_overview"
DECISIONS_READ = "decisions_read"
ASK_USER = ASK_USER_TOOL

NO_DECISIONS = load_text(GRAPH_PACKAGE, "_no_decisions", 1)
DECISION_KEYS_NOT_FOUND = load_text(GRAPH_PACKAGE, "_decision_keys_not_found", 1)
DECISION_ENTRY = load_text(GRAPH_PACKAGE, "_decision_entry", 1)
ASK_USER_PROMPT = load_text(GRAPH_PACKAGE, "_ask_user_prompt", 1)
USER_ANSWERED = load_text(GRAPH_PACKAGE, "_user_answered", 1)
USER_NOT_ASKED = load_text(GRAPH_PACKAGE, "_user_not_asked", 1)
QUESTION_REFUSED = load_text(GRAPH_PACKAGE, "_question_refused", 1)
# What a line of an answer adds when the user left the question, and so took its default.
DEFAULT_TAKEN = load_text(GRAPH_PACKAGE, "_default_taken", 1)


@dataclass(frozen=True)
class UserAsks:
    """What the decision tools of one step work with: the run and the node that asks, whether
    the run stops for the user at that node, the decisions of the project and how the step asks.
    A run without a ledger reads no decision; a run that does not stop at the node, or that cannot
    ask, takes the default of each question at once."""

    run_id: str
    node: NodeId
    stops_for_user: bool
    ledger: DecisionLedger | None = None
    decisions: UserDecisions | None = None

    def entries(self) -> list[DecisionLedgerEntry]:
        """The answers of the user in the project, the newest first."""
        return [] if self.ledger is None else self.ledger.entries_of_project(self.run_id)


def decisions_overview(asks: UserAsks, description: str) -> AgentTool:
    """The tool that lists the answers of the user that still hold, one line each."""

    @read_tool(create_model(DECISIONS_OVERVIEW, __doc__=description), recorded=True)
    def run(_: BaseModel) -> str:
        return ledger_lines(asks.entries()) or NO_DECISIONS

    return run


class _QuestionKeysArgs(BaseModel):
    keys: list[str]


def decisions_read(asks: UserAsks, description: str, max_keys: int) -> AgentTool:
    """The tool that reads the answers to questions by key: the question with its choices, every
    answer it got, the newest first, and which of them still holds."""
    keys_field = Annotated[
        list[str],
        Field(min_length=1, max_length=max_keys, description="The keys of the questions."),
    ]
    args = create_model(
        DECISIONS_READ, __base__=_QuestionKeysArgs, __doc__=description, keys=keys_field
    )

    @read_tool(args, recorded=True)
    def run(call: _QuestionKeysArgs) -> str:
        wanted = list(dict.fromkeys(call.keys))
        entries = [entry for entry in asks.entries() if entry["question_key"] in wanted]
        found = {entry["question_key"] for entry in entries}
        missing = [key for key in wanted if key not in found]
        not_found = fill(DECISION_KEYS_NOT_FOUND, {"keys": ", ".join(missing)})
        if not entries:
            raise ToolError(ToolErrorCode.NOT_FOUND, not_found)
        return "\n\n".join([*map(_entry_text, entries), *([not_found] if missing else [])])

    return run


def _entry_text(entry: DecisionLedgerEntry) -> str:
    """One answer of the user, with its question and its choices."""
    [question] = asked_questions_of([entry["question"]])
    choices = ", ".join(f"{choice['key']} ({choice['label']})" for choice in question["choices"])
    return fill(
        DECISION_ENTRY,
        {
            "key": entry["question_key"],
            "question": question["prompt"],
            "choices": choices or "-",
            "answer": _answer_line(question, entry["answer"]),
            "decided_at": entry["decided_at"].isoformat(),
            "holds": "no" if entry["superseded"] else "yes",
        },
    )


class _AskArgs(BaseModel):
    questions: list[ReviewQuestionOutput]


def ask_user(asks: UserAsks, description: str) -> AgentTool:
    """The tool that puts questions to the user. The run stops until the user answers, and the
    answers come back as the result of the call; a run that may not stop takes the defaults."""
    questions_field = Annotated[
        list[ReviewQuestionOutput],
        Field(
            min_length=1,
            max_length=review.MAX_QUESTIONS,
            description="The questions, the one that changes the most first.",
        ),
    ]
    args = create_model(ASK_USER, __base__=_AskArgs, __doc__=description, questions=questions_field)

    @ask_tool(args)
    def run(call: _AskArgs) -> str:
        asked = _asked(call.questions)
        if asks.decisions is None or not asks.stops_for_user:
            return fill(USER_NOT_ASKED, {"answers": _answer_lines(asked, {})})
        request = DecisionRequest(
            node=asks.node,
            prompt=ASK_USER_PROMPT,
            options=[],
            questions=[dict(question) for question in asked],
            review_artifacts=[],
        )
        decision = asks.decisions.decision_on(request)
        answers = question_answers_of(decision.answers)
        return fill(
            USER_ANSWERED,
            {"answers": _answer_lines(asked, answers), "feedback": decision.feedback or "-"},
        )

    return run


def _asked(questions: Sequence[ReviewQuestionOutput]) -> list[AskedQuestion]:
    """The questions as the user is asked them. Raises `ToolError` for one that breaks the rules
    of a question, naming it, so that the model writes it again."""
    asked: list[AskedQuestion] = []
    taken: set[str] = set()
    for written in questions:
        question = review.agent_question(written.model_dump(mode="json"), taken)
        if question is None:
            words = {"key": written.key, "min_choices": str(review.MIN_CHOICES)}
            raise ToolError(ToolErrorCode.INVALID_ARGUMENT, fill(QUESTION_REFUSED, words))
        taken.add(question["key"])
        asked.append(question)
    return asked


def _answer_lines(questions: Sequence[AskedQuestion], answers: Mapping[str, QuestionAnswer]) -> str:
    """One line for each question: its key, the question and the answer."""
    return "\n".join(
        f"- {question['key']}: {question['prompt']} "
        + _answer_line(question, answers.get(question["key"]))
        for question in questions
    )


def _answer_line(question: AskedQuestion, answer: Mapping[str, object] | None) -> str:
    """The answer in words; for a question that the user left, its default and that it was
    taken."""
    if answer is None:
        default = review.answer_words(question, question["default_answer"])
        return fill(DEFAULT_TAKEN, {"answer": default or "-"})
    key = question["key"]
    return review.answer_words(question, question_answers_of({key: answer})[key]) or "-"
