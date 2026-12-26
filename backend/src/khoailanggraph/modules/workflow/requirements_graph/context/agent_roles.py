"""The agent roles whose nodes name their role in code: the node of each is written for that role.
The definition lists every role; a test checks that it lists each of these."""

from __future__ import annotations

from khoailanggraph.shared.kernel.agent_role import AgentRole

PLANNER = AgentRole("planner")
CORPUS_BUILDER = AgentRole("corpus_builder")
STAKEHOLDER_MINER = AgentRole("stakeholder_miner")
PERSONA_GENERATOR = AgentRole("persona_generator")
INTERVIEWER = AgentRole("interviewer")
PERSONA_AGENT = AgentRole("persona_agent")
ANALYST = AgentRole("analyst")
REQUIREMENT_ENGINEER = AgentRole("requirement_engineer")
BACKLOG_MANAGER = AgentRole("backlog_manager")
VALIDATOR = AgentRole("validator")
INTENT_ROUTER = AgentRole("intent_router")

NAMED_IN_CODE = frozenset(
    {
        PERSONA_GENERATOR,
        INTERVIEWER,
        PERSONA_AGENT,
        ANALYST,
        REQUIREMENT_ENGINEER,
        BACKLOG_MANAGER,
        VALIDATOR,
        INTENT_ROUTER,
    }
)
