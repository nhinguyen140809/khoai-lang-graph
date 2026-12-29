"""What each role of the workflow reads, section by section.

A section is named by the placeholder of the prompt that it fills. Its stability says how often it
changes in a run: the prompt places what changes less first, so that a provider reuses the start of
the request from call to call. The budget of a section and what becomes of it above the budget come
from the material of the role in the workflow definition; a section without one is never shortened.

A recipe names everything that its role reads: the role is given no other text. `withheld` names
what a role must never read, as the report of the workflow requires: the persona agent reads no
message of the user and no comment, the validator no comment, and the interviewer only the comments
given to it, never the list of them.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.domain.role_execution import ExecutionMode
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles
from khoailanggraph.shared.agents.context import Recipe, SectionRule, Stability
from khoailanggraph.shared.kernel.agent_role import AgentRole

if TYPE_CHECKING:
    from collections.abc import Mapping

# What a user writes to the run, and what anyone writes about an item.
USER_MESSAGES = frozenset({"messages", "history_summary", "history", "message"})
COMMENTS = frozenset({"comments"})

_FIXED = SectionRule(Stability.FIXED)
_SLOW = SectionRule(Stability.SLOW)
_STEP = SectionRule(Stability.STEP)

# The inputs of the System part, which change only with the definition: the language of the
# answers, the limits of the choices that an agent offers, and of the questions that it asks.
_LANGUAGE = ("output_language",)
_CHOICES = (*_LANGUAGE, "min_choices", "max_choices")
_QUESTIONS = (*_CHOICES, "max_questions")


def _recipe(
    role: AgentRole,
    system: tuple[str, ...],
    slow: tuple[str, ...],
    step: tuple[str, ...],
    withheld: frozenset[str] = frozenset(),
) -> Recipe:
    sections = {
        **dict.fromkeys(system, _FIXED),
        **dict.fromkeys(slow, _SLOW),
        **dict.fromkeys(step, _STEP),
    }
    return Recipe(role, MappingProxyType(sections), withheld)


RECIPES: Mapping[AgentRole, Recipe] = MappingProxyType(
    {
        AgentRole(recipe.name): recipe
        for recipe in (
            _recipe(
                agent_roles.PLANNER,
                _QUESTIONS,
                (),
                ("intent", "directive", "current_plan", "task"),
            ),
            _recipe(
                agent_roles.CORPUS_BUILDER,
                _LANGUAGE,
                ("intent", "plan", "target_sources_num"),
                ("current_sources", "directive", "search_results"),
            ),
            _recipe(
                agent_roles.STAKEHOLDER_MINER,
                _LANGUAGE,
                ("intent", "known_groups"),
                ("source", "document"),
            ),
            # The observations come before the aspects in the prompt. They change only when the
            # miner runs again, never between two rounds of the generator.
            _recipe(
                agent_roles.PERSONA_GENERATOR,
                _QUESTIONS,
                ("intent", "plan", "observations", "aspects", "faces"),
                ("target_personas_num", "current_personas", "decisions", "task"),
            ),
            _recipe(
                agent_roles.INTERVIEWER,
                _LANGUAGE,
                ("plan", "max_turns"),
                (
                    "directive",
                    "open_assumptions",
                    "persona",
                    "interview_summary",
                    "transcript",
                    "coverage",
                    "turn",
                    "limit_reached",
                ),
                COMMENTS,
            ),
            _recipe(
                agent_roles.PERSONA_AGENT,
                _LANGUAGE,
                (),
                ("persona", "knowledge", "interview_summary", "conversation", "question"),
                COMMENTS | USER_MESSAGES,
            ),
            _recipe(
                agent_roles.ANALYST,
                _CHOICES,
                ("topics", "personas"),
                ("transcripts", "current_analysis", "directive"),
            ),
            _recipe(
                agent_roles.REQUIREMENT_ENGINEER,
                _QUESTIONS,
                (
                    "analyzed_requirements",
                    "latent_needs",
                    "assumptions",
                    "conflicts",
                    "open_questions",
                ),
                ("current_specification", "directive", "task"),
            ),
            _recipe(
                agent_roles.BACKLOG_MANAGER,
                _LANGUAGE,
                ("specification",),
                ("current_backlog", "directive"),
            ),
            _recipe(
                agent_roles.VALIDATOR,
                ("categories", "output_language"),
                (),
                ("specification", "backlog", "open_issues", "iteration", "directive"),
                COMMENTS,
            ),
            _recipe(
                agent_roles.INTENT_ROUTER,
                _CHOICES,
                ("project", "history_summary"),
                ("specification", "backlog", "decisions", "history", "messages", "missing_keys"),
            ),
        )
    }
)


# A role that works with tools reads what it needs through them, so its prompt holds less: the
# analyst reads the interviews with its tools, and the analysis as a list of keys and titles.
TOOL_LOOP_RECIPES: Mapping[AgentRole, Recipe] = MappingProxyType(
    {
        # The planner reads the same small prompt in both modes: its tools read only what the user
        # decided.
        agent_roles.PLANNER: RECIPES[agent_roles.PLANNER],
        # The interviewer reads the same prompt in both modes: its tools read only what the prompt
        # leaves out, the older messages and the items that a directive names.
        agent_roles.INTERVIEWER: RECIPES[agent_roles.INTERVIEWER],
        # The router reads the items and what the user decided with its tools, and may ask. The
        # steps it may choose, with when to choose each, come from the edges of the definition.
        agent_roles.INTENT_ROUTER: _recipe(
            agent_roles.INTENT_ROUTER,
            (*_QUESTIONS, "targets"),
            ("project", "history_summary"),
            ("specification", "backlog", "steps", "history", "messages", "missing_keys", "task"),
        ),
        # The corpus builder reads the pages that its search finds as the results of its tools.
        agent_roles.CORPUS_BUILDER: _recipe(
            agent_roles.CORPUS_BUILDER,
            (*_LANGUAGE, "source_kinds"),
            ("intent", "plan", "target_sources_num"),
            ("current_sources", "uploads", "directive"),
        ),
        # The miner reads the text of the document with its tools, a page at a time.
        agent_roles.STAKEHOLDER_MINER: _recipe(
            agent_roles.STAKEHOLDER_MINER,
            _LANGUAGE,
            ("intent", "known_groups"),
            ("source", "task"),
        ),
        # The persona generator reads the observations with its tools: a project can hold many.
        agent_roles.PERSONA_GENERATOR: _recipe(
            agent_roles.PERSONA_GENERATOR,
            _QUESTIONS,
            ("intent", "plan", "aspects", "faces"),
            ("target_personas_num", "current_personas", "directive", "task"),
        ),
        agent_roles.ANALYST: _recipe(
            agent_roles.ANALYST,
            _LANGUAGE,
            ("topics", "personas"),
            ("current_analysis", "directive"),
        ),
        agent_roles.REQUIREMENT_ENGINEER: _recipe(
            agent_roles.REQUIREMENT_ENGINEER,
            _QUESTIONS,
            ("analysis", "open_questions"),
            ("current_specification", "directive", "task"),
        ),
        agent_roles.BACKLOG_MANAGER: _recipe(
            agent_roles.BACKLOG_MANAGER,
            _LANGUAGE,
            ("specification",),
            ("current_backlog", "directive", "task"),
        ),
        # The validator reads the specification and the backlog with its tools, and the open
        # issues of the analysis by title.
        agent_roles.VALIDATOR: _recipe(
            agent_roles.VALIDATOR,
            ("categories", "output_language"),
            (),
            ("open_issues", "iteration", "directive", "task"),
            COMMENTS,
        ),
    }
)


def recipe_of(role: AgentRole, mode: ExecutionMode = ExecutionMode.STRUCTURED_OUTPUT) -> Recipe:
    """The recipe of a role that runs in `mode`; `ValueError` for a role that has none."""
    recipe = (TOOL_LOOP_RECIPES if mode is ExecutionMode.TOOL_LOOP else RECIPES).get(role)
    if recipe is None:
        msg = f"the role '{role}' has no context recipe"
        raise ValueError(msg)
    return recipe
