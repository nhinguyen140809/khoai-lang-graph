"""The nodes of the requirements engineering graph that the code names, by their id in the
workflow definition."""

from __future__ import annotations

from khoailanggraph.shared.kernel.node_id import NodeId

PLANNER = NodeId("planner")
CORPUS_BUILDER = NodeId("corpus_builder")
STAKEHOLDER_MINER = NodeId("stakeholder_miner")
PERSONA_GENERATOR = NodeId("persona_generator")
INTERVIEWER = NodeId("interviewer")
PERSONA_AGENT = NodeId("persona_agent")
ANALYST = NodeId("analyst")
REWORK_ELICITATION = NodeId("rework_elicitation")
REQUIREMENT_ENGINEER = NodeId("requirement_engineer")
BACKLOG_MANAGER = NodeId("backlog_manager")
VALIDATOR = NodeId("validator")
INTENT_ROUTER = NodeId("intent_router")
CHECKPOINT_PLAN = NodeId("checkpoint_plan")
CHECKPOINT_PERSONAS = NodeId("checkpoint_personas")
CHECKPOINT_ANALYSIS = NodeId("checkpoint_analysis")
CHECKPOINT_SPEC = NodeId("checkpoint_spec")
ASK_PERSONAS = NodeId("ask_personas")
ASK_ANALYSIS = NodeId("ask_analysis")
ASK_SPEC = NodeId("ask_spec")
ASK_MESSAGE = NodeId("ask_message")

# The point after each node where a walk turns to the intent router when the user sent a message
# meanwhile. The graph adds it; the definition does not name it, and it is no step of the run.
SAFE_POINT = NodeId("safe_point")

# The two ends of every graph: the node that a walk starts from and the one that it stops at.
START = NodeId("__start__")
END = NodeId("__end__")
