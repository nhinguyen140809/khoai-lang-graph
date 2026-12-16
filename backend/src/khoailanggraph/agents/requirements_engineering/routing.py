"""Routing functions of the conditional edges of `definition.v2.json` (§2.1).

Only these read `checkpoint_outcomes`, `pending_messages`, `routed_target`,
and `status` to pick the next node — so the option of a checkpoint decides the
very edge the workflow definition names, the guard closes a still-failing run
at max_iterations, and every error drains to the graph exit. Every other
state field is written by nodes only; to stay pure, none of these functions
touches the store or a model.
"""

from collections.abc import Callable

from langgraph.graph import END

from khoailanggraph.agents.requirements_engineering import orchestrator
from khoailanggraph.agents.requirements_engineering.state import REState


def _latest_outcome(state: REState, node_id: str) -> str:
    for outcome in reversed(state.get("checkpoint_outcomes", [])):
        if outcome["node"] == node_id:
            return str(outcome["option"])
    return ""


def _status(state: REState) -> str:
    return str(state.get("status", ""))


def route_error(state: REState) -> str:
    """Every router's first clause: a failed node, and a checkpoint that waits for the user,
    drain to the graph exit; the executor decides what happens next."""
    return END if _status(state) in {"failed", "interrupted"} else ""


def route_start(state: REState) -> str:
    """`__start__ -> intent_router`: every run begins by reading the message it starts with, which
    says that it got the message and what happens next. A walk that continues a run (a resume, a
    retry, a delivered message) names its node in `start_at`."""
    if state.get("start_at"):
        return str(state["start_at"])
    return "intent_router"


# The answer of a review that none of its options say: the words of the user go to the intent
# router as a message, and it decides which step does the work again.
OTHER_OPTION = "other"


def route_after_personas(state: REState) -> str:
    """`checkpoint_personas → {interviewer, intent_router}`: the interviews start when the
    interviewees are approved; something else goes to the intent router."""
    if route_error(state):
        return route_error(state)
    if _latest_outcome(state, "checkpoint_personas") == OTHER_OPTION:
        return "intent_router"
    return "interviewer"


def route_after_interviewer(state: REState) -> str:
    """A fresh turn → persona_agent; the terminal flag → analyst."""
    if route_error(state):
        return route_error(state)
    if orchestrator.interviews_complete(state):
        return "analyst"
    return "persona_agent"


def route_after_analyst(state: REState) -> str:
    """`analyst → rework_elicitation | checkpoint_analysis` (§2.1): only the
    analyst's open-and-unresolvable conflicts stop the flow — the prototype's
    self-trigger, now keyed to v1's artifacts (heuristic until §C.6)."""
    if route_error(state):
        return route_error(state)
    review_pending = state.get("response_analyst_status", "")
    if review_pending == "needs_interviews":
        return "rework_elicitation"
    return "ask_analysis"


def route_after_analysis(state: REState) -> str:
    """`checkpoint_analysis` goes to the next stage, back to the analyst or the interviews, or,
    for something else, to the intent router."""
    if route_error(state):
        return route_error(state)
    option = _latest_outcome(state, "checkpoint_analysis")
    if option == OTHER_OPTION:
        return "intent_router"
    if option == "reject_reanalyse":
        return "analyst"
    if option == "reject_reinterview":
        return "rework_elicitation"
    return "requirement_engineer"


def route_after_spec(state: REState) -> str:
    """`checkpoint_spec → {backlog_manager, requirement_engineer}`."""
    if route_error(state):
        return route_error(state)
    option = _latest_outcome(state, "checkpoint_spec")
    if option == OTHER_OPTION:
        return "intent_router"
    if option == "not_ok":
        return "requirement_engineer"
    return "backlog_manager"


def route_after_validator(state: REState) -> str:
    """`validator → {__end__, backlog_manager, ask_open_issues}`: what the backlog manager can
    fix goes back to it. A specification the user approved is never written again without them, so
    for what else is open the user is asked, or, in a run that asks nothing, the run ends."""
    if route_error(state):
        return route_error(state)
    if state.get("status") == "succeeded":
        return END
    if str(state.get("response_validator_status", "")) != "fail":
        return END
    return "backlog_manager" if state.get("repairing") == "backlog" else "ask_open_issues"


def route_after_open_issues(state: REState) -> str:
    """`ask_open_issues → {requirement_engineer, backlog_manager, __end__}`: the step that fixes
    what the user answered; the end when they left every point as it is."""
    if route_error(state):
        return route_error(state)
    for outcome in reversed(state.get("checkpoint_outcomes", [])):
        if outcome["node"] == "ask_open_issues":
            return str(outcome.get("revise") or "") or END
    return END


def route_after_spec_check(state: REState) -> str:
    """`spec_check → {requirement_engineer, checkpoint_spec}`: what the check finds is repaired
    once before the user reviews the specification."""
    if route_error(state):
        return route_error(state)
    if state.get("repairing") == "specification" and state.get("repair_fresh"):
        return "requirement_engineer"
    return "checkpoint_spec"


def route_after_intent_router(state: REState) -> str:
    """The told targets of the definition: one of the five agent stages."""
    if route_error(state):
        return route_error(state)
    target = str(state.get("routed_target", ""))
    allowed = {
        "planner",
        "persona_generator",
        "interviewer",
        "analyst",
        "requirement_engineer",
        "backlog_manager",
    }
    if target == "ask_message":
        return "ask_message"
    return target if target in allowed else "analyst"


def route_after_planner(state: REState) -> str:
    """`planner → {checkpoint_plan, corpus_builder}`: a planning round that left questions to ask
    goes to the checkpoint that asks them, and the planner comes back to write the plan; a round
    that wrote the plan goes on to the research."""
    if route_error(state):
        return route_error(state)
    brief = state.get("review_briefs", {}).get("checkpoint_plan", {})
    waiting = brief.get("questions") or brief.get("fixed_questions")
    return "checkpoint_plan" if waiting else "corpus_builder"


def route_after_plan(state: REState) -> str:
    """`checkpoint_plan → planner`: the answers are in the idea, and the plan is written."""
    if route_error(state):
        return route_error(state)
    return "planner"


def _route_after_ask(review_node: str) -> Callable[[REState], str]:
    """The route of an `ask` checkpoint: after the answers, on to the review it precedes."""

    def route(state: REState) -> str:
        return route_error(state) or review_node

    return route


def route_after_ask_personas(state: REState) -> str:
    """`ask_personas → {checkpoint_personas, persona_generator}`: answers that change what the
    persona generator proposed send it back to make the interviewees again, once; the review of
    the personas follows. Answers that keep its proposal go straight on to the review."""
    if route_error(state):
        return route_error(state)
    for outcome in reversed(state.get("checkpoint_outcomes", [])):
        if outcome["node"] == "ask_personas":
            return "persona_generator" if outcome.get("changed") else "checkpoint_personas"
    return "checkpoint_personas"


def route_after_ask_analysis(state: REState) -> str:
    """`ask_analysis → {rework_elicitation, analyst, checkpoint_analysis}`: a point the user left
    to the interviewees is asked of them; other answers go back to the analyst, which writes them
    into the analysis. Either way the review that follows shows the analysis as the answers leave
    it. The pass that comes back asks nothing, so the walk is taken once."""
    if route_error(state):
        return route_error(state)
    for outcome in reversed(state.get("checkpoint_outcomes", [])):
        if outcome["node"] != "ask_analysis":
            continue
        if outcome.get("automatic"):
            break
        if outcome.get("to_interviews"):
            return "rework_elicitation"
        return "analyst" if outcome.get("feedback") else "checkpoint_analysis"
    return "checkpoint_analysis"


def route_after_ask_spec(state: REState) -> str:
    """`ask_spec → {spec_check, requirement_engineer}`: the questions of the requirement
    engineer are decisions its specification left open, so the answers, a default one included, go
    back to it to be written into the specification before the check; it asks nothing again, so
    the edge back is taken once. Without answers the check of the specification follows."""
    if route_error(state):
        return route_error(state)
    for outcome in reversed(state.get("checkpoint_outcomes", [])):
        if outcome["node"] == "ask_spec":
            answered = not outcome.get("automatic") and bool(outcome.get("feedback"))
            return "requirement_engineer" if answered else "spec_check"
    return "spec_check"


route_after_ask_message = _route_after_ask("intent_router")


CHECKPOINT_ROUTES = {
    "checkpoint_plan": route_after_plan,
    "ask_personas": route_after_ask_personas,
    "ask_analysis": route_after_ask_analysis,
    "ask_spec": route_after_ask_spec,
    "ask_message": route_after_ask_message,
    "checkpoint_personas": route_after_personas,
    "checkpoint_analysis": route_after_analysis,
    "checkpoint_spec": route_after_spec,
    "ask_open_issues": route_after_open_issues,
}


def next_after_checkpoint(node_id: str, state: REState) -> str:
    """The node the workflow continues at once a checkpoint holds its outcome: the edge the chosen
    option names; the end of the walk when the state is failed."""
    return CHECKPOINT_ROUTES[node_id](state)
