"""The prompts of the roles: their sections, and the common settings that come before them."""

from __future__ import annotations

from importlib import resources

import pytest

from khoailanggraph.modules.workflow.assistance import definition as assistance
from khoailanggraph.modules.workflow.prompts import prompt_registry as prompt_loader
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs import review_outputs
from khoailanggraph.modules.workflow.requirements_graph.step import review
from khoailanggraph.shared.agents.chat_messages import SystemMessage, UserMessage
from khoailanggraph.shared.kernel.agent_role import AgentRole
from support.workflow_document import DOCUMENT

ROLES = sorted(wf.latest_definition().roles.agent_roles())
# The roles that speak in the voice of a stakeholder: they know only the person they play, so they
# read none of the common settings, which are about the app and its team.
IN_CHARACTER_ROLES = {"persona_agent"}
APP_ROLES = [role for role in ROLES if role not in IN_CHARACTER_ROLES]


def _system_of(role: str) -> str:
    entry = wf.latest_definition().roles.agent_roles()[AgentRole(role)]
    prompt = prompt_loader.load_cached(wf.GRAPH_PACKAGE, role, int(entry["prompt_version"]))
    values = {item.name: "X" for item in prompt.inputs}
    values["output_language"] = "Vietnamese"
    return prompt_loader.assemble_prompt(prompt, values)[0].text


@pytest.mark.parametrize("role", APP_ROLES)
def test_every_role_starts_with_the_common_settings_and_then_its_own_sections(role: str) -> None:
    system = _system_of(role)

    assert system.startswith("# Common settings")
    assert system.count("# Common settings") == 1
    assert system.index("# Common settings") < system.index(prompt_loader.COMMON_HEADING)
    assert system.index(prompt_loader.COMMON_HEADING) < system.index("\n## Role\n")
    assert "{{" not in system


@pytest.mark.parametrize("role", ROLES)
def test_every_role_has_skills_between_its_goal_and_its_inputs(role: str) -> None:
    system = _system_of(role)

    goal, skills, inputs = (
        system.index(f"\n## {title}\n") for title in ("Goal", "Skills", "Inputs")
    )
    assert goal < skills < inputs
    assert system[skills:inputs].count("\n- ") >= 3


def test_the_language_of_the_user_is_the_one_of_the_run() -> None:
    assert "Write in Vietnamese, in the words" in _system_of("planner")


# The roles that put questions to the user, and so read how to ask.
ASKING_ROLES = {"planner", "persona_generator", "requirement_engineer", "intent_router"}


# The roles that read what the user wrote about the documents, and so may read of a missing item.
REFERRED_ROLES = {
    "persona_generator",
    "analyst",
    "requirement_engineer",
    "backlog_manager",
    "intent_router",
}


def _common_of(role: str) -> str:
    return _system_of(role).split(prompt_loader.COMMON_HEADING)[0]


@pytest.mark.parametrize("role", APP_ROLES)
def test_every_role_reads_what_the_app_does_and_does_not_do(role: str) -> None:
    common = _common_of(role)

    assert "## The app and its users" in common
    assert "## What the app does not do" in common
    assert "## The team" in common


@pytest.mark.parametrize("role", APP_ROLES)
def test_only_the_roles_that_ask_the_user_read_how_to_ask(role: str) -> None:
    assert ("## Asking the user" in _common_of(role)) == (role in ASKING_ROLES)


@pytest.mark.parametrize("role", APP_ROLES)
def test_only_the_roles_that_read_requests_about_items_read_about_missing_ones(role: str) -> None:
    assert ("## What the user refers to" in _common_of(role)) == (role in REFERRED_ROLES)


@pytest.mark.parametrize("role", sorted(IN_CHARACTER_ROLES))
def test_a_role_in_character_knows_only_the_person_it_plays(role: str) -> None:
    system = _system_of(role)

    assert "# Common settings" not in system
    assert prompt_loader.COMMON_HEADING not in system
    assert system.startswith("## Role")


def test_the_common_settings_cover_the_writing_rules_and_how_to_ask() -> None:
    common = _common_of(AgentRole("planner"))

    for heading in ("Writing for people", "Asking the user", "How you work"):
        assert f"## {heading}" in common
    assert "Lead with the outcome" in common
    assert "complete sentences" in common


def test_the_assistant_reads_the_app_and_the_writing_rules_but_not_the_team_or_how_to_ask() -> None:
    prompt = prompt_loader.load_cached(
        assistance.GRAPH_PACKAGE,
        assistance.ASSISTANT_ROLE,
        assistance.prompt_version(assistance.ASSISTANT_ROLE),
    )
    common = prompt.system.split(prompt_loader.COMMON_HEADING)[0]

    assert common.startswith("# Common settings")
    for heading in (
        "The app and its users",
        "What the app does not do",
        "Writing for people",
        "What the user refers to",
    ):
        assert f"## {heading}" in common
    assert "## The team" not in common
    assert "## Asking the user" not in common
    assert "`out_of_scope`" in prompt.system


def test_common_topics_must_start_with_the_app_and_name_each_topic_once() -> None:
    for declared in (["writing.v1"], ["app.v1", "app.v1"], ["app"], []):
        with pytest.raises(ValueError, match="common"):
            prompt_loader._common_of(AgentRole("planner"), 3, declared)  # noqa: SLF001 - older than the rule


@pytest.mark.parametrize("role", ["persona_generator", "analyst", "requirement_engineer"])
def test_a_role_that_is_followed_by_a_review_has_the_skill_of_preparing_it(role: str) -> None:
    system = _system_of(role)

    assert "Preparing the review" in system
    assert "- `review`:" in system


def test_the_skills_come_after_the_goal_and_before_the_inputs_or_the_prompt_is_refused() -> None:
    titles = ["Role", "Goal", "Inputs", "Skills", "Procedure", "Rules"]
    wrong = "".join(f"\n## {title}\n\nx\n" for title in titles)

    with pytest.raises(ValueError, match="must appear in the order"):
        prompt_loader._validate_system_sections(AgentRole("planner"), 2, wrong)  # noqa: SLF001 - older than the rule


@pytest.mark.parametrize("role", sorted(ASKING_ROLES))
def test_the_limits_of_the_questions_come_from_the_definition(role: str) -> None:
    entry = wf.latest_definition().roles.agent_roles()[AgentRole(role)]
    prompt = prompt_loader.load_cached(wf.GRAPH_PACKAGE, role, int(entry["prompt_version"]))
    rules = wf.latest_definition().graph.question_rules()
    values = {item.name: "X" for item in prompt.inputs}
    values.update({key: str(value) for key, value in rules.items()})
    system = prompt_loader.assemble_prompt(prompt, values)[0].text

    assert f"Offer {rules['min_choices']} to {rules['max_choices']} options" in system
    for words in ("two to four choices", "two to four options", "at most three"):
        assert words not in system.casefold(), "a limit is written out instead of read"


def test_the_check_and_the_output_models_use_the_limits_of_the_definition() -> None:
    rules = wf.latest_definition().graph.question_rules()
    asked = review_outputs.ReviewOutput.model_fields["questions"].description
    choices = review_outputs.ReviewQuestionOutput.model_fields["choices"].description

    assert (
        rules["max_questions"],
        rules["min_choices"],
        rules["max_choices"],
    ) == (review.MAX_QUESTIONS, review.MIN_CHOICES, review.MAX_CHOICES)
    assert f"At most {rules['max_questions']} questions" in str(asked)
    assert f"{rules['min_choices']} to {rules['max_choices']} choices" in str(choices)


@pytest.mark.parametrize(
    ("package", "definition"),
    [(wf.GRAPH_PACKAGE, DOCUMENT), (assistance.GRAPH_PACKAGE, assistance.DEFINITION)],
)
def test_a_workflow_keeps_the_prompts_of_its_own_roles_only(
    package: str, definition: dict[str, object]
) -> None:
    entries = definition["agent_roles"]
    assert isinstance(entries, list)
    files = [path.name for path in (resources.files(package) / "prompts").iterdir()]
    # A name that starts with an underscore is a part of a request, not the prompt of a role.
    roles = {name.partition(".v")[0] for name in files if ".v" in name and name[0] != "_"}

    assert roles == {entry["key"] for entry in entries}


def test_the_user_message_is_stable_up_to_the_end_of_the_line_of_its_last_slow_input() -> None:
    prompt = prompt_loader.LoadedPrompt(
        role=AgentRole("analyst"),
        version=1,
        description="",
        output="",
        inputs=[],
        system="Sort.",
        user="<plan>{{ plan }}</plan>\n<task>{{ task }}</task>",
    )
    system, user = prompt_loader.assemble_prompt(
        prompt,
        {"plan": "Read.", "task": "Write."},
        "plan",
    )

    assert isinstance(system, SystemMessage)
    assert isinstance(user, UserMessage)
    assert system.stable_prefix_chars == len(system.text)
    assert user.text[: user.stable_prefix_chars] == "<plan>Read.</plan>"
