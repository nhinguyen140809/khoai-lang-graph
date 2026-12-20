"""The checkpoint nodes of the workflow: where the user reviews a document or answers questions.

Each checkpoint is built from its node in the definition (HITL per the v1 option keys: approval or
feedback). It never waits in a process: it hands the review to the executor, which stores it and
continues the run from the node that the answer leads to.
"""

# No postponed annotations here: LangGraph hands a node its config only when the annotation of
# `config` is the class itself, not its name as a string.
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig

from khoailanggraph.agents.requirements_engineering import review
from khoailanggraph.agents.requirements_engineering.definition import nodes as definition_nodes
from khoailanggraph.agents.requirements_engineering.nodes import (
    NodeFn,
    run_config_of,
    safe_node,
    sink_of,
    stop_prior_failure,
)
from khoailanggraph.agents.requirements_engineering.state import ArtifactRef, REState


def _take_default(node_id: str, stage: str, options: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The outcome of a checkpoint that has nothing to ask: its default option, taken at once."""
    outcome = {
        "node": node_id,
        "option": _default_key(options),
        "feedback": "",
        "automatic": True,
        # Nothing was asked, so there is no answer for the user to read in the record.
        "silent": True,
    }
    return {"checkpoint_outcomes": [outcome], "current_stage": stage}


def _default_key(options: Sequence[Mapping[str, Any]]) -> str:
    """The key of the default option; empty for a checkpoint that only asks and has no option."""
    chosen = next((opt for opt in options if opt.get("is_default")), None)
    return "" if chosen is None else str(chosen["key"])


def _questions_to_ask(spec: Mapping[str, Any], state: REState) -> list[dict[str, Any]]:
    """The questions of an `ask` checkpoint, which the agent chose.

    They are in the brief that an agent wrote for the review that follows (`asks_before`), or, with
    no review after it, in the brief written for the checkpoint itself."""
    key = str(spec.get("asks_before") or spec["id"])
    brief = state.get("review_briefs", {}).get(key)
    questions: list[dict[str, Any]] = review.checkpoint_review(
        {**spec, "agent_questions": True}, brief
    )["questions"]
    return questions


def make_checkpoint(
    node_id: str,
    artifact_kind: str,
) -> NodeFn:
    """Build one human-review checkpoint node from the definition's node.

    When the checkpoint is off (not in `run_config.review_checkpoints`, what experiment runs use)
    the default option is taken at once: the outcome is recorded as automatic and the artifacts
    under review turn approved when that option approves. When it is on, the node does not wait:
    it hands the review to the executor in `interrupt_payload` and ends the walk with the status
    `interrupted`. The executor stores the interrupt and, when the user answers, continues the
    workflow from the node that the chosen option leads to, so the state saved at this step is all
    a resume needs and no process has to stay alive while the user thinks.
    """
    spec = definition_nodes()[node_id]
    stage = str(spec.get("stage", ""))
    options = list(spec.get("options", []))

    @safe_node
    def node(
        state: REState,
        config: RunnableConfig | None = None,
    ) -> dict[str, Any]:
        # A checkpoint sits on a plain edge in places (checkpoint_plan right after the
        # planner), so a failure earlier in the chain must not become a wait for the user.
        if stop_prior_failure(state):
            return {}
        sink = sink_of(config or {})
        cfg = run_config_of(state)
        records = [
            record
            for kind in spec.get("review_artifact_kinds", [artifact_kind])
            if (record := sink.read_artifact(state["project_id"], str(kind))) is not None
        ]
        review_artifacts = [
            ArtifactRef(
                artifact_id=record["artifact_id"],
                kind=record["kind"],
                title=record["title"],
                version=record["version"],
            )
            for record in records
        ]
        if node_id in cfg.review_checkpoints:
            if spec.get("purpose") == "ask":
                questions = _questions_to_ask(spec, state)
                if not questions:
                    # Nothing to ask: the run goes on at once, without a pause that has no point.
                    return _take_default(node_id, stage, options)
                asked = {"prompt": spec["prompt"], "options": options, "questions": questions}
            else:
                asked = review.checkpoint_review(spec, state.get("review_briefs", {}).get(node_id))
            payload: dict[str, object] = {
                "node": node_id,
                "prompt": asked["prompt"],
                "options": asked["options"],
                "questions": asked["questions"],
                "allow_edits": bool(spec.get("allow_edits", False)),
                "review_artifacts": review_artifacts,
            }
            return {"status": "interrupted", "current_stage": stage, "interrupt_payload": payload}

        chosen: dict[str, Any] = next((opt for opt in options if opt.get("is_default")), {})
        outcome = {
            "node": node_id,
            "option": _default_key(options),
            "feedback": "",
            "automatic": True,
            # A checkpoint with no document under review has nothing to answer yet, so the
            # record does not show a default that nobody could have given.
            "silent": not records,
        }
        if bool(chosen.get("approves")):
            for record in records:
                sink.approve_artifact(record["artifact_id"])
        return {"checkpoint_outcomes": [outcome], "current_stage": stage}

    node.__name__ = node_id  # safe_node logs the wrapper under the node id
    return node


checkpoint_plan = make_checkpoint("checkpoint_plan", "elicitation_plan")
ask_personas = make_checkpoint("ask_personas", "persona_catalog")
ask_analysis = make_checkpoint("ask_analysis", "requirements_analysis")
ask_spec = make_checkpoint("ask_spec", "requirement_specification")
ask_message = make_checkpoint("ask_message", "elicitation_plan")
checkpoint_personas = make_checkpoint("checkpoint_personas", "persona_catalog")
checkpoint_analysis = make_checkpoint("checkpoint_analysis", "requirements_analysis")
checkpoint_spec = make_checkpoint("checkpoint_spec", "requirement_specification")
