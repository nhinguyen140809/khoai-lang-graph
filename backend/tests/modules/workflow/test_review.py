"""What the user is asked at a checkpoint, made from what the node before it wrote."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph.modules.workflow import NodeId, QuestionSource
from khoailanggraph.modules.workflow.requirements_graph import checkpoints
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls import asking
from khoailanggraph.modules.workflow.requirements_graph.outputs.analysis_outputs import (
    AnalystOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
    GeneratorOutputV2,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    EngineerOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node
from khoailanggraph.modules.workflow.requirements_graph.step.review import (
    checkpoint_review,
    describe_answers,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    CheckpointOutcome,
    ReviewBrief,
)
from khoailanggraph.modules.workflow.requirements_graph.step.task_brief import TaskBrief
from khoailanggraph.shared.kernel.question_type import QuestionType

if TYPE_CHECKING:
    from pydantic import BaseModel

    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        NodeDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (
        AskedQuestion,
    )

# The questions of the agent come with an `ask` checkpoint; its spec is the review one with them on.
SPEC: NodeDefinition = {
    **wf.latest_definition().graph.nodes()[NodeId("checkpoint_analysis")],
    "agent_questions": True,
}


LATEST_VERSION = wf.latest_definition().version


def _question(**fields: Any) -> dict[str, Any]:
    return {
        "key": "winner",
        "kind": "single_select",
        "prompt": "Whose wish wins on who approves a session?",
        "choices": [
            {"key": "students", "label": "The students: book in minutes"},
            {"key": "librarian", "label": "The librarian: approve every one"},
        ],
        "default_choice_keys": ["students"],
        **fields,
    }


def test_without_a_brief_the_words_of_the_definition_stand() -> None:
    asked = checkpoint_review(SPEC, None)

    assert asked["prompt"] == SPEC["prompt"]
    assert asked["options"] == SPEC["options"]
    assert asked["questions"] == []


def test_the_prompt_fits_the_case_and_an_option_may_suggest_what_to_say() -> None:
    brief: ReviewBrief = {
        "prompt": "I found two conflicts that still need your say.",
        "options": [
            {
                "key": "reject_reanalyse",
                "label": "Settle the conflicts",
                "suggested_feedback": "Settle both conflicts in favour of the students.",
            },
            {
                "key": "accept",
                "description": "The analysis goes on to the specification.",
                "suggested_feedback": "not for an option without feedback",
            },
            {"key": "unknown_key", "label": "ignored"},
        ],
    }

    asked = checkpoint_review(SPEC, brief)

    assert asked["prompt"] == "I found two conflicts that still need your say."
    by_key = {option["key"]: option for option in asked["options"]}
    assert by_key["reject_reanalyse"]["label"] == "Settle the conflicts"
    assert by_key["reject_reanalyse"]["suggested_feedback"].startswith("Settle both")
    assert by_key["reject_reanalyse"]["requires_feedback"] is True
    assert "suggested_feedback" not in by_key["accept"]
    assert by_key["accept"]["description"] == "The analysis goes on to the specification."
    assert "description" not in by_key["reject_reanalyse"], "left out, nothing is added"
    assert by_key["accept"]["label"] == "Approve analysis"
    assert len(asked["options"]) == len(SPEC["options"])


def test_a_question_of_the_agent_has_its_default_and_a_way_to_say_something_else() -> None:
    asked = checkpoint_review(SPEC, {"prompt": "x", "questions": [_question()]})

    (question,) = asked["questions"]
    assert question["source"] == "agent"
    assert question["type"] == "single_select"
    assert question["required"] is False, "left alone, the default stands"
    assert question["default_answer"] == {"choice_keys": ["students"], "text": None, "number": None}
    assert [choice["key"] for choice in question["choices"]] == ["students", "librarian", "other"]
    assert question["choices"][-1]["requires_text"] is True


def test_a_multiple_choice_defaults_to_the_first_choice_when_the_default_is_not_one() -> None:
    brief: ReviewBrief = {
        "questions": [_question(kind="multi_select", default_choice_keys=["nope"])]
    }

    (question,) = checkpoint_review(SPEC, brief)["questions"]

    assert question["type"] == "multi_select"
    assert question["min_selected"] == 1
    default = question["default_answer"]
    assert default is not None
    assert default["choice_keys"] == ["students"]


def test_a_free_text_question_is_optional() -> None:
    brief: ReviewBrief = {"questions": [_question(kind="free_text", choices=[])]}

    (question,) = checkpoint_review(SPEC, brief)["questions"]

    assert question["type"] == "free_text"
    assert question["required"] is False
    assert question["default_answer"] is None


def test_a_question_that_breaks_a_rule_is_dropped_and_at_most_three_are_kept() -> None:
    questions = [
        _question(key="Bad Key"),
        _question(key="one_choice", choices=[{"key": "a", "label": "A"}]),
        _question(key="no_prompt", prompt="  "),
        _question(key="odd_kind", kind="number"),
        _question(key="winner"),
        _question(key="winner"),
        _question(key="third"),
        _question(key="fourth"),
        _question(key="fifth"),
    ]

    asked = checkpoint_review(SPEC, {"questions": questions})

    assert [question["key"] for question in asked["questions"]] == ["winner", "third", "fourth"]


def test_a_checkpoint_that_does_not_allow_questions_asks_none() -> None:
    spec: NodeDefinition = {**SPEC, "agent_questions": False}

    assert checkpoint_review(spec, {"questions": [_question()]})["questions"] == []


def test_the_answers_become_lines_for_the_agents_that_go_on() -> None:
    (question,) = checkpoint_review(SPEC, {"questions": [_question()]})["questions"]

    chosen = describe_answers(
        [question], {"winner": {"choice_keys": ["librarian"], "text": None, "number": None}}
    )
    explained = describe_answers(
        [question],
        {"winner": {"choice_keys": ["other"], "text": "Both, by turns", "number": None}},
    )
    accepted = describe_answers([question], {})

    assert "The librarian: approve every one" in chosen
    assert "Both, by turns" in explained
    assert "The students: book in minutes" in accepted, "a question left alone is its default"
    assert chosen.startswith("What the user decided at the review:")


def test_questions_of_the_definition_are_not_repeated_in_the_decisions() -> None:
    question: AskedQuestion = {
        "key": "q",
        "type": QuestionType.FREE_TEXT,
        "prompt": "P",
        "required": False,
        "choices": [],
        "min_selected": None,
        "max_selected": None,
        "default_answer": None,
        "source": QuestionSource.DEFINITION,
    }

    assert (
        describe_answers([question], {"q": {"choice_keys": [], "text": "x", "number": None}}) == ""
    )


def test_the_suggestions_of_a_review_can_only_name_the_options_of_its_checkpoint() -> None:
    outputs: list[tuple[type[BaseModel], str]] = [
        (GeneratorOutputV2, "checkpoint_personas"),
        (AnalystOutput, "checkpoint_analysis"),
        (EngineerOutput, "checkpoint_spec"),
    ]
    for model, checkpoint in outputs:
        option = model.model_json_schema()["$defs"][f"ReviewOptionOf_{checkpoint}"]

        assert option["properties"]["key"]["enum"] == [
            entry["key"]
            for entry in wf.latest_definition().graph.nodes()[NodeId(checkpoint)]["options"]
        ]


def test_something_else_has_words_of_its_own_and_never_a_suggested_text() -> None:
    brief: ReviewBrief = {
        "options": [
            {
                "key": "other",
                "label": "Tell me what to change",
                "description": "Say it in your own words; the right step does it again.",
                "suggested_feedback": "never suggested",
            }
        ]
    }

    asked = checkpoint_review(SPEC, brief)

    other = next(option for option in asked["options"] if option["key"] == "other")
    assert other["label"] == "Tell me what to change"
    assert other["description"].startswith("Say it in your own words")
    assert "suggested_feedback" not in other
    assert other["requires_feedback"] is True


def test_the_questions_before_the_research_are_choices_with_the_assumption_of_the_planner() -> None:
    ask = wf.latest_definition().graph.nodes()[NodeId("checkpoint_plan")]
    # The brief as the planner leaves it: what it asks the user before the research begins.
    brief: ReviewBrief = {
        "questions": [
            {
                "key": "login",
                "kind": "single_select",
                "prompt": "How do students sign in?",
                "choices": [
                    {
                        "key": "campus",
                        "label": "With their campus account",
                        "description": "No new password to keep; the campus login does it all.",
                    },
                    {"key": "own", "label": "With an account of this app"},
                ],
                "default_choice_keys": ["campus"],
            },
            {"key": "notes", "kind": "free_text", "prompt": "Anything else to know?"},
        ]
    }
    state = {"review_briefs": {"checkpoint_plan": brief}}

    questions = checkpoints._questions_to_ask(ask, state)  # type: ignore[arg-type]  # noqa: SLF001 - older than the rule

    login = questions[0]
    assert login["type"] == "single_select"
    default = login["default_answer"]
    assert default is not None
    assert default["choice_keys"] == ["campus"]
    assert [choice["key"] for choice in login["choices"]] == ["campus", "own", "other"]
    assert login["choices"][-1]["requires_text"] is True
    assert login["choices"][0]["description"].startswith("No new password")
    assert "description" not in login["choices"][1], "a choice without words has none"
    assert questions[1]["type"] == "free_text"


def test_an_ask_without_a_brief_has_no_question() -> None:
    ask = wf.latest_definition().graph.nodes()[NodeId("ask_personas")]
    assert checkpoints._questions_to_ask(ask, {}) == []  # type: ignore[typeddict-item]  # noqa: SLF001 - older than the rule


def _outcome(node: NodeId, feedback: str, *, automatic: bool = False) -> CheckpointOutcome:
    return CheckpointOutcome(node=node, option="", feedback=feedback, automatic=automatic)


def test_what_the_user_answered_to_the_questions_before_a_review_is_read_after_it() -> None:
    state = {
        "checkpoint_outcomes": [
            _outcome(node_ids.ASK_SPEC, "- How long until a room is released? Fifteen minutes"),
            _outcome(node_ids.CHECKPOINT_SPEC, "Split the booking requirement."),
            # The agent asked again after a rework, and the user said the same.
            _outcome(node_ids.ASK_SPEC, "- How long until a room is released? Fifteen minutes"),
            _outcome(node_ids.ASK_SPEC, "- How many steps on a phone? Five steps"),
        ]
    }

    decided = TaskBrief(outcomes=state["checkpoint_outcomes"]).decisions(node_ids.CHECKPOINT_SPEC)

    assert decided.splitlines().count("- How long until a room is released? Fifteen minutes") == 1
    assert "- How many steps on a phone? Five steps" in decided
    assert "Split the booking requirement." in decided


def test_questions_that_were_not_answered_are_not_read_as_decisions() -> None:
    state = {
        "checkpoint_outcomes": [
            _outcome(
                node_ids.ASK_SPEC, "- A default nobody chose? Fifteen minutes", automatic=True
            ),
            _outcome(node_ids.ASK_ANALYSIS, "- Another review's question? Keep them"),
        ]
    }

    assert (
        TaskBrief(outcomes=state["checkpoint_outcomes"]).decisions(node_ids.CHECKPOINT_SPEC) == ""
    )


def test_an_agent_that_asks_first_waits_for_the_answers_then_writes() -> None:
    def state(briefs: dict[str, Any]) -> Any:
        return {"status": "ok", "review_briefs": briefs}

    waiting = {"checkpoint_spec": {"questions": [{"key": "limit"}]}}
    written = {"checkpoint_spec": {"prompt": "The specification holds 18 requirements."}}

    assert (
        next_node(node_ids.REQUIREMENT_ENGINEER, state(waiting), wf.latest_definition().version)
        == "ask_spec"
    )
    assert (
        next_node(node_ids.REQUIREMENT_ENGINEER, state(written), wf.latest_definition().version)
        == "checkpoint_spec"
    )
    assert (
        next_node(node_ids.REQUIREMENT_ENGINEER, state({}), wf.latest_definition().version)
        == "checkpoint_spec"
    )
    assert (
        next_node(node_ids.ASK_SPEC, state(waiting), wf.latest_definition().version)
        == "requirement_engineer"
    )
    assert (
        next_node(node_ids.PERSONA_GENERATOR, state({}), wf.latest_definition().version)
        == "checkpoint_personas"
    )
    assert (
        next_node(node_ids.ASK_PERSONAS, state({}), wf.latest_definition().version)
        == "persona_generator"
    )
    # The questions of the analyst come after its document: they go on to the review.
    assert (
        next_node(node_ids.ASK_ANALYSIS, state({}), wf.latest_definition().version)
        == "checkpoint_analysis"
    )


def test_a_draft_replaces_the_questions_that_were_asked_before_it() -> None:
    state: Any = {"review_briefs": {"checkpoint_spec": {"questions": [{"key": "limit"}]}}}

    assert asking.review_for(state, node_ids.CHECKPOINT_SPEC, object()) == {"review_briefs": {}}
