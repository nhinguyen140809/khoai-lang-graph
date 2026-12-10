"""The nodes of the requirements engineering graph (version 2).

The topology follows `definition.v2.json` exactly (mapping §2.1): planner →
corpus_builder → stakeholder_miner → persona_generator → checkpoint_personas
→ the interview loop → analyst → (rework_elicitation | checkpoint_analysis) →
requirement_engineer → checkpoint_spec → backlog_manager → validator. The
research stage (MAJ-EVAL, arXiv:2507.21028) grounds the personas in real
documents: the corpus builder curates search hits into source documents, the
miner pulls stakeholder observations with verbatim evidence out of them, and
the persona generator builds every persona from the observations, rejecting
any evidence quote that does not appear in the mined record. Checkpoint
options walk the conditional edges named after them; the analyst verdict
decides whether the stakeholders are interviewed again; the validator ends a
still-failing run at the iteration limit instead of failing the run.

Every agent node calls `llm.get_chat_model(role, config)` — never a
hard-coded model — and returns a structured output model, never prose. Every
artifact and link goes through the `ArtifactSink` of the run, which enforces
the domain rules; the state keeps references only. A node failure becomes an
error update that drains the run to the graph exit (the safe_node pattern of
the prototype); LangGraph control flow (a checkpoint's `interrupt`) passes
through untouched. Nothing here imports FastAPI or the features layer.
"""

import copy
import hashlib
import json
import re
import time
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from functools import wraps
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, TypeVar, cast

import structlog
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from khoailanggraph.agents import prompts as prompt_loader
from khoailanggraph.agents.requirements_engineering import (
    corpus_search,
    decided,
    hand,
    ledger,
    orchestrator,
    points,
    review,
    rounds,
    scale,
    withdrawal,
)
from khoailanggraph.agents.requirements_engineering import validation as validation_checks
from khoailanggraph.agents.requirements_engineering.decisions import (
    AppliedDecision,
    DecisionResult,
    DecisionSpec,
    apply_confidence_policy,
    policy_from_environment,
    run_decision,
)
from khoailanggraph.agents.requirements_engineering.definition import (
    agent_roles as definition_agent_roles,
)
from khoailanggraph.agents.requirements_engineering.definition import link_types as get_link_types
from khoailanggraph.agents.requirements_engineering.definition import nodes as definition_nodes
from khoailanggraph.agents.requirements_engineering.definition import (
    persona_aspects as definition_persona_aspects,
)
from khoailanggraph.agents.requirements_engineering.definition import value_lists as get_value_lists
from khoailanggraph.agents.requirements_engineering.outputs import (
    AmbiguityIssueDraft,
    AnalystOutput,
    BacklogOutput,
    ConflictDraft,
    CorpusBuilderOutput,
    EngineerOutput,
    GeneratorOutputV2,
    IntentDirectiveOutput,
    InterviewerTurnOutput,
    ItemLink,
    LinkRef,
    MessageLink,
    MinerOutput,
    NewSource,
    PersonaAnswerOutput,
    PlannerOutput,
    PlannerQuestionsOutput,
    PreviousIssueVerdict,
    ResolutionDraft,
    ValidationIssueDraft,
    ValidatorOutput,
    generator_output_for,
    interviewer_output_for,
)
from khoailanggraph.agents.requirements_engineering.ports import (
    AnsweredChange,
    ArtifactRecord,
    ArtifactSink,
    DirectiveItem,
    DirectiveSink,
    ItemRecord,
    LlmGate,
    RunLimitError,
    StaleItemError,
)
from khoailanggraph.agents.requirements_engineering.state import ArtifactRef, REState
from khoailanggraph.agents.requirements_engineering.views import (
    prompt_view,
    prompt_views,
    transcript_lines,
)
from khoailanggraph.domain import rules as domain_rules
from khoailanggraph.domain.errors import IntegrityError
from khoailanggraph.domain.faces import age_tag_of, catalog_view_lines, sanitize_face
from khoailanggraph.domain.run_config import RunConfig
from khoailanggraph.llm import get_chat_model, resolve_model_id
from khoailanggraph.llm.usage import RunawayReplyError, UsageHandler
from khoailanggraph.tools.research import research_queries, research_search_of

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel

PROMPTS_PACKAGE = "khoailanggraph.agents.requirements_engineering"

# One degenerate streamed generation retries fresh twice before failing.
_LLM_PARSE_ATTEMPTS = 3

logger = structlog.get_logger(__name__)

# How much of a document the corpus shows of it, when the system and not the model writes it.
SOURCE_EXCERPT_LENGTH = 400

_T = TypeVar("_T", bound=BaseModel)
NodeFn = Callable[..., dict[str, Any]]

ItemRefDict = dict[str, Any]
Known = dict[str, ItemRefDict]


def _log_decision(
    node: str,
    decision_id: str,
    result: DecisionResult,
    applied: list[AppliedDecision],
    extra: str,
) -> None:
    """One structured log line per gate decision — the observability of the
    decision layer: provider, per-spec action, fallback, latency."""
    logger.info(
        "decision",
        node=node,
        decision_id=decision_id,
        provider=result.provider,
        fallback_used=result.fallback_used,
        latency_ms=round(result.latency_ms, 1),
        applied=[item.model_dump(mode="json") for item in applied],
        summary=extra,
    )


# ---------------------------------------------------------------------------
# Config access and the one LLM call helper


def _configurable(config: Mapping[str, Any] | RunnableConfig | None) -> Mapping[str, Any]:
    value = dict(config or {}).get("configurable", {})
    return value if isinstance(value, dict) else {}


def _review_for(state: REState, checkpoint: str, output: Any) -> dict[str, Any]:
    """The state update that keeps what a node wrote for the review after it. A pass that wrote
    no review takes the one of the pass before away: its words and its questions are about a
    document that has changed since."""
    brief = getattr(output, "review", None)
    briefs = dict(state.get("review_briefs", {}))
    if brief is None:
        if briefs.pop(checkpoint, None) is None:
            return {}
    else:
        briefs[checkpoint] = brief.model_dump(mode="json")
    return {"review_briefs": briefs}


def _decisions_of(state: REState, checkpoint: str) -> str:
    """What the user decided before `checkpoint` goes on, when they answered questions of the
    agent: the lines that the agents after it read as part of their instruction.

    Those are what the user answered at the latest review of `checkpoint`, and what they answered
    to the questions that were asked before it (the node with `asks_before` of `checkpoint`), in
    every round of the run, each line once: an agent that comes back after a rework reads what the
    user already said, so that it does not ask it again."""
    asks = {
        node_id
        for node_id, spec in definition_nodes().items()
        if checkpoint in (spec.get("asks_before"), spec.get("revises"))
    }
    lines: list[str] = []
    for outcome in state["checkpoint_outcomes"]:
        if outcome["node"] not in asks or outcome.get("automatic"):
            continue
        for line in outcome["feedback"].splitlines():
            if line and line not in lines:
                lines.append(line)
    latest = ""
    for outcome in reversed(state["checkpoint_outcomes"]):
        if outcome["node"] == checkpoint:
            latest = outcome["feedback"] if not outcome.get("automatic") else ""
            break
    return _instruction(latest, "\n".join(lines))


def _asked_in_messages(
    state: Mapping[str, Any], config: Mapping[str, Any] | RunnableConfig
) -> list[str]:
    """What each message of the user in this run asked for, as the intent router restated it,
    oldest first. A directive that an agent wrote is not the user's."""
    asked = []
    for directive_id in state.get("rework_directives", []):
        directive = _directive_sink(config).read_directive(directive_id)
        if directive is not None and directive["kind"] == "intent":
            asked.append(str(directive["instruction"]))
    return asked


def _messages_by_step(
    state: Mapping[str, Any], config: Mapping[str, Any] | RunnableConfig
) -> list[tuple[str, str]]:
    """What each message of the user in this run asked for, with the step the router sent it to."""
    asked = []
    for directive_id in state.get("rework_directives", []):
        directive = _directive_sink(config).read_directive(directive_id)
        if directive is not None and directive["kind"] == "intent":
            asked.append((str(directive["target_node"]), str(directive["instruction"])))
    return asked


def _named_to_be_asked(state: Mapping[str, Any], config: Mapping[str, Any]) -> set[str]:
    """The interviewees that the next round of interviews is for: the ones behind the points the
    user left to them, and the ones that messages of the user name and no analysis has answered
    yet. Empty, which is every interviewee, when the newest
    thing sent to the interviewer names nobody."""
    handled = state.get("handled_requests") or {}
    named: set[str] = set()
    newest: set[str] = set()
    targeted = False
    number = 0
    for directive_id in state.get("rework_directives", []):
        directive = _directive_sink(config).read_directive(directive_id)
        if directive is None:
            continue
        number += directive["kind"] == "intent"
        if directive["target_node"] != "interviewer":
            continue
        newest = set(directive.get("ask", []))
        targeted = directive["kind"] == "rework"
        if directive["kind"] == "intent" and f"M-{number}" not in handled:
            named |= newest
    if targeted:
        # The round the server targets: the people behind the points the user left to them.
        named |= newest
    return named if newest else set()


def _not_asked(
    state: Mapping[str, Any],
    config: Mapping[str, Any],
    sink: ArtifactSink,
    asked: Sequence[ledger.Request],
) -> dict[str, ledger.Unmet]:
    """For each waiting request that was sent to the interviewer and that the interviews did not
    carry out, what is missing: whom nobody asked, or that no question was asked at all."""
    waiting = {key for request in asked for key in (request.keys or (request.key,))}
    done = set(state.get("asked_again") or [])
    names = {
        str(item["key"]): str(item["content"].get("name", item["key"]))
        for item in live_items(sink, sink.read_artifact(state["project_id"], "persona_catalog"))
    }
    found: dict[str, ledger.Unmet] = {}
    number = 0
    for directive_id in state.get("rework_directives", []):
        directive = _directive_sink(config).read_directive(directive_id)
        if directive is None or directive["kind"] != "intent":
            continue
        number += 1
        key = f"M-{number}"
        if directive["target_node"] != "interviewer" or key not in waiting:
            continue
        missing = [names[name] for name in directive.get("ask", []) if name in names.keys() - done]
        if missing:
            found[key] = ledger.Unmet(f"{', '.join(missing)} not interviewed again")
        elif not done:
            # The analysis may still show that the interviews already hold the answer.
            found[key] = ledger.Unmet(
                "no interview question was asked for it", frozenset({"applied"})
            )
    if not done:
        for number, outcome in enumerate(state.get("checkpoint_outcomes", []), start=1):
            if outcome.get("automatic"):
                continue
            if outcome.get("option") == "reject_reinterview":
                asked_for = {f"R-{number}"}
            elif outcome.get("to_interviews"):
                asked_for = {key for key in waiting if key.startswith(f"A-{number}-")}
            else:
                continue
            for key in asked_for & waiting:
                found[key] = ledger.Unmet(
                    "no interview question was asked for it", frozenset({"applied"})
                )
    return found


def _typed_in_messages(
    state: Mapping[str, Any], config: Mapping[str, Any] | RunnableConfig
) -> list[str]:
    """What the user typed in the messages of this run, in their own words. The instruction the
    router wrote from a message is the router's words: it grants nothing in the name of the
    user."""
    typed: list[str] = []
    for directive_id in state.get("rework_directives", []):
        directive = _directive_sink(config).read_directive(directive_id)
        if directive is not None and directive["kind"] == "intent":
            typed.extend(directive.get("said", []))
    return typed


def _their_words(state: Mapping[str, Any], config: Mapping[str, Any] | RunnableConfig) -> str:
    """The messages as the user typed them, for an agent that may take something out only on
    their words; empty without a message."""
    typed = _typed_in_messages(state, config)
    if not typed:
        return ""
    return "\n".join(
        [
            "The messages of the user, as they typed them. Quote `asked_by_user` from these or "
            "from what they wrote or picked at a review:",
            *(f"- {' '.join(text.split())}" for text in typed),
        ]
    )


def _open_requests(
    state: Mapping[str, Any],
    config: Mapping[str, Any] | RunnableConfig,
    step: str | None = None,
) -> list[ledger.Request]:
    """The requests of the user that wait for an answer: those of `step`, or all of them."""
    waiting = ledger.open_requests(
        ledger.requests_of(state.get("checkpoint_outcomes", []), _messages_by_step(state, config)),
        state.get("handled_requests") or {},
    )
    return [entry for entry in waiting if step is None or entry.step == step]


def _changes(
    before: Sequence[ItemRecord], after: Sequence[ItemRecord], known: Mapping[str, Any]
) -> tuple[set[str], set[str]]:
    """What a pass changed in a document, and what stands in it after: the items by key, and by
    the ref under which the pass wrote them. An item written again with the same words and links
    did not change."""

    def said(items: Sequence[ItemRecord]) -> dict[str, str]:
        return {
            str(item["key"]): json.dumps(
                [item["content"], item["links"], _epic_of(item)], sort_keys=True
            )
            for item in items
        }

    old, new = said(before), said(after)
    changed = {key for key, words in new.items() if old.get(key) != words}
    changed |= old.keys() - new.keys()
    standing = set(new)
    refs = {str(ref): str(item["key"]) for ref, item in known.items()}
    changed |= {ref for ref, key in refs.items() if key in changed}
    standing |= {ref for ref, key in refs.items() if key in standing}
    return changed, standing


def _epic_of(item: Mapping[str, Any]) -> str:
    """The epic a backlog item sits in, empty for one that sits in none and for any other item."""
    return str(item.get("parent") or "") if item.get("kind") == "backlog_item" else ""


def _still_reported(
    sink: ArtifactSink, state: Mapping[str, Any], asked: Sequence[ledger.Request]
) -> dict[str, ledger.Unmet]:
    """The answers to points that the last check reports: saying that such a point was met
    already does not answer it."""
    reported = {str(item["key"]) for item in _issues_of_the_rework(sink, state)}
    found = {}
    for entry in asked:
        point = ledger.point_of(entry.text)
        if point is None or point[0] not in reported:
            continue
        for key in entry.keys or (entry.key,):
            found[key] = ledger.Unmet("the check still reports it", frozenset({"already_met"}))
    return found


def _answered(  # noqa: PLR0913, PLR0917 - the store, the run, the answers and what the pass did
    sink: ArtifactSink,
    state: Mapping[str, Any],
    answers: Sequence[Any],
    asked: Sequence[ledger.Request],
    outcome: tuple[set[str], set[str]],
    frame_changed: bool,
    unmet: Mapping[str, ledger.Unmet] | None = None,
    written: Mapping[str, Any] | None = None,
    earlier: Sequence[ItemRecord] | None = None,
) -> dict[str, Any]:
    """The state update of a step that answered requests of the user, empty when none waited."""
    if not asked:
        return {}
    settled = _answer_the_requests(
        sink, answers, asked, outcome, frame_changed, unmet, written, earlier
    )
    return {"handled_requests": {**(state.get("handled_requests") or {}), **settled}}


def _user_decisions(
    state: Mapping[str, Any], config: Mapping[str, Any] | RunnableConfig | None = None
) -> str:
    """Everything the user decided in this run, one line each: the answers to questions, the words
    written at a review, and what their messages asked for, as the intent router restated it.

    A number the user picked is not the author's choice, and a part the user asked to leave out is
    not missing: the validator must read these, or it sends back what the user decided. A
    directive that an agent wrote is not the user's and is not read."""
    said = _decisions_written(state)
    if config is not None:
        said.extend(_asked_in_messages(state, config))
    return "\n".join(dict.fromkeys([*state.get("earlier_decisions", []), *_as_lines(said)]))


def _decisions_written(state: Mapping[str, Any]) -> list[str]:
    """What the user wrote or picked at the checkpoints of this run."""
    return [
        str(outcome.get("feedback") or "")
        for outcome in state.get("checkpoint_outcomes", [])
        if not outcome.get("automatic")
    ]


def _as_lines(said: Sequence[str]) -> list[str]:
    """What the user said, one line for each point, each once."""
    lines: list[str] = []
    for text in said:
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line == review.ANSWERS_HEADING:
                continue
            if not line.startswith("- "):
                line = f"- {line}"
            if line not in lines:
                lines.append(line)
    return lines


# The most lines of earlier decisions a run carries: the newest ones.
EARLIER_DECISIONS = 80


def decisions_to_keep(state: Mapping[str, Any], typed: Sequence[str]) -> list[str]:
    """What the user has decided by the end of a run, for the runs that follow it: what earlier
    runs kept, what the user wrote or picked in this one, and what they typed in its messages
    (`typed`). A line said again counts where it was said last."""
    lines = [
        *state.get("earlier_decisions", []),
        *_as_lines([*_decisions_written(state), *typed]),
    ]
    latest = [
        line
        for line in list(dict.fromkeys(reversed(lines)))[::-1]
        if not review.left_to_interviewees(line)
    ]
    return latest[-EARLIER_DECISIONS:]


def _decided_earlier(state: Mapping[str, Any]) -> str:
    """The decisions of earlier runs as an agent that writes a document reads them, empty on a
    first run."""
    lines = state.get("earlier_decisions") or []
    if not lines:
        return ""
    return "\n".join(
        [
            "What the user decided or asked in earlier runs of this project, oldest first. It "
            "holds unless they have said otherwise since, and it asks for no new change by itself:",
            *lines,
        ]
    )


def _decided_elsewhere(state: Mapping[str, Any], *shown: str) -> str:
    """What the user answered to questions of this run that is not in `shown`, the decisions an
    agent already reads. An agent that asks the user is told every answer, so that it asks none
    again. What they wrote beside the answers is left out: a change they asked for belongs to the
    pass that makes it."""
    read = set(_as_lines(shown))
    answered = [text.partition(review.ANSWERS_HEADING)[2] for text in _decisions_written(state)]
    lines = [line for line in _as_lines(answered) if line not in read]
    if not lines:
        return ""
    return "\n".join(
        [
            "What the user answered at the other points of this run, oldest first. It holds unless "
            "they have said otherwise since: do not ask about it again, and it asks for no new "
            "change by itself:",
            *lines,
        ]
    )


# The checkpoints whose user answers the open issues of a validation report one by one.
REPORT_POINT_CHECKPOINTS = frozenset({"checkpoint_spec", "ask_open_issues"})


def _points_to_fix(state: Mapping[str, Any]) -> Collection[str]:
    """The issues the user chose to have fixed, on the pass that answers that choice; empty on
    every other pass, and when they only wrote general words."""
    outcomes = state.get("checkpoint_outcomes", [])
    if not outcomes or state.get("repair_fresh"):
        return ()
    latest = outcomes[-1]
    if latest["node"] not in REPORT_POINT_CHECKPOINTS:
        return ()
    return cast("list[str]", latest.get("points") or [])


def validation_directive(
    sink: ArtifactSink, state: Mapping[str, Any], categories: Collection[str] = ()
) -> str:
    """What the last validation pass found wrong, as the instruction of a rework.

    A rework that follows a failed validation has no human feedback and no directive row behind it.
    Without this the model is asked to write the document again with no word about what failed, and
    writing all of it again is what it then does.
    """
    ref = state.get("validation_report")
    if not ref:
        return ""
    chosen = _points_to_fix(state)
    issues = [
        item
        for item in _issues_to_repair(sink, state)
        if str(item["content"].get("status")) == "open"
        and (not categories or str(item["content"].get("category")) in categories)
        # What the user left empty stays as it is: they were asked which issues to fix.
        and (not chosen or str(item["key"]) in chosen)
    ]
    ordered = sorted(issues, key=_severity_rank)
    blocking = [item for item in ordered if item["content"].get("severity") != "low"]
    remarks = [item for item in ordered if item["content"].get("severity") == "low"]
    lines = [_issue_line(item) for item in blocking]
    if remarks:
        # A remark left out of the rework can come back judged higher, with no round left; the
        # rework is held to the items the issues flag, so a remark cannot grow the document.
        lines.append(
            "Remarks of low severity, after the points above: settle each with the smallest "
            "change that does it."
        )
        lines.extend(_issue_line(item) for item in remarks)
    return "\n".join(lines)


def _issues_of_the_rework(sink: ArtifactSink, state: Mapping[str, Any]) -> list[ItemRecord]:
    """The open issues of the last validation: the ones the rework that it sent back answers,
    each by its key."""
    ref = state.get("validation_report")
    if not ref:
        return []
    return [
        item
        for item in sink.read_items(str(ref["artifact_id"]))
        if str(item["content"].get("status")) == "open"
    ]


def _remarks(state: Mapping[str, Any], issues: Sequence[ItemRecord]) -> set[str]:
    """The open issues of the last report that block nothing. A run saved before the checks kept
    this holds only the remarks of low severity as such."""
    if "remarks" in state:
        return {str(key) for key in state["remarks"]}
    return {str(item["key"]) for item in issues if item["content"].get("severity") == "low"}


def _issues_to_repair(sink: ArtifactSink, state: Mapping[str, Any]) -> list[ItemRecord]:
    """The open issues a rework may act on: the ones the repair under way is aimed at, and of the
    others all but those the user left as they are, the remarks that came after the full review,
    those that have had their repairs, and the requests of the user that are not done: whether to
    insist on one is the user's to say."""
    left = state.get("left_points") or {}
    quiet = set(state.get("quiet_points") or [])
    repairs = state.get("fix_rounds") or {}
    aimed = set(state.get("targeted_points") or [])
    asked = set(state.get("request_points") or {})
    return [
        item
        for item in _issues_of_the_rework(sink, state)
        if str(item["key"]) in aimed
        or (
            str(item["key"]) not in quiet | asked
            and not rounds.capped(repairs, str(item["key"]))
            and not points.is_held(
                left, str(item["key"]), item["content"].get("title"), _flagged(item)
            )
        )
    ]


def _flagged(issue: ItemRecord) -> set[str]:
    return {
        str(target)
        for link in issue["links"]
        if link["link_type"] == "flags"
        for target in link["targets"]
    }


def _severity_rank(issue: ItemRecord) -> int:
    """Where an issue stands when the most severe go first: 0 high, 1 medium, 2 the rest."""
    return {"high": 0, "medium": 1}.get(str(issue["content"].get("severity")), 2)


def _check_the_answers(sink: ArtifactSink, draft: Any, issues: Sequence[ItemRecord]) -> None:
    """Hold a rework to the issues that sent it back.

    Each issue is answered by its key: `changed` names requirements that this pass writes again,
    `asked` a question that the review carries, `decided` the frame. An issue left unanswered and
    an answer that names no item the pass changed or no question it asks are said in the step, and
    the questions that ask a decision of an issue go first, the most severe issue first, so that
    the review, which has room for only so many, carries them."""
    if not issues:
        return
    changed = {str(entry.ref) for entry in draft.requirements} | {
        str(key) for entry in draft.requirements for key in entry.supersedes
    }
    changed |= {str(entry.requirement) for entry in getattr(draft, "withdrawn", [])}
    review_brief = getattr(draft, "review", None)
    questions = list(review_brief.questions) if review_brief is not None else []
    asked = {str(question.key) for question in questions}
    answers = {str(answer.issue): answer for answer in draft.answers}
    first: list[str] = []
    for issue in sorted(issues, key=_severity_rank):
        key = str(issue["key"])
        answer = answers.get(key)
        if answer is None:
            _report_dropped(sink, f"The rework did not answer the issue {key}.", issue=key)
            continue
        named = {str(item) for item in answer.items}
        if answer.action == "changed" and not named & changed:
            _report_dropped(
                sink,
                f"The rework says it changed what the issue {key} accuses, and it wrote none of "
                "the items it names again.",
                issue=key,
            )
        elif answer.action == "asked":
            wanted = named | ({str(answer.question)} if answer.question else set())
            if wanted & asked:
                first.extend(sorted(wanted & asked))
            else:
                _report_dropped(
                    sink,
                    f"The rework says it asks the user about the issue {key}, and its review has "
                    f"no such question (it names {', '.join(sorted(wanted)) or 'nothing'}; the "
                    f"review asks {', '.join(sorted(asked)) or 'nothing'}).",
                    issue=key,
                )
    if review_brief is not None and first:
        review_brief.questions = sorted(
            questions,
            key=lambda question: (
                first.index(str(question.key)) if str(question.key) in first else len(first)
            ),
        )


def _a_rework_of_the_validation(
    state: Mapping[str, Any], issues: Sequence[ItemRecord], document: str
) -> bool:
    """Whether this pass is the repair of `document` that a check sent back: there are issues, and
    the check asked for it. The pass that writes the answers of the user into the repaired
    document is not held to the issues: an answer may change any of it."""
    if not issues or state.get("repairing") != document:
        return False
    return bool(state.get("repair_fresh")) or not _answering(state, "ask_spec")


def _chosen_points_alone(state: Mapping[str, Any]) -> list[str]:
    """The open points the user asked to have fixed, when that is all they asked for: no words of
    their own went with them."""
    outcomes = state.get("checkpoint_outcomes", [])
    if not outcomes or state.get("repair_fresh"):
        return []
    latest = outcomes[-1]
    written = str(latest.get("feedback") or "").partition(review.ANSWERS_HEADING)[0]
    if latest["node"] not in REPORT_POINT_CHECKPOINTS or latest.get("own") or written.strip():
        return []
    return [str(key) for key in latest.get("points") or []]


def _hold_the_rework(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    draft: Any,
    current: Mapping[str, Any],
    asked: Collection[str] = (),
) -> bool:
    """The rules of a rework that fixes points: the one a failed check sent back, and the one the
    user asked for by choosing points and nothing else. It answers each point, and it writes
    again only what the points flag and what its answer to a point names as changed with it, such
    as another requirement that uses the same term. Whether this pass is a repair that a check
    sent back."""
    issues = _issues_to_repair(sink, state)
    repair = _a_rework_of_the_validation(state, issues, "specification")
    if not repair:
        chosen = set(_chosen_points_alone(state))
        issues = [item for item in issues if str(item["key"]) in chosen]
        if not issues:
            return False
    _check_the_answers(sink, draft, issues)
    keys = {str(item["key"]) for item in issues}
    named = {
        str(item)
        for answer in getattr(draft, "answers", [])
        if str(answer.issue) in keys and answer.action == "changed"
        for item in answer.items
    }
    _hold_to_the_flagged(sink, draft, issues, current, {*asked, *named})
    return repair


def _ask_only_to_fix(
    sink: ArtifactSink, draft: Any, state: Mapping[str, Any], open_keys: Collection[str]
) -> list[str]:
    """After the specification was checked, the engineer asks only what it needs to fix what is
    open: a question of an open point (`open_keys`, or the one its answer to a point asks with).
    A new subject raised now would open the review again with no end. Returns the questions left
    out as new subjects, which the review names so that the user can still raise them."""
    brief = getattr(draft, "review", None)
    if brief is None or not state.get("validation_report"):
        return []
    # What the user answered is theirs: the check says what is still missing, the review asks.
    answered = set(state.get("answered_points") or {})
    asking = [
        answer
        for answer in getattr(draft, "answers", [])
        if answer.action == "asked" and answer.question
    ]
    wanted = {str(answer.question) for answer in asking if str(answer.issue) not in answered}
    again = {str(answer.question) for answer in asking if str(answer.issue) in answered}
    kept = []
    new_subjects = []
    for question in brief.questions:
        about = str(question.issue or "")
        if about in answered or (str(question.key) in again and str(question.key) not in wanted):
            _report_dropped(
                sink,
                f'The question "{question.prompt}" asks again about a point you answered, so it '
                "was not asked.",
            )
        elif str(question.key) in wanted or about in open_keys:
            kept.append(question)
        else:
            new_subjects.append(" ".join(str(question.prompt).split()))
            # The reason comes first: a long note is cut at its end.
            _report_dropped(
                sink,
                f'Not asked, because it is about no point that is open: "{question.prompt}"',
            )
    brief.questions = kept
    return new_subjects


def _spec_review(state: REState, draft: Any, rework: bool) -> dict[str, Any]:
    """The review of the specification that the engineer wrote, marked when it is that of a
    rework the validation sent back, which has room for more questions."""
    update = _review_for(state, "checkpoint_spec", draft)
    if rework and "checkpoint_spec" in update.get("review_briefs", {}):
        update["review_briefs"]["checkpoint_spec"]["validation_rework"] = True
    return update


def _naming_the_unasked(
    state: REState, update: dict[str, Any], new_subjects: Sequence[str]
) -> dict[str, Any]:
    """`update` with the questions that were left out as new subjects kept in the review of the
    specification, also those of an earlier pass that the user has had no review to read them
    at."""
    brief = update.get("review_briefs", {}).get("checkpoint_spec")
    if brief is None:
        return update
    seen = sum(
        1
        for outcome in state.get("checkpoint_outcomes", [])
        if outcome["node"] == "checkpoint_spec" and not outcome.get("automatic")
    )
    before = (state.get("review_briefs", {}).get("checkpoint_spec") or {}).get("not_asked") or {}
    earlier = before.get("questions", []) if before.get("reviews") == seen else []
    if questions := list(dict.fromkeys([*earlier, *new_subjects])):
        brief["not_asked"] = {"questions": questions, "reviews": seen}
    return update


def _hold_to_the_flagged(
    sink: ArtifactSink,
    draft: Any,
    issues: Sequence[ItemRecord],
    current: Mapping[str, Any],
    asked: Collection[str] = (),
) -> None:
    """In the rework of a failed validation, write again only what the issues flag.

    A rework that rewrites a requirement no issue names brings problems the last pass did not
    have (run Q6: 'podcasts' added to a requirement nobody flagged, and the next pass failed on
    where podcasts come from). Such a change is not written: the requirement stays as the last
    validation judged it, and the step says so. A new requirement is written, and so is a change
    to the items that the answer to a request of the user names (`asked`)."""
    flagged = set(asked).union(*(_flagged(issue) for issue in issues))
    kept = []
    for entry in draft.requirements:
        ref = str(entry.ref)
        replaced = {str(key) for key in entry.supersedes}
        existing = current.get(ref)
        content = entry.model_dump(
            mode="json", exclude={"ref", "supersedes", "derived_from", "depends_on"}
        )
        if existing is not None and ref not in flagged and existing.get("content") != content:
            _report_dropped(
                sink,
                f"The rework changed {ref}, which no issue flags; the change was not written.",
                item=ref,
            )
            continue
        if replaced and not replaced & flagged and ref not in flagged:
            _report_dropped(
                sink,
                f"The rework replaced {', '.join(sorted(replaced))}, which no issue flags; the "
                "replacement was not written.",
                items=sorted(replaced),
            )
            continue
        kept.append(entry)
    draft.requirements = kept


def _issue_line(item: ItemRecord) -> str:
    """One issue as the rework reads it: what is wrong, where, with the words it accuses, and the
    fix the validator suggested. A rework handed only the description had to guess the item."""
    content = item["content"]
    where = [
        f'{target} ("{link["quotes"][target]}")' if link["quotes"].get(target) else str(target)
        for link in item["links"]
        if link["link_type"] == "flags"
        for target in link["targets"]
    ]
    line = (
        f"- {item['key']} [{content.get('category')}, {content.get('severity')}] "
        f"{content.get('title')}: {content.get('description')}"
    )
    if where:
        line += f" In: {', '.join(where)}."
    if content.get("suggestion"):
        line += f" Suggested fix: {content.get('suggestion')}"
    return line


def _instruction(*parts: str) -> str:
    """The parts that are not empty, one after the other, each said once: a part that one before
    it already holds is left out."""
    kept: list[str] = []
    for part in parts:
        if part and not any(part in said for said in kept):
            kept.append(part)
    return "\n\n".join(kept)


def _tell_user(sink: ArtifactSink, output: Any) -> None:
    """What the node tells the user: its notes while it worked, then its report as a message."""
    sink.add_notes([note.model_dump() for note in output.notes])
    sink.add_report(output.report)


def _sink(config: Mapping[str, Any] | RunnableConfig | None) -> ArtifactSink:
    sink = _configurable(config).get("artifact_sink")
    if sink is None:
        msg = "the run config must provide an artifact_sink"
        raise RuntimeError(msg)
    return sink  # type: ignore[no-any-return]


def _directive_sink(config: Mapping[str, Any] | RunnableConfig | None) -> DirectiveSink:
    sink = _configurable(config).get("directive_sink")
    if sink is None:
        msg = "the run config must provide a directive_sink"
        raise RuntimeError(msg)
    return sink  # type: ignore[no-any-return]


def _run_id(config: Mapping[str, Any] | RunnableConfig | None) -> str:
    return str(_configurable(config).get("run_id", ""))


def _run_config(state: REState) -> RunConfig:
    return RunConfig.model_validate(state["run_config"])


def _language(run_config: RunConfig) -> str:
    return "English" if run_config.output_language == "en" else "Vietnamese"


def _reply_tail(exc: Exception) -> str:
    """The last characters of a reply that was cut at the length limit, '' for other errors."""
    try:
        message = exc.completion.choices[0].message  # type: ignore[attr-defined]
        calls = message.tool_calls or []
        text = calls[0].function.arguments if calls else (message.content or "")
    except (AttributeError, IndexError, TypeError):
        return ""
    return f"{len(text)} chars, ends: {text[-300:]!r}"


def _invoke[T: BaseModel](
    role: str,
    config: Mapping[str, Any] | RunnableConfig | None,
    schema: type[T],
    prompt_values: Mapping[str, str],
) -> T:
    """Assemble the role's prompt, ask its model, and parse the structured output.

    The prompt version comes from the workflow definition's `agent_roles`
    entry of the role, so one role can move to a new prompt (the persona
    generator's v2) while every other role keeps the version it shipped.
    """
    roles = definition_agent_roles()
    entry = roles.get(role)
    if entry is None:
        msg = f"role '{role}' has no agent_roles entry in the workflow definition"
        raise ValueError(msg)
    prompt = prompt_loader.load_cached(PROMPTS_PACKAGE, role, int(entry["prompt_version"]))
    messages = prompt_loader.assemble_prompt(prompt, prompt_values)
    model: BaseChatModel = get_chat_model(role, config)
    gate = cast("LlmGate | None", _configurable(config).get("llm_gate"))
    model_id = resolve_model_id(role, cast("Mapping[str, Any]", config))
    # A streamed generation can degenerate (a repetition loop that ends in a
    # truncated, unparseable tool call — seen as 386KB of junk on the real
    # gateway 2026-10-27). One fresh attempt is almost always clean, so a bad
    # parse retries instead of failing the whole run.
    last_error: Exception | None = None
    for attempt in range(_LLM_PARSE_ATTEMPTS):
        if gate is not None:
            gate.before_call(role)
        handler = UsageHandler(
            on_text=None if gate is None else (lambda text: gate.record_text(role, text))
        )
        started = time.monotonic()
        try:
            answer = model.with_structured_output(schema).invoke(
                messages, config={"callbacks": [handler]}
            )
            if not isinstance(answer, schema):
                msg = f"{role} returned {type(answer).__name__}, expected {schema.__name__}"
                raise TypeError(msg)
            return answer
        except Exception as exc:
            last_error = exc
            if attempt < _LLM_PARSE_ATTEMPTS - 1:
                logger.warning(
                    "llm retry",
                    role=role,
                    attempt=attempt + 1,
                    error=f"{type(exc).__name__}: {str(exc)[:200]}",
                    reply_tail=_reply_tail(exc),
                )
        finally:
            # A call that failed was paid for as well: its tokens count.
            if gate is not None:
                elapsed = int((time.monotonic() - started) * 1000)
                gate.record_call(role, model_id, handler.usage(model_id, elapsed))
    if last_error is None:  # unreachable: the loop always ran at least once
        msg = f"{role} produced no answer"
        raise RuntimeError(msg)
    raise last_error


def _chat_turn(
    role: str,
    config: Mapping[str, Any] | RunnableConfig | None,
    model: Any,
    messages: list[BaseMessage],
) -> AIMessage:
    """One turn of a conversation with a model that has tools, counted like any other call. A turn
    stopped because the model ran into a loop is asked again."""
    gate = cast("LlmGate | None", _configurable(config).get("llm_gate"))
    model_id = resolve_model_id(role, cast("Mapping[str, Any]", config))
    last_error: RunawayReplyError | None = None
    for attempt in range(_LLM_PARSE_ATTEMPTS):
        if gate is not None:
            gate.before_call(role)
        handler = UsageHandler(
            on_text=None if gate is None else (lambda text: gate.record_text(role, text))
        )
        started = time.monotonic()
        try:
            return cast("AIMessage", model.invoke(messages, config={"callbacks": [handler]}))
        except RunawayReplyError as exc:
            last_error = exc
            logger.warning("llm retry", role=role, attempt=attempt + 1, error=str(exc))
        finally:
            if gate is not None:
                elapsed = int((time.monotonic() - started) * 1000)
                gate.record_call(role, model_id, handler.usage(model_id, elapsed))
    if last_error is None:  # unreachable: the loop always ran at least once
        msg = f"{role} produced no answer"
        raise RuntimeError(msg)
    raise last_error


# ---------------------------------------------------------------------------
# The safe_node wrapper (kept from the prototype)


def _agent_role_of_node(name: str) -> str | None:
    """The agent role of a node by the name of its function (`analyst_node`, or the node id)."""
    node = definition_nodes().get(name.removesuffix("_node"))
    role = None if node is None else node.get("agent_role")
    return None if role is None else str(role)


def safe_node(fn: NodeFn) -> NodeFn:
    """Turn any node failure into an error update instead of a crash.

    Any exception becomes `error` + `status: failed`, so the conditional
    edges drain the run to the graph exit. LangGraph control flow (a
    checkpoint's `interrupt`) is re-raised untouched.
    """

    @wraps(fn)
    def wrapper(state: REState, config: RunnableConfig | None = None) -> dict[str, Any]:
        sink = _configurable(config).get("artifact_sink")
        if sink is not None:
            sink.begin_node(_agent_role_of_node(fn.__name__))
        try:
            return fn(state, config or {})
        except Exception as exc:
            return {
                "error": {
                    "code": exc.code if isinstance(exc, RunLimitError) else "node_failed",
                    "message": f"{fn.__name__}: {exc}",
                    # The stage of the node that failed, not the one the state was left at by the
                    # node before it (an analyst that fails is not a failed interview).
                    "stage": str(
                        definition_nodes().get(fn.__name__.removesuffix("_node"), {}).get("stage")
                        or state.get("current_stage", "")
                    ),
                },
                "status": "failed",
            }

    return wrapper


def _plan_term(value: str) -> str:
    """A plan term as compared: trimmed and without sentence punctuation.

    Real plans type their stakeholder types as short sentences ("…staff."),
    and models copy them with or without the trailing period — the term is
    the words, the punctuation is not.
    """
    return value.strip().strip(".,;:").casefold()


_WORD_MIN = 4
_PARAPHRASE_THRESHOLD = 0.7


def _content_words(text: str) -> frozenset[str]:
    """The content words of a plan term: 4+ letters, simple plural stemming."""
    return frozenset(
        (w if len(w) <= _WORD_MIN else w.removesuffix("s"))
        for w in text.replace(".", " ")
        .replace(",", " ")
        .replace("(", " ")
        .replace(")", " ")
        .split()
        if len(w) >= _WORD_MIN
    )


def match_plan_value(value: str, allowed: Sequence[str]) -> str | None:
    """The plan term `value` stands for, verbatim; None when it matches none.

    The controlled vocabulary of the plan is the one the artifacts must
    reuse. Five matching tiers, from strict to tolerant:

    1. Verbatim — the value is exactly a plan term.
    2. Casefold + punctuation — the same words, different case or period.
    3. Decoration — the plan term appears inside the value's wording.
    4. Shortening — the value is inside a plan term, keeping at least
       half its words (a dropped parenthetical or trailing clause).
    5. Paraphrase — the value and the plan term share at least 70% of
       their content words (with simple plural stemming). A model may
       reorder or drop words while keeping the topic's meaning.

    A value matching none of these stays None so the caller can reject it
    honestly. Sentence punctuation around either side never decides the
    match.
    """
    if value in allowed:
        return value
    lowered = _plan_term(value)
    candidates = [(term, _plan_term(term)) for term in allowed]
    for original, candidate in candidates:
        if candidate == lowered:
            return original
    best_pair = max(
        ((original, candidate) for original, candidate in candidates if candidate),
        key=lambda pair: len(pair[1]),
        default=("", ""),
    )
    best_term, best_candidate = best_pair
    if best_candidate and best_candidate in lowered:
        return best_term
    containing = [
        (original, candidate)
        for original, candidate in candidates
        if lowered
        and candidate
        and lowered in candidate
        and len(lowered.split()) * 2 >= len(candidate.split())
    ]
    if containing:
        return max(containing, key=lambda pair: len(pair[1]))[0]
    # Paraphrase: word overlap with simple stemming — the model reworded
    # the term but kept most of its content words.
    if lowered:
        value_words = _content_words(lowered)
        best_overlap, best_original = 0.0, None
        for original, candidate in candidates:
            if not candidate:
                continue
            term_words = _content_words(candidate)
            if not term_words:
                continue
            overlap = len(value_words & term_words) / len(term_words)
            if overlap > best_overlap:
                best_overlap = overlap
                best_original = original
        if best_original is not None and best_overlap >= _PARAPHRASE_THRESHOLD:
            return best_original
    return None


# ---------------------------------------------------------------------------
# Shared helpers: known items, links, superseding


def _known_of(sink: ArtifactSink, state: REState) -> Known:
    """Every persona and interview message by key, for link resolution."""
    known: Known = {}
    for ref in state["personas"]:
        persona = sink.read_item(ref["item_id"])
        known[persona["key"]] = {
            "item_id": persona["item_id"],
            "kind": persona["kind"],
            "key": persona["key"],
            "version": persona["version"],
        }
        record = sink.read_artifact(
            state["project_id"], "interview_transcript", subject_id=persona["item_id"]
        )
        if record is None:
            continue
        for message in sink.read_items(record["artifact_id"]):
            known[message["key"]] = {
                "item_id": message["item_id"],
                "kind": message["kind"],
                "key": message["key"],
                "version": message["version"],
            }
    return known


def _key_of(reference: LinkRef | MessageLink) -> str:
    """The key (or ref) an agent named in a link, whether it gave a key or an object."""
    if isinstance(reference, str):
        return reference
    return reference.message if isinstance(reference, MessageLink) else reference.item


def _quotes_of(reference: LinkRef | MessageLink) -> tuple[str | None, str | None]:
    """The words a link is about, on the source and on the target; none for a bare key."""
    if isinstance(reference, str):
        return None, None
    if isinstance(reference, MessageLink):
        return None, reference.target_quote
    return reference.source_quote, reference.target_quote


def _quote_holds(sink: ArtifactSink, side: str, quote: str, link_type: str, item_id: str) -> bool:
    item = sink.read_item(item_id)
    return not domain_rules.check_quote(
        side,
        quote,
        link_type=link_type,
        link_type_definition=get_link_types()[link_type],
        kind=item["kind"],
        content=item["content"],
    )


def _sided_quotes(
    sink: ArtifactSink,
    link_type: str,
    source_id: str,
    target_id: str,
    quotes: tuple[str | None, str | None],
) -> tuple[str | None, str | None]:
    """The quotes of a link on the side whose item holds the words.

    Models put the words of one end on the other: a validator's flag quotes the flagged item in the
    place of the issue, an analyst quotes the raw requirement as its own words. Words that are not
    in the item of their side but are, word for word, in the item of the other side, whose own
    quote is empty, are moved there; the rules still check them on that side. Nothing is made up:
    a quote that holds on neither side is left for the rules to drop. The same words given on both
    sides are one quote, kept on the side that holds them; the other copy says nothing more."""
    source_quote, target_quote = quotes
    sides = get_link_types()[link_type].get("quotes", {})
    if source_quote and source_quote == target_quote:
        on_source = bool(sides.get("source")) and _quote_holds(
            sink, "source", source_quote, link_type, source_id
        )
        on_target = bool(sides.get("target")) and _quote_holds(
            sink, "target", target_quote, link_type, target_id
        )
        if on_target and not on_source:
            return None, target_quote
        if on_source and not on_target:
            return source_quote, None
    if (
        source_quote
        and not target_quote
        and sides.get("target")
        and not (
            sides.get("source") and _quote_holds(sink, "source", source_quote, link_type, source_id)
        )
        and _quote_holds(sink, "target", source_quote, link_type, target_id)
    ):
        return None, source_quote
    if (
        target_quote
        and not source_quote
        and sides.get("source")
        and not _quote_holds(sink, "target", target_quote, link_type, target_id)
        and _quote_holds(sink, "source", target_quote, link_type, source_id)
    ):
        return target_quote, None
    return source_quote, target_quote


def _report_dropped(sink: ArtifactSink, text: str, **fields: object) -> None:
    """Tell the run log, and the user, that part of an agent's output was not kept.

    A link or a quote that does not hold is dropped instead of failing the step: the rest of the
    output is still good, and the reader sees what was left out instead of a run that stopped."""
    logger.warning("agent output dropped", note=text, **fields)
    sink.add_notes([{"kind": "finding", "text": text}])


def _held_quote(
    sink: ArtifactSink,
    side: str,
    quote: str | None,
    *,
    link_type: str,
    item_id: str,
) -> str | None:
    """The quote when the quote rules accept it; None, reported, when they do not.

    A quote must be copied word for word from a text field of the item it quotes. A quote that
    drifted, or that copies the words of another item (an analyzed requirement that quotes the
    interview instead of the raw requirement it is derived from), says less than it appears to, so
    it is not kept. The link itself is kept: it is the trace, and the quote only narrows it.
    """
    if quote is None:
        return None
    item = sink.read_item(item_id)
    violations = domain_rules.check_quote(
        side,
        quote,
        link_type=link_type,
        link_type_definition=get_link_types()[link_type],
        kind=item["kind"],
        content=item["content"],
    )
    if not violations:
        return quote
    _report_dropped(
        sink,
        f"A {link_type} link to {item['key']} is kept without its {side} quote, "
        f'because the words were not found in {item["key"]}: "{quote[:80]}".',
        link_type=link_type,
        side=side,
        item=str(item["key"]),
        violation=violations[0].message,
    )
    return None


def _add_link(sink: ArtifactSink, **link: Any) -> bool:
    """Write a link an agent asked for, or leave it out and say so when it breaks a rule of the
    definition, such as a loop of dependencies: one link is not worth the work of the step."""
    try:
        sink.add_link(**link)
    except IntegrityError as exc:
        source, target = (sink.read_item(link[end])["key"] for end in ("source_id", "target_id"))
        rules = ", ".join(sorted({violation.rule for violation in exc.violations}))
        _report_dropped(
            sink,
            f"The {link['link_type']} link from {source} to {target} was left out ({rules}).",
        )
        return False
    return True


def _link_dependencies(
    sink: ArtifactSink, drafts: Sequence[Any], written: Sequence[Mapping[str, Any]], known: Known
) -> None:
    """What each item just written depends on, as it is written now. What an agent linked when it
    wrote the item before goes first, all of it: kept, it showed dependencies the item no longer
    has, and closed a loop with one that turned around."""
    for item in written:
        sink.drop_agent_links(source_id=str(item["item_id"]), link_type="depends_on")
    for draft, item in zip(drafts, written, strict=True):
        _link_each(sink, str(item["item_id"]), "depends_on", known, draft.depends_on)


def _link_each(
    sink: ArtifactSink,
    source_id: str,
    link_type: str,
    known: Known,
    references: Sequence[LinkRef | MessageLink],
) -> None:
    """One link of `link_type` per referenced key, with the words it quotes. A key the step does
    not know is dropped and reported, and so is a quote that does not hold."""
    for reference in references:
        key = _key_of(reference)
        target = known.get(key)
        if target is None:
            _report_dropped(
                sink,
                f"A {link_type} link to {key} was left out: no item has that key.",
                link_type=link_type,
                key=key,
            )
            continue
        if str(target["item_id"]) == str(source_id):
            _report_dropped(
                sink,
                f"A {link_type} link from {key} to itself was left out.",
                link_type=link_type,
                key=key,
            )
            continue
        source_quote, target_quote = _sided_quotes(
            sink, link_type, source_id, str(target["item_id"]), _quotes_of(reference)
        )
        _add_link(
            sink,
            source_id=source_id,
            target_id=target["item_id"],
            link_type=link_type,
            source_quote=_held_quote(
                sink, "source", source_quote, link_type=link_type, item_id=source_id
            ),
            target_quote=_held_quote(
                sink, "target", target_quote, link_type=link_type, item_id=target["item_id"]
            ),
        )


def _answer_to(sink: ArtifactSink, known: Known, key: str) -> str:
    """The key of the answer to `key` when `key` names a question, else `key` itself.

    A question holds nothing that the person said, so it is evidence of nothing."""
    persona, _, position = key.rpartition("#")
    reply = f"{persona}#{int(position) + 1}" if position.isdigit() else ""
    if key not in known or reply not in known:
        return key
    speakers = [
        sink.read_item(known[name]["item_id"])["content"]["speaker"] for name in (key, reply)
    ]
    return reply if speakers[0] == INTERVIEWER_KEY != speakers[1] else key


def _evidence_links(
    sink: ArtifactSink,
    source_id: str,
    known: Known,
    evidence: list[Any],
) -> None:
    """One `evidenced_by` link per answer, with the words of the answer that it quotes."""
    seen: set[str] = set()
    for entry in evidence:
        message = _answer_to(sink, known, entry.message)
        if message in seen:
            continue
        seen.add(message)
        link = entry.as_link().model_copy(update={"message": message})
        _link_each(sink, source_id, "evidenced_by", known, [link])


def _keep_what_is_built_on(
    sink: ArtifactSink, drafts: Sequence[Any], current: Mapping[str, Any]
) -> None:
    """An item cannot replace one that it says it depends on: it builds on that one, which then
    has to stay. Such a replacement is not made, so that nothing the older item says is lost, and
    the step says so; the next check judges the two side by side."""
    for draft in drafts:
        built_on = {_key_of(reference) for reference in draft.depends_on}
        kept = []
        for key in draft.supersedes:
            if key in built_on and key in current and key != str(draft.ref):
                title = _title_for_a_note(current[key], key)
                _report_dropped(
                    sink,
                    f"Kept {title}: the answer both replaced it and made the new item depend "
                    "on it.",
                    item=key,
                )
                continue
            kept.append(key)
        draft.supersedes = kept


def _supersede_each(
    sink: ArtifactSink,
    current: Known,
    source_id: str,
    supersedes: list[str],
) -> None:
    """Link a new item to what it replaces and mark the old ones superseded.

    A key that is not in the artifact is left alone: it is a requirement that was already replaced
    (and so no longer read) or one the model named from nowhere, and neither is worth failing a run
    that is otherwise writing what it was asked for. The same holds for a key of another kind of
    item, which the definition lets nothing replace.
    """
    for key in supersedes:
        replaced = current.get(key)
        if replaced is None:
            logger.warning("supersedes a key that is not in the artifact", key=key)
            continue
        if str(replaced["item_id"]) == str(source_id):
            # A draft that keeps the key of the item it says it replaces was written as a new
            # version of that item: it replaces nothing, and an item cannot replace itself.
            logger.warning("supersedes its own key; written as a new version instead", key=key)
            continue
        source = sink.read_item(source_id)
        if str(source["kind"]) != str(replaced["kind"]):
            _report_dropped(
                sink,
                f"{source['key']} cannot replace {replaced['key']}, an item of another kind; "
                "both are kept.",
            )
            continue
        if _add_link(
            sink, source_id=source_id, target_id=replaced["item_id"], link_type="supersedes"
        ):
            sink.mark_item_superseded(replaced["item_id"])


def _directive_for(
    state: REState,
    config: Mapping[str, Any] | None,
    checkpoint: str,
    steps: Collection[str],
) -> str:
    """The instruction of a stage that is sent to work again, empty on a first pass, oldest
    first: what the messages of the user in this run asked of one of `steps`, as the intent router
    restated it, the newest directive when it is a rework of one of them, and what the user wrote
    at the latest review of `checkpoint`.

    Only what is sent to these steps is read: a step told to do the work of another one refuses
    its own. Every message stays in: a second one that arrives before the first is worked on does
    not take its place, and a later rework does not undo it. Only the latest review is read; an
    older one used to be read in the place of what the user asked after it."""
    said: list[str] = []
    directives = state["rework_directives"]
    for index, directive_id in enumerate(directives):
        directive = _directive_sink(config).read_directive(directive_id)
        if directive is None or directive["target_node"] not in steps:
            continue
        if directive["kind"] == "intent" or index == len(directives) - 1:
            said.append(str(directive["instruction"]))
    reviewed = next(
        (
            outcome
            for outcome in reversed(state["checkpoint_outcomes"])
            if outcome["node"] == checkpoint
        ),
        None,
    )
    return _instruction(*said, "" if reviewed is None else str(reviewed["feedback"]))


# The steps whose directives the interviewer and the analyst read: the interviews and the
# analysis of them are one stage.
ANALYSIS_STEPS = frozenset({"interviewer", "analyst", "rework_elicitation"})


# ---------------------------------------------------------------------------
# The elicitation nodes


@safe_node
def planner_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Plan the elicitation, in one or two rounds.

    A round first asks whether what the planner knows (the idea, what the user asked to change
    and the plan that exists) leaves open something that would change the plan. With questions,
    the round ends there: the checkpoint asks them and the planner comes back, with the answers
    as a part of the idea, to write the plan. With none, or when that checkpoint is off, the plan
    is written at once."""
    cfg = _run_config(state)
    sink = _sink(config or {})
    context = _planner_context(state, config, sink)
    if _may_ask(state, cfg):
        asked: PlannerQuestionsOutput = _invoke(
            "planner",
            config or {},
            PlannerQuestionsOutput,
            {**context, "task": PLANNER_CLARIFY_TASK},
        )
        fixed = _scale_questions(state, cfg, asked.scale)
        if fixed and not asked.questions:
            # The planner asked nothing of its own, and a question follows all the same.
            asked = asked.model_copy(update={"report": scale.ask_text(str(cfg.output_language))})
        _tell_user(sink, asked)
        if asked.questions or fixed:
            return {
                "review_briefs": _plan_brief(state, asked.questions, fixed),
                "current_stage": "planning",
            }
    asked_of_the_user = _open_requests(state, config or {}, "planner")
    before = sink.read_artifact(state["project_id"], "elicitation_plan")
    plan: PlannerOutput = _invoke(
        "planner",
        config or {},
        PlannerOutput,
        {
            **context,
            "directive": _instruction(
                _decided_earlier(state),
                context["directive"],
                ledger.listing(asked_of_the_user),
            ),
            "task": PLANNER_PLAN_TASK,
        },
    )
    content = plan.model_dump(mode="json", exclude={"report", "notes", "summary", "requests"})
    frame_changed = before is None or before["content"] != content
    created = _write_the_document(
        sink,
        str(state["project_id"]),
        "elicitation_plan",
        title="Interview plan",
        content=content,
        summary=plan.summary,
    )
    _tell_user(sink, plan)
    # Nothing waits to be asked any more: a later planning round must not ask what is settled.
    return {
        **_answered(sink, state, plan.requests, asked_of_the_user, (set(), set()), frame_changed),
        "elicitation_plan": dict(created),
        "review_briefs": _plan_brief(state, []),
        "current_stage": "planning",
    }


PLANNER_CLARIFY_TASK = (
    "Do not write the plan yet. Read the idea and decide whether it leaves open something that "
    "would change the plan, the research or the interviews. Return the questions for the user, "
    "or none, in the output format."
)
PLANNER_PLAN_TASK = (
    "Plan the elicitation for the product above. If the idea includes clarifications from the "
    "user, they are settled: write the plan from the idea and from them. If there is a directive "
    "and a current plan, make the plan again as the directive says. Return the elicitation plan "
    "in the output format."
)


def _planner_context(
    state: REState, config: RunnableConfig | None, sink: ArtifactSink
) -> dict[str, str]:
    """What the planner reads in every round: the idea, what the user asked to change when the
    plan is made again, and the plan that exists."""
    record = sink.read_artifact(state["project_id"], "elicitation_plan")
    return {
        "output_language": _language(_run_config(state)),
        "intent": state["initial_intent"],
        "directive": _directive_for(state, config, "checkpoint_plan", {"planner"}),
        "current_plan": "(none yet)"
        if record is None
        else json.dumps(record["content"], ensure_ascii=False),
    }


def _may_ask(state: REState, cfg: Any) -> bool:
    """Whether this planning round starts by asking: the plan checkpoint is on and the user has
    not answered it in this run. The planner itself decides whether it has a question."""
    answered = any(
        outcome["node"] == "checkpoint_plan" for outcome in state.get("checkpoint_outcomes", [])
    )
    return _pauses_at("checkpoint_plan", cfg.review_checkpoints) and not answered


def _scale_questions(state: REState, cfg: Any, proposal: Any) -> list[dict[str, Any]]:
    """The question about the number of interviewees and documents, when the planner proposes
    them and nobody has set them: not the user in the settings, and not an earlier answer."""
    if proposal is None or state.get("research_scale") or state.get("scale_in_settings"):
        return []
    return [scale.question(proposal, cfg.parameters.max_turns, str(cfg.output_language))]


def _wanted(state: Mapping[str, Any], cfg: Any, name: str) -> int:
    """How many interviewees (`personas`) or documents (`sources`) the run makes: what the user
    confirmed for the project, else the number of the settings."""
    confirmed = (state.get("research_scale") or {}).get(name)
    return int(confirmed or getattr(cfg.parameters, scale.PARAMETERS[name]))


def _plan_brief(
    state: REState, questions: Sequence[BaseModel], fixed: Sequence[dict[str, Any]] = ()
) -> dict[str, Any]:
    """The review briefs with the questions that the plan checkpoint asks, replacing any left by
    an earlier round."""
    brief: dict[str, Any] = {"questions": [q.model_dump(mode="json") for q in questions]}
    if fixed:
        brief["fixed_questions"] = list(fixed)
    return {**state.get("review_briefs", {}), "checkpoint_plan": brief}


def _plan_terms(
    sink: ArtifactSink,
    state: REState,
) -> tuple[dict[str, Any] | None, list[str], list[str]]:
    """The plan record with its topics and stakeholder types, if the plan exists."""
    plan_record = sink.read_artifact(state["project_id"], "elicitation_plan")
    if plan_record is None:
        return None, [], []
    plan_content = cast("dict[str, list[str]]", plan_record["content"])
    return (
        dict(plan_record),
        [str(topic) for topic in plan_content.get("topics", [])],
        [str(name) for name in plan_content.get("stakeholder_types", [])],
    )


def _stop_prior_failure(state: REState) -> bool:
    """True when a node earlier in the plain-edge chain already failed.

    The research stage sits on plain edges (`planner → checkpoint_plan →
    corpus_builder → stakeholder_miner → persona_generator → ask_personas`), and
    conditional routing reads `status` only at routing points — so without
    this guard, a failed node's plain successors still execute and their
    own surface error would overwrite the root cause's.
    """
    return bool(state.get("status") == "failed")


@dataclass(frozen=True)
class _Research:
    """What each search for the corpus of one run works from."""

    state: REState
    config: RunnableConfig | None
    search: Callable[..., list[dict[str, Any]]]
    plan_json: str
    uploaded: Sequence[dict[str, Any]]


def _search_for_corpus(research: _Research, target: int, turned_down: str) -> list[dict[str, Any]]:
    """The pages that the corpus builder finds by searching on its own, for the plan."""
    config = research.config
    model = get_chat_model("corpus_builder", config or {}).bind_tools([corpus_search.SearchWeb])
    sink = _sink(config or {})
    return corpus_search.run_search_loop(
        lambda messages: _chat_turn("corpus_builder", config, model, messages),
        research.search,
        corpus_search.task_messages(
            str(research.state["initial_intent"]), research.plan_json, target, turned_down
        ),
        on_search=lambda note: sink.add_notes([note]),
    )


# How much of each hit the curation step reads: enough to judge whether stakeholders speak in it.
CURATION_PREVIEW_CHARS = 1200


def _readable_first(
    sink: ArtifactSink, found: list[dict[str, Any]], wanted: int
) -> list[dict[str, Any]]:
    """The hits the curation may choose from: those with a text to mine, when there are enough of
    them for the corpus; otherwise every hit, so that a thin search still gives a corpus."""
    readable = [hit for hit in found if corpus_search.can_be_read(hit)]
    if len(readable) < max(1, wanted) or len(readable) == len(found):
        return found
    _report_dropped(
        sink,
        f"{len(found) - len(readable)} search result(s) held only a snippet (the site did not let "
        "the search read the page) and were left out of the choice of documents.",
        kept=len(readable),
    )
    return readable


def _search_and_choose(
    research: _Research, *, turned_down: str = "", seen: Collection[str] = ()
) -> tuple[CorpusBuilderOutput, list[dict[str, Any]]]:
    """One search for the plan and the choice of documents from it, with the hits it chose from.
    `seen` are the pages of an earlier search, which were judged then."""
    state, config = research.state, research.config
    cfg = _run_config(state)
    sink = _sink(config or {})
    wanted = _wanted(state, cfg, "sources")
    found = _search_for_corpus(research, wanted, turned_down)
    if not found:
        # The agent searched for nothing (a model that never calls the tool): fall back to the
        # queries that the plan itself suggests, so that a run still has documents to choose from.
        _record, topics, stakeholder_types = _plan_terms(sink, state)
        found = research.search(
            research_queries(topics, stakeholder_types, state["initial_intent"])
        )
    found = [hit for hit in found if str(hit.get("url", "")) not in seen]
    found = _readable_first(sink, found, wanted - len(research.uploaded))
    hits = [*research.uploaded, *found]
    known_urls = {str(hit.get("url", "")) for hit in hits}
    # The curation step reads a preview of every hit, so that eighty pages fit one prompt.
    hits_lines = (
        "\n".join(
            json.dumps(
                {**hit, "text": str(hit.get("text", "") or "")[:CURATION_PREVIEW_CHARS]},
                ensure_ascii=False,
            )
            for hit in hits
        )
        or "(no hits)"
    )
    draft: CorpusBuilderOutput = _invoke(
        "corpus_builder",
        config or {},
        CorpusBuilderOutput,
        {
            "output_language": _language(cfg),
            "intent": state["initial_intent"],
            "plan": research.plan_json,
            "target_sources_num": str(wanted),
            "search_results": hits_lines,
        },
    )
    outside = [source.url for source in draft.sources if source.url not in known_urls]
    if outside:
        # A document that no search returned and no member uploaded is never kept: it is dropped
        # and reported, and the real ones the model chose stay.
        draft.sources = [source for source in draft.sources if source.url in known_urls]
        _report_dropped(
            sink,
            f"{len(outside)} document(s) that no search returned were left out of the corpus.",
            urls=outside,
        )
    return draft, hits


def _uploaded_source(hit: Mapping[str, Any], index: int) -> NewSource:
    """A document of the user as a source of the corpus, as it was uploaded."""
    text = str(hit.get("text", "") or "")
    return NewSource(
        ref=f"SRC-{index:03d}",
        title=str(hit.get("title", "") or f"Source {index}"),
        url=str(hit.get("url", "")),
        publisher=str(hit.get("publisher", "") or "upload"),
        source_type="other",
        year=str(hit.get("year", "") or ""),
        excerpt=text[:400],
        text=text,
        relevance_reason="Uploaded to the project.",
        origin="upload",
    )


def _with_every_upload(
    chosen: Sequence[NewSource], uploaded: Sequence[Mapping[str, Any]]
) -> list[NewSource]:
    """The chosen sources, led by every document of the user that the choice left out: what the
    user put in the project is read whatever the curation made of the search."""
    kept = {source.url for source in chosen}
    left_out = [
        NewSource(
            ref=f"UPLOAD-{number:03d}",
            title=str(hit.get("title", "") or f"Document {number}"),
            url=str(hit.get("url", "")),
            publisher=str(hit.get("publisher", "") or "upload"),
            source_type="other",
            year=str(hit.get("year", "") or ""),
            excerpt=str(hit.get("text", "") or "")[:SOURCE_EXCERPT_LENGTH],
            text=str(hit.get("text", "") or ""),
            relevance_reason="Uploaded to the project.",
            origin="upload",
        )
        for number, hit in enumerate(uploaded, 1)
        if str(hit.get("url", "")) not in kept
    ]
    return [*left_out, *chosen]


@safe_node
def corpus_builder_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """The corpus step (MAJ-EVAL): search the world, keep what carries voices.

    The queries are built in node code from the plan's topics and stakeholder
    types — no LLM round trip — and the injected search tool runs them; the
    one structured call curates the hits into source documents. Anything the
    model invents beyond the hits is refused by the prompt contract, and the
    honest-mode check below keeps only hits the tool actually returned.
    """
    if _stop_prior_failure(state):
        return {}
    cfg = _run_config(state)
    sink = _sink(config or {})
    if state.get("research_scale"):
        text = scale.chosen_text(
            _wanted(state, cfg, "personas"),
            _wanted(state, cfg, "sources"),
            str(cfg.output_language),
        )
        sink.add_notes([{"kind": "finding", "text": text}])
    plan_record = _plan_terms(sink, state)[0]

    search = research_search_of(config or {})
    documents_tool = _configurable(config).get("project_documents")
    uploaded = documents_tool(str(state["project_id"])) if documents_tool is not None else []
    plan_json = (
        json.dumps(plan_record["content"], ensure_ascii=False)
        if plan_record is not None
        else "(no plan; cover the intent's obvious stakeholder types)"
    )
    research = _Research(state, config, search, plan_json, uploaded)
    draft, hits = _search_and_choose(research)
    if not draft.sources and not uploaded:
        # The agent searches again, told why nothing was kept: one search may have gone only
        # where no page can be read, or after the wrong people.
        sink.add_notes(
            [
                {
                    "kind": "finding",
                    "text": "No page of the search was kept, so the research searches once more.",
                }
            ]
        )
        draft, hits = _search_and_choose(
            research, turned_down=draft.report, seen={str(hit.get("url", "")) for hit in hits}
        )

    if not draft.sources and uploaded:
        # What the user put in the project is read whatever the curation made of the search.
        draft.sources = [_uploaded_source(hit, index) for index, hit in enumerate(uploaded, 1)]
        _report_dropped(
            sink,
            "No search result was kept, so the research reads your uploaded documents only.",
            kept=len(uploaded),
        )
    draft.sources = _with_every_upload(draft.sources, uploaded)
    if not draft.sources:
        # A page the curation turned down is not read instead: a step that mined pages about
        # something else once built a corpus of them, and the run failed two steps later, where
        # running that step again could not help.
        msg = (
            "research found no document about the people of this product among "
            f"{len(hits)} search result(s). Run this step again to search anew, or upload "
            f"documents to the project. The research said: {draft.report}"
        )
        raise ValueError(msg)

    earlier = sink.read_artifact(state["project_id"], "research_corpus")
    # A new research replaces what the last one found; what the user put in the corpus stays.
    for old in live_items(sink, earlier):
        if not old.get("by_user"):
            sink.mark_item_superseded(str(old["item_id"]))
    corpus = _write_the_document(
        sink,
        str(state["project_id"]),
        "research_corpus",
        title="Research corpus",
        content={"selection_rationale": draft.selection_rationale},
        summary=f"{len(draft.sources)} documents",
    )
    # The source keeps the whole text of its page, taken from the hit and never from what the
    # model copied, so that the miner reads the document and not a retyped piece.
    page_text = {str(hit.get("url", "")): str(hit.get("text", "") or "") for hit in hits}
    sources: list[ItemRefDict] = []
    for source in draft.sources:
        content = source.model_dump(mode="json", exclude={"ref"})
        if len(page_text.get(source.url, "")) > len(str(content.get("text") or "")):
            content["text"] = page_text[source.url]
        content["origin"] = (
            "upload" if str(content.get("url", "")).startswith("upload://") else "web"
        )
        item = sink.add_item(
            corpus["artifact_id"],
            "source_document",
            content,
            ref=source.ref,
        )
        sources.append(dict(item))
    _tell_user(sink, draft)
    return {
        "research_corpus": dict(corpus),
        "current_stage": "research",
    }


SALVAGE_SENTENCE_MIN = 60
SALVAGE_SENTENCE_MAX = 400


def _salvage_observations(
    sink: ArtifactSink,
    artifact_id: str,
    source_records: Sequence[Mapping[str, Any]],
    observations: list[dict[str, Any]],
    ref_number: int,
) -> int:
    """Keep one verbatim sentence per document when the model quoted loosely on every source.

    The corpus stays mineable and every quote stays in its source; the warning records that this
    was a salvage path. Returns the last observation number used."""
    for record in source_records:
        sentence = next(
            (
                part.strip()
                for part in str(record["content"].get("text", "")).split(". ")
                if SALVAGE_SENTENCE_MIN <= len(part.strip()) <= SALVAGE_SENTENCE_MAX
            ),
            "",
        )
        if not sentence:
            continue
        ref_number += 1
        item = sink.add_item(
            artifact_id,
            "stakeholder_observation",
            {
                "stakeholder_name": "Document",
                "description": "Context stated by the source document.",
                "dimension": "context",
                "evidence": sentence,
                "source": str(record["key"]),
            },
            ref=f"O{ref_number}",
        )
        _add_link(
            sink,
            source_id=item["item_id"],
            target_id=record["item_id"],
            link_type="evidenced_by",
        )
        observations.append(dict(item))
        logger.warning("miner salvaged a sentence", source=str(record["key"]))
    return ref_number


def _reading_report(readings: Sequence[tuple[str, str]]) -> str:
    """One message for the whole mining step: what was found in each document, under its title.

    A single document gives one line; several give one bullet each, so the user can tell which
    document each finding is about."""
    lines = [
        f"**{title.replace('*', '').strip() or 'Document'}**: {report.strip()}"
        for title, report in readings
    ]
    return lines[0] if len(lines) == 1 else "\n".join(f"- {line}" for line in lines)


def _group_name(name: str, known: list[str]) -> str:
    """The name of a stakeholder group as the earlier documents wrote it: a name that differs
    from a known one only in case or spacing is that one; any other, with its spacing tidied."""

    def plain(text: str) -> str:
        return " ".join(text.casefold().split())

    return next(
        (existing for existing in known if plain(existing) == plain(name)),
        " ".join(name.split()),
    )


@safe_node
def stakeholder_miner_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """The mining step (MAJ-EVAL): stakeholder tuples with verbatim evidence.

    One structured call per source document; every observation must quote the
    document word for word and name the document's key, or the node fails —
    a fabricated quote never enters the store. Refs are renumbered across the
    whole node response, unique per response as the sink contract demands.
    """
    if _stop_prior_failure(state):
        return {}
    cfg = _run_config(state)
    sink = _sink(config or {})
    corpus = state.get("research_corpus")
    if corpus is None:
        msg = "no research corpus to mine; run the corpus builder first"
        raise ValueError(msg)
    source_records = [
        record
        for record in sink.read_items(corpus["artifact_id"])
        if record["kind"] == "source_document" and record["review_status"] != "superseded"
    ]

    observations: list[ItemRefDict] = []
    ref_number = 0
    readings: list[tuple[str, str]] = []
    known_groups: list[str] = []
    for record in source_records:
        document = str(record["content"].get("text", ""))
        draft: MinerOutput = _invoke(
            "stakeholder_miner",
            config or {},
            MinerOutput,
            {
                "output_language": _language(cfg),
                "intent": state["initial_intent"],
                "known_groups": json.dumps(known_groups, ensure_ascii=False),
                "source": json.dumps(prompt_view(record), ensure_ascii=False),
                "document": document,
            },
        )
        for mined in draft.observations:
            if str(mined.source) != str(record["key"]):
                logger.warning(
                    "miner observation skipped: wrong source",
                    dimension=str(mined.dimension),
                    cites=str(mined.source),
                    actual=str(record["key"]),
                )
                continue
            if mined.evidence not in document:
                # The model may quote with different casing; recover the exact
                # words from the document so the quote stays verbatim.
                lowered = document.lower()
                position = lowered.find(str(mined.evidence).lower())
                if position != -1 and str(mined.evidence):
                    mined.evidence = document[position : position + len(str(mined.evidence))]
            if mined.evidence not in document:
                logger.warning(
                    "miner observation skipped: evidence not verbatim",
                    dimension=str(mined.dimension),
                    evidence=str(mined.evidence)[:100],
                    source=str(record["key"]),
                )
                continue
            mined.stakeholder_name = _group_name(str(mined.stakeholder_name), known_groups)
            if mined.stakeholder_name not in known_groups:
                known_groups.append(mined.stakeholder_name)
            ref_number += 1
            item = sink.add_item(
                corpus["artifact_id"],
                "stakeholder_observation",
                mined.model_dump(mode="json", exclude={"ref"}),
                ref=f"O{ref_number}",
            )
            _add_link(
                sink,
                source_id=item["item_id"],
                target_id=record["item_id"],
                link_type="evidenced_by",
                target_quote=_held_quote(
                    sink,
                    "target",
                    str(mined.evidence),
                    link_type="evidenced_by",
                    item_id=record["item_id"],
                ),
            )
            observations.append(dict(item))
        sink.add_notes([note.model_dump() for note in draft.notes])
        readings.append((str(record["content"].get("title", "")), draft.report))
    if not observations:
        ref_number = _salvage_observations(
            sink, corpus["artifact_id"], source_records, observations, ref_number
        )

    if readings:
        sink.add_report(_reading_report(readings))
    return {
        "observations": observations,
        "current_stage": "research",
    }


def _check_groups(
    draft: GeneratorOutputV2,
    known_observations: dict[str, ItemRecord],
) -> None:
    """A group keeps only observation keys that exist; unknown ones are dropped.

    The model sometimes cites a key it invented (INTENT-01) when the corpus is
    thin; dropping the key keeps the run alive instead of failing at the
    generator, and the warning names what was dropped."""
    kept_groups = []
    for group in draft.stakeholder_groups:
        valid = [key for key in group.observations if key in known_observations]
        dropped = [key for key in group.observations if key not in known_observations]
        if dropped:
            logger.warning(
                "persona group keys dropped",
                group=group.name,
                dropped=dropped,
                kept=valid,
            )
        group.observations = valid
        if valid:
            kept_groups.append(group)
    draft.stakeholder_groups = kept_groups


_UNHEARD_WORDS = {
    "en": (
        "Fewer than two interviewees speak for: {kinds}. The documents record no further view "
        "of them; ask for more documents or more interviewees to hear another side.",
        "none",
    ),
    "vi": (
        "Chưa đủ hai người đại diện cho: {kinds}. Tài liệu không ghi thêm góc nhìn nào của họ; "
        "hãy yêu cầu thêm tài liệu hoặc thêm người để nghe góc nhìn khác.",
        "chưa có",
    ),
}


def _report_unheard_views(
    sink: ArtifactSink, kinds: Sequence[str], items: Sequence[ItemRecord], language: str
) -> None:
    """Tell the user which kinds of person of the plan fewer than two interviewees speak for."""
    heard = Counter(
        match_plan_value(str(item["content"].get("stakeholder_type", "")), list(kinds))
        for item in items
        if item["kind"] == "persona"
    )
    message, none = _UNHEARD_WORDS.get(language, _UNHEARD_WORDS["en"])
    short = [
        f"{kind} ({heard[kind] or none})" for kind in kinds if heard[kind] < scale.FEWEST_VIEWS
    ]
    if short:
        sink.add_report(message.format(kinds=", ".join(short)))


def _with_views_of_their_own(
    sink: ArtifactSink,
    personas: Sequence[Any],
    observations: Collection[str],
    kinds: Sequence[str],
    *,
    first_pass: bool,
) -> list[Any]:
    """The drafted interviewees that have a view of their own. A persona that rests on no
    observation beyond those another one rests on has no view of its own to give, and is left out
    with a note. Only a first pass is held to this: a later one stands on words of the user, who
    may ask for a second voice on the same evidence."""
    if not first_pass:
        return list(personas)
    kept: list[Any] = []
    taken: list[tuple[str, set[str]]] = []
    for persona in personas:
        grounds = {*persona.grounded_in, *(entry.observation for entry in persona.evidence)}
        grounds &= set(observations)
        # One without a grounded observation, or of a kind outside the plan, is not written, so it
        # takes no view from another.
        written = grounds and (
            not kinds or match_plan_value(str(persona.stakeholder_type), list(kinds))
        )
        theirs = next((name for name, held in taken if grounds <= held), "") if written else ""
        if theirs:
            _report_dropped(
                sink,
                f"{persona.name} was left out: no observation sets this view apart from that of "
                f"{theirs}.",
            )
            continue
        if written:
            taken.append((str(persona.name), grounds))
        kept.append(persona)
    return kept


def _check_persona_grounding(
    persona: Any,
    known_observations: dict[str, ItemRecord],
) -> None:
    """A persona's evidence is the mined record, word for word, and its
    `grounded_in` keys exist — nothing invented reaches the store."""
    if not persona.evidence:
        msg = f"persona '{persona.name}' carries no evidence"
        raise ValueError(msg)
    for entry in persona.evidence:
        record = known_observations.get(entry.observation)
        if record is None:
            msg = f"persona '{persona.name}' cites unknown observation key '{entry.observation}'"
            raise ValueError(msg)
        content = cast("dict[str, Any]", record["content"])
        if entry.quote != str(content["evidence"]):
            msg = f"persona '{persona.name}' altered the evidence quote of {entry.observation}"
            raise ValueError(msg)
        if entry.source != str(content["source"]):
            msg = (
                f"persona '{persona.name}' names source '{entry.source}' but "
                f"{entry.observation} was mined from '{content['source']}'"
            )
            raise ValueError(msg)
    for key in persona.grounded_in:
        if key not in known_observations:
            msg = f"persona '{persona.name}' is grounded in unknown observation '{key}'"
            raise ValueError(msg)


def _write_the_document(  # noqa: PLR0913 - the store and the fields of a document
    sink: ArtifactSink,
    project_id: str,
    kind: str,
    *,
    title: str,
    content: dict[str, Any],
    summary: str | None,
) -> ArtifactRef:
    """The one document of its kind in a project: created by the first pass of its step, written
    again by a later one, when a request of the user sends the run back to that step."""
    existing = sink.read_artifact(project_id, kind)
    if existing is None:
        return sink.create_artifact(project_id, kind, title=title, content=content, summary=summary)
    written = sink.update_artifact_content(str(existing["artifact_id"]), content)
    if summary:
        sink.set_artifact_summary(str(existing["artifact_id"]), summary)
    return written


def _with_standing_groups(groups: object, earlier: Mapping[str, Any] | None) -> list[Any]:
    """The stakeholder groups of a later pass with those of earlier ones that it did not write
    again: the interviewees who stay were built from them."""
    written = cast("list[dict[str, Any]]", groups)
    named = {str(group["name"]) for group in written}
    kept = [
        group
        for group in (earlier or {}).get("stakeholder_groups", [])
        if str(group["name"]) not in named
    ]
    return [*kept, *written]


def _settle_the_interviewees(  # noqa: PLR0913, PLR0917 - the run, the pass and what it changed
    state: Mapping[str, Any],
    sink: ArtifactSink,
    draft: GeneratorOutputV2,
    standing: Sequence[ItemRecord],
    leaving: Collection[str],
    added: Sequence[str],
) -> tuple[list[ItemRecord], bool]:
    """Take out the interviewees that leave, now that the ones replacing them are written, and say
    who stays, joins and leaves. Returns those who stay and whether one of them was interviewed."""
    gone = [item for item in standing if str(item["key"]) in leaving]
    staying = [item for item in standing if str(item["key"]) not in leaving]
    for old in gone:
        sink.mark_item_superseded(str(old["item_id"]))
    _tell_user(sink, draft)
    if standing:
        sink.add_notes(
            [{"kind": "finding", "text": text} for text in _interviewee_lines(staying, added, gone)]
        )
    return staying, any(_has_interview(state, sink, item) for item in staying)


def _standing_lines(interviewees: Sequence[ItemRecord]) -> str:
    """The interviewees that stand, as the persona generator reads them: who each one is, without
    the observations they were built from, whose keys a later research no longer offers."""
    fields = ("name", "stakeholder_type", "occupation", "evaluative_dimension", "background")
    lines = [
        json.dumps(
            {
                "key": item["key"],
                **{name: item["content"][name] for name in fields if name in item["content"]},
            },
            ensure_ascii=False,
        )
        for item in interviewees
    ]
    return "\n".join(lines) or "(none yet)"


def _hold_to_the_plan_types(
    draft: GeneratorOutputV2, plan_record: Mapping[str, Any] | None
) -> list[str]:
    """The stakeholder types of the plan, empty without one; the uncovered types the pass names are
    held to them."""
    if plan_record is None:
        return []
    plan_content = cast("dict[str, list[str]]", plan_record["content"])
    allowed = plan_content.get("stakeholder_types", [])
    draft.uncovered_stakeholder_types = _plan_types_only(draft.uncovered_stakeholder_types, allowed)
    return allowed


def _hold_the_interviewees(
    sink: ArtifactSink,
    draft: GeneratorOutputV2,
    standing: Sequence[ItemRecord],
    said: Sequence[str],
    asked: bool,
) -> set[str]:
    """Hold a pass to the interviewees that stand, and to the most a run interviews. Returns the
    keys of the standing ones to take out."""
    removed = (
        _keep_the_standing_interviewees(sink, draft, standing, said, asked) if standing else set()
    )
    replaced = {str(entry.replaces) for entry in draft.personas}
    room = MAX_PERSONAS - sum(str(item["key"]) not in removed | replaced for item in standing)
    if len(draft.personas) > room:
        _report_dropped(
            sink,
            f"{len(draft.personas) - room} interviewee(s) beyond the most a run interviews "
            f"({MAX_PERSONAS}) were left out.",
        )
        draft.personas = draft.personas[: max(room, 0)]
    return removed


def _keep_the_standing_interviewees(
    sink: ArtifactSink,
    draft: GeneratorOutputV2,
    standing: Sequence[ItemRecord],
    said: Sequence[str],
    asked: bool,
) -> set[str]:
    """Hold a later pass to the interviewees that stand: each of them stays as they are unless the
    words of the user ask to change or to take out that one. A draft is kept when it replaces one
    on those words, when the user's words ask for it, or when it speaks for a type that none of the
    standing ones does and a request of the user waits (`asked`). Returns the keys to take out."""
    by_key = {str(item["key"]): item for item in standing}
    names = {" ".join(str(item["content"].get("name", "")).split()).casefold() for item in standing}
    types = {str(item["content"].get("stakeholder_type", "")).casefold() for item in standing}

    def name_of(key: str) -> str:
        return str(by_key[key]["content"].get("name", key))

    removed: set[str] = set()
    for entry in draft.removed:
        key = str(entry.persona)
        if key not in by_key:
            continue
        if decided.quoted(entry.user_words, said):
            removed.add(key)
        else:
            _report_dropped(
                sink, f"{name_of(key)} stays: nothing you said asks to take them out.", item=key
            )
    kept = []
    for persona in draft.personas:
        asked_for = bool(decided.quoted(persona.user_words, said))
        replaces = str(persona.replaces or "")
        if replaces in by_key:
            if asked_for:
                kept.append(persona)
            else:
                _report_dropped(
                    sink,
                    f"{name_of(replaces)} stays as they were: "
                    "nothing you said asks to change them.",
                    item=replaces,
                )
            continue
        persona.replaces = None
        if " ".join(persona.name.split()).casefold() in names:
            continue
        new_type = persona.stakeholder_type.rstrip(". ").casefold() not in {
            kind.rstrip(". ") for kind in types
        }
        if asked_for or (asked and new_type):
            kept.append(persona)
        else:
            _report_dropped(
                sink,
                f"{persona.name} was not added: nothing you said asks for another interviewee "
                "like them.",
            )
    draft.personas = kept
    return removed


def _has_interview(state: Mapping[str, Any], sink: ArtifactSink, persona: ItemRecord) -> bool:
    record = sink.read_artifact(
        state["project_id"], "interview_transcript", subject_id=persona["item_id"]
    )
    return record is not None and bool(sink.read_items(record["artifact_id"]))


def _interviewee_lines(
    staying: Sequence[ItemRecord], added: Sequence[str], leaving: Sequence[ItemRecord]
) -> list[str]:
    """What a later pass did to the interviewees, counted by the code: one line for each kind, so
    that no name is lost in a line cut for its length."""
    gone = [str(item["content"].get("name", item["key"])) for item in leaving]
    lines = [f"{len(staying)} interviewee(s) stay as they were."]
    for label, found in (("Added", list(added)), ("Taken out or replaced", gone)):
        if found:
            lines.append(f"{label} ({len(found)}): {'; '.join(found)}.")
    return lines


def _write_catalog(
    sink: ArtifactSink, project_id: str, catalog_content: dict[str, object], summary: str
) -> ArtifactRef:
    """The persona catalog with its frame: created on a first pass, updated on a later one. The
    interviewees that stand are not touched here."""
    existing = sink.read_artifact(project_id, "persona_catalog")
    if existing is None:
        catalog = sink.create_artifact(
            project_id,
            "persona_catalog",
            title="Interviewees",
            content=catalog_content,
            summary=summary,
        )
    else:
        catalog = sink.update_artifact_content(str(existing["artifact_id"]), catalog_content)
        sink.set_artifact_summary(str(existing["artifact_id"]), summary)
    return catalog


def _restore_evidence(
    sink: ArtifactSink, persona: Any, entry: Any, known_observations: dict[str, ItemRecord]
) -> None:
    """The evidence of a known observation is its mined record: a quote or a source the model
    retyped is replaced by the record's own words, and reported, instead of failing the run."""
    content = cast("dict[str, Any]", known_observations[entry.observation]["content"])
    if entry.quote == str(content["evidence"]) and entry.source == str(content["source"]):
        return
    _report_dropped(
        sink,
        f"The evidence that {getattr(persona, 'name', 'a persona')} cites from "
        f"{entry.observation} was retyped; the words of {entry.observation} are kept.",
        observation=str(entry.observation),
    )
    entry.quote = str(content["evidence"])
    entry.source = str(content["source"])


def _ask_once_a_round(
    draft: Any, state: REState, ask_node: str, *, round_held: bool = False
) -> None:
    """The engineer asks once each time it is sent to work, not once in the run.

    A rework after a failed validation or a review can meet a decision that no one has asked yet (a
    limit that no source gave, a source of data that the validator found missing). Taking the
    question away then left the engineer's "asked at the review" in the document with no question
    behind it, and the next validation counted it as an open decision. The step that comes back
    from the `ask` checkpoint asks nothing, so the walk back from it is taken once each time, and
    a question the user has answered is not asked again: its answer is in the directive. A round
    of interviews held since (`round_held`) is new work, and a question the user answered by
    leaving the point to the interviewees is not answered."""
    review_brief = getattr(draft, "review", None)
    if review_brief is None:
        return
    outcomes = state["checkpoint_outcomes"]
    if _only_writes_the_answers(state, ask_node, round_held=round_held):
        review_brief.questions = []
        return
    answered = "\n".join(
        line
        for outcome in outcomes
        if outcome["node"] == ask_node and not outcome.get("automatic")
        for line in outcome["feedback"].splitlines()
        if not review.leaves_to_interviewees(line)
    )
    review_brief.questions = [
        question
        for question in review_brief.questions
        if f"- {getattr(question, 'prompt', question)} " not in answered
    ]


def _only_writes_the_answers(
    state: Mapping[str, Any], ask_node: str, *, round_held: bool = False
) -> bool:
    """Whether the step at work has nothing to ask: the answers at `ask_node` sent the run back
    to it, and nothing new has happened since, neither a repair nor a round of interviews."""
    new_work = state.get("repair_fresh") or round_held
    return _answering(state, ask_node) and not new_work


# The most interviewees one run makes, also when the user asks for more than the run parameters.
MAX_PERSONAS = scale.MOST_PEOPLE


def _ask_once(draft: Any, answered: str) -> None:
    """A step the user has already answered asks nothing again: the review that follows it has no
    question, so the walk back from its `ask` checkpoint is taken once."""
    review_brief = getattr(draft, "review", None)
    if answered and review_brief is not None:
        review_brief.questions = []


def _persona_directive(state: REState, config: Mapping[str, Any]) -> str:
    """What the user asked of the interviewees: the answers to the questions about them and the
    words of their review, and the instruction of the intent router when it sent a request here.
    Empty on a first pass, when the user has not seen any interviewee yet."""
    routed = ""
    directives = state["rework_directives"]
    if directives:
        latest = _directive_sink(config).read_directive(directives[-1])
        if latest is not None and latest["target_node"] == "persona_generator":
            routed = str(latest["instruction"])
    sink = _sink(config)
    record = sink.read_artifact(state["project_id"], "persona_catalog")
    own = _decisions_of(state, "checkpoint_personas")
    return _instruction(
        _decided_earlier(state),
        own,
        routed,
        _own_work(sink, record),
        _decided_elsewhere(state, own),
    )


def _plan_types_only(values: Sequence[str], allowed: Sequence[str]) -> list[str]:
    """The stakeholder types of `values` that the plan names, written as the plan writes them.

    The model phrases a plan term without its sentence punctuation, so the match is tolerant. The
    list of uncovered types is a note for the user: a type outside the plan is left out (logged)
    instead of failing the run."""
    kept = []
    for value in values:
        matched = match_plan_value(value, allowed)
        if matched is None:
            logger.warning("stakeholder type outside plan dropped", value=value)
        else:
            kept.append(matched)
    return kept


@safe_node
def persona_generator_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """The persona step (MAJ-EVAL step 2): ground every persona in evidence.

    The clusters of the mined observations, the personas built on them, and
    every evidence quote are checked against the observation record — a quote
    that drifted from what was mined, or an observation key that does not
    exist, fails the run instead of entering the store.
    """
    if _stop_prior_failure(state):
        return {}
    cfg = _run_config(state)
    sink = _sink(config or {})
    plan_record, _topics, _stakeholder_types = _plan_terms(sink, state)
    directive = _persona_directive(state, config or {})

    observation_records: list[ItemRecord] = [
        sink.read_item(reference["item_id"]) for reference in state.get("observations", [])
    ]
    known_observations = {record["key"]: record for record in observation_records}
    observations_lines = (
        prompt_views(observation_records) or "(none mined; fall back to the intent)"
    )

    aspects = persona_aspect_list(
        cast("dict[str, Any]", plan_record["content"]) if plan_record is not None else None
    )
    asked_of_the_user = _open_requests(state, config or {}, "persona_generator")
    earlier = sink.read_artifact(state["project_id"], "persona_catalog")
    earlier_frame = None if earlier is None else dict(earlier["content"])
    earlier_items = live_items(sink, earlier)
    interviewees = [item for item in earlier_items if item["kind"] == "persona"]
    standing = [item for item in interviewees if not item.get("by_user")]
    draft: GeneratorOutputV2 = _invoke(
        "persona_generator",
        config or {},
        generator_output_for(sorted(known_observations), [entry["key"] for entry in aspects]),
        {
            "output_language": _language(cfg),
            "intent": state["initial_intent"],
            "plan": (
                json.dumps(plan_record["content"], ensure_ascii=False)
                if plan_record is not None
                else "(no plan; cover the intent's obvious stakeholder types)"
            ),
            "observations": observations_lines,
            "aspects": aspect_lines(aspects),
            "faces": "\n".join(catalog_view_lines()),
            "target_personas_num": str(_wanted(state, cfg, "personas")),
            "standing": _standing_lines(interviewees),
            "directive": _instruction(
                directive,
                _their_words(state, config or {}) if interviewees else "",
                ledger.listing(asked_of_the_user),
            ),
        },
    )
    _ask_once(draft, directive)
    removed = _hold_the_interviewees(
        sink, draft, standing, _said_by_the_user(state, config or {}), bool(asked_of_the_user)
    )

    allowed = _hold_to_the_plan_types(draft, plan_record)
    _check_groups(draft, known_observations)

    catalog_content: dict[str, object] = {
        "selection_rationale": draft.selection_rationale,
        "stakeholder_groups": [
            group.model_dump(mode="json", exclude={"ref"}) for group in draft.stakeholder_groups
        ],
        "uncovered_stakeholder_types": draft.uncovered_stakeholder_types,
    }
    if standing:
        catalog_content["stakeholder_groups"] = _with_standing_groups(
            catalog_content["stakeholder_groups"], earlier_frame
        )
    summary = f"{len(draft.personas)} personas, grounded in {len(observation_records)} observations"
    catalog = _write_catalog(sink, str(state["project_id"]), catalog_content, summary)
    personas = _keep_the_interviewees_of_the_user(sink, str(state["project_id"]), draft)
    written: dict[str, Any] = {}
    replaced: set[str] = set()
    draft.personas = _with_views_of_their_own(
        sink, draft.personas, known_observations, allowed, first_pass=not interviewees
    )
    for persona_draft in draft.personas:
        # The generator sometimes cites a key it invented (INTENT-001) or alters
        # the quote when the corpus is thin. Drop what cannot be grounded; a
        # persona left without evidence is skipped instead of failing the run.
        kept_evidence = []
        for entry in persona_draft.evidence:
            if entry.observation not in known_observations:
                # An invented key (INTENT-001) is dropped; a quote that drifts
                # from a real observation still fails the run in the check below.
                logger.warning(
                    "persona evidence dropped: unknown observation",
                    persona=str(getattr(persona_draft, "name", "?")),
                    observation=str(entry.observation),
                )
                continue
            _restore_evidence(sink, persona_draft, entry, known_observations)
            kept_evidence.append(entry)
        persona_draft.evidence = kept_evidence
        persona_draft.grounded_in = [
            key for key in persona_draft.grounded_in if key in known_observations
        ]
        if not kept_evidence:
            logger.warning(
                "persona skipped: no grounded evidence",
                persona=str(getattr(persona_draft, "name", "?")),
            )
            continue
        _check_persona_grounding(persona_draft, known_observations)
        # The face of the persona is checked against the catalog before it is
        # stored: a key the model invented, or a choice that does not fit the
        # age of the persona, is dropped (the seed of the item draws that
        # part) instead of failing the run, as an altered quote would.
        face, face_notes = (
            sanitize_face(persona_draft.face, age_tag_of(persona_draft.age_range))
            if persona_draft.face is not None
            else (None, [])
        )
        for note in face_notes:
            logger.warning(
                "face choice dropped",
                persona=str(getattr(persona_draft, "name", "?")),
                note=note,
            )
        content = persona_draft.model_dump(mode="json", exclude={"ref", "replaces", "user_words"})
        content["face"] = face.model_dump(mode="json") if face is not None else None
        # The trait as the user reads it comes from the aspect, not from the model.
        titles = {entry["key"]: entry["title"] for entry in aspects}
        groups = {entry["key"]: ASPECT_GROUP_TITLES.get(entry["tier"]) for entry in aspects}
        content["scores"] = [
            {
                **score,
                "title": titles.get(score["aspect"], score["aspect"]),
                "group": groups.get(score["aspect"]),
            }
            for score in content.get("scores", [])
        ]
        if allowed:
            matched = match_plan_value(str(content.get("stakeholder_type", "")), allowed)
            if matched is None:
                # The plan's stakeholder_types are the lawful vocabulary: a
                # persona typed outside it is skipped (logged) — the evidence
                # may be real (e.g. parents in the uploaded document) but the
                # plan didn't list it, so the persona doesn't enter the store.
                logger.warning(
                    "persona skipped: stakeholder_type outside plan",
                    name=str(content.get("name", "?")),
                    stakeholder_type=str(content.get("stakeholder_type", "")),
                    plan_types=sorted(allowed),
                )
                continue
            content["stakeholder_type"] = matched
        content["interview_status"] = "not_started"
        item = sink.add_item(catalog["artifact_id"], "persona", content, ref=persona_draft.ref)
        personas.append(dict(item))
        written[persona_draft.ref] = dict(item)
        if persona_draft.replaces:
            replaced.add(str(persona_draft.replaces))
        for key in persona_draft.grounded_in:
            _add_link(
                sink,
                source_id=item["item_id"],
                target_id=known_observations[key]["item_id"],
                link_type="grounded_in",
            )
    staying, held = _settle_the_interviewees(
        state,
        sink,
        draft,
        standing,
        replaced | removed,
        [entry.name for entry in draft.personas if entry.ref in written],
    )
    new_keys = [str(item["key"]) for item in written.values()]
    personas = [*(_ref_of(item) for item in staying), *personas]
    if not personas:
        msg = "every persona cited unknown observations; nothing grounded to write"
        raise ValueError(msg)
    now = sink.read_artifact(state["project_id"], "persona_catalog")
    _report_unheard_views(sink, allowed, live_items(sink, now), str(cfg.output_language))
    return {
        **_answered(
            sink,
            state,
            draft.requests,
            asked_of_the_user,
            _changes(earlier_items, live_items(sink, now), written),
            earlier_frame != catalog_content,
            written=written,
            earlier=earlier_items,
        ),
        "personas": personas,
        "interview_transcripts": state.get("interview_transcripts", []) if held else [],
        "interview_only": (new_keys or ["-"]) if held else [],
        "interview_turn": 0,
        "active_persona_index": 0,
        "interviewer_stop": False,
        "current_stage": "persona_generation",
        **_review_for(state, "checkpoint_personas", draft),
    }


INTERVIEWER_KEY = "interviewer"


def _role_of(transcript: dict[str, Any], message: ItemRecord) -> str:
    """The role (`interviewer` or `persona`) of the participant who says a message."""
    speaker = message["content"]["speaker"]
    for participant in transcript["content"]["participants"]:
        if participant["key"] == speaker:
            return str(participant["role"])
    return "persona"


def _set_interview_status(sink: ArtifactSink, persona_id: str, status: str) -> None:
    """Where the interview of a persona stands, written on the persona when it changes."""
    if sink.read_item(persona_id)["content"].get("interview_status") == status:
        return
    sink.update_item_content(
        persona_id, {"interview_status": status}, reason="generated", by_user=False
    )


def _transcript_of(
    state: REState,
    sink: ArtifactSink,
    persona: ItemRecord,
) -> tuple[dict[str, Any], list[ItemRecord]]:
    """The interview transcript of one persona, created on the first question."""
    record = sink.read_artifact(
        state["project_id"], "interview_transcript", subject_id=persona["item_id"]
    )
    if record is not None:
        return dict(record), sink.read_items(record["artifact_id"])
    created = sink.create_artifact(
        state["project_id"],
        "interview_transcript",
        title=f"Interview with {persona['content'].get('name', persona['key'])}",
        content={
            "participants": [
                {
                    "key": INTERVIEWER_KEY,
                    "name": "Interviewer",
                    "role": "interviewer",
                    "item_id": None,
                },
                {
                    "key": str(persona["key"]),
                    "name": str(persona["content"].get("name", persona["key"])),
                    "role": "persona",
                    "item_id": str(persona["item_id"]),
                },
            ],
            "status": "in_progress",
            "turn_count": 0,
            "stop_reason": None,
            "data_coverage": [],
            "top_findings": [],
            "follow_ups": [],
        },
        subject_id=persona["item_id"],
    )
    _set_interview_status(sink, str(persona["item_id"]), "in_progress")
    # The reference of a new artifact has no content; the record that is read back does.
    record = sink.read_artifact(
        state["project_id"], "interview_transcript", subject_id=persona["item_id"]
    )
    return dict(record or created), []


def _set_summary(sink: ArtifactSink, artifact_id: str, summary: str | None) -> None:
    """The overview of an artifact that a pass updated, when the agent wrote a new one."""
    if summary:
        sink.set_artifact_summary(artifact_id, summary)


def _opening_question(sink: ArtifactSink, state: REState) -> str:
    """The first opening question of the elicitation plan; empty when there is none."""
    record = sink.read_artifact(state["project_id"], "elicitation_plan")
    if record is None:
        return ""
    questions = cast("dict[str, list[str]]", record["content"]).get("opening_questions", [])
    return str(questions[0]) if questions else ""


def _plan_topics(sink: ArtifactSink, state: REState) -> list[str]:
    """The topics of the elicitation plan; none when the project has no plan."""
    record = sink.read_artifact(state["project_id"], "elicitation_plan")
    if record is None:
        return []
    topics = cast("dict[str, list[str]]", record["content"]).get("topics", [])
    return [str(topic) for topic in topics]


def _ask_interviewer(  # noqa: PLR0913 - the state, the config, the persona, the turns and two flags
    state: REState,
    config: RunnableConfig | Mapping[str, Any],
    persona: ItemRecord,
    messages: list[ItemRecord],
    *,
    limit_reached: bool,
    not_yet: str = "",
) -> InterviewerTurnOutput:
    """One turn of the interviewer: the next question, or the stop with the summary of the
    interview. With `limit_reached` the turn limit ended the interview: the interviewer writes
    the summary and asks nothing. `not_yet` refuses a stop that came too early, with what the
    plan still lacks, so that the interviewer asks on."""
    cfg = _run_config(state)
    sink = _sink(config)
    plan_record = sink.read_artifact(state["project_id"], "elicitation_plan")
    plan_lines = "(no plan)"
    plan = cast("dict[str, Any]", plan_record["content"]) if plan_record is not None else None
    if plan is not None:
        plan_lines = plan_lines_of(plan)
    data_items = plan_data_items(plan)
    turn: InterviewerTurnOutput = _invoke(
        "interviewer",
        config,
        interviewer_output_for(
            data_items,
            [str(topic) for topic in (plan or {}).get("topics", [])],
            [str(message["key"]) for message in messages[-TRANSCRIPT_TAIL:]],
        ),
        {
            "output_language": _language(cfg),
            "plan": plan_lines,
            "coverage": coverage_lines(data_items, messages),
            "persona": json.dumps(prompt_view(persona), ensure_ascii=False),
            "transcript": "\n".join(transcript_lines(persona["key"], messages[-TRANSCRIPT_TAIL:]))
            or "(none yet; this is the opening turn)",
            "turn": str(int(state["interview_turn"]) + 1),
            "max_turns": str(cfg.parameters.max_turns),
            # Said either way: an empty tag was read as a reached limit, and the interviewer
            # ended interviews before their first question (5 of 6 replays of a real turn).
            "limit_reached": "yes" if limit_reached else "no",
            "directive": _instruction(
                _decisions_of(state, "checkpoint_personas"),
                _decisions_of(state, "checkpoint_analysis"),
                _directive_for(state, config, "checkpoint_analysis", ANALYSIS_STEPS),
                not_yet,
            ),
            "open_assumptions": open_assumptions_lines(sink, state),
        },
    )
    return turn


def open_assumptions_lines(sink: ArtifactSink, state: REState) -> str:
    """The assumptions the analysis took as true and nobody confirmed, one line each.

    The interviewer reads them, so that a round of interviews closes an assumption with the
    person who could settle it instead of leaving it unconfirmed for the whole project.
    """
    analysis = sink.read_artifact(state["project_id"], "requirements_analysis")
    if analysis is None:
        return ""
    lines = [
        f"{entry['key']} {entry['content'].get('statement', '')} "
        f"To confirm: {entry['content'].get('validation_plan', '')}"
        for entry in live_items(sink, analysis)
        if entry["kind"] == "assumption"
        and str(entry["content"].get("validation_status")) == "unverified"
        and str(entry["content"].get("validation_plan", "")).strip()
    ]
    return "\n".join(lines)


def data_items_of(state: REState, sink: ArtifactSink) -> list[str]:
    """The items of data that the plan of the project asks the interviews to bring back."""
    plan_record = sink.read_artifact(state["project_id"], "elicitation_plan")
    return plan_data_items(
        cast("dict[str, Any]", plan_record["content"]) if plan_record is not None else None
    )


def _close_interview(
    sink: ArtifactSink,
    transcript: dict[str, Any],
    stop_reason: str,
    turn: InterviewerTurnOutput,
    coverage: list[dict[str, Any]],
) -> ArtifactRef:
    """End the interview of a persona: the transcript is completed, and the sentence that the
    interviewer wrote about what the persona said becomes its summary. What the interviewer
    tells the user about the interview is the report, a message of the chat."""
    closed = sink.update_artifact_content(
        transcript["artifact_id"],
        dict(transcript["content"])
        | {
            "status": "completed",
            "stop_reason": stop_reason,
            "data_coverage": coverage,
            "top_findings": list(turn.top_findings),
            "follow_ups": list(turn.follow_ups),
        },
    )
    for participant in transcript["content"]["participants"]:
        if participant["role"] == "persona":
            _set_interview_status(sink, str(participant["item_id"]), "completed")
    if turn.summary:
        sink.set_artifact_summary(transcript["artifact_id"], turn.summary)
    else:
        logger.warning("interview closed without a summary", artifact=transcript["artifact_id"])
    if turn.report:
        sink.add_report(turn.report)
    return closed


def _merge_transcripts(state: REState, transcript: dict[str, Any]) -> list[dict[str, Any]]:
    """The transcript refs of the state, with `transcript` added or refreshed."""
    kept = [
        dict(existing)
        for existing in state.get("interview_transcripts", [])
        if existing["artifact_id"] != transcript["artifact_id"]
    ]
    kept.append(transcript)
    return kept


def _merged(state: REState, updates: Mapping[str, Any]) -> REState:
    """The state with a partial update applied (LangGraph merges these the same way)."""
    return {**state, **updates}  # type: ignore[typeddict-item]


# ---------------------------------------------------------------------------
# The interview loop


def _opened(
    sink: ArtifactSink,
    state: REState,
    messages: Sequence[ItemRecord],
    turn: InterviewerTurnOutput,
    stop: bool,
) -> tuple[InterviewerTurnOutput, bool]:
    """An interview does not end before its first question: when the interviewer wrote none, the
    one that the plan opens with is asked."""
    question = "" if messages else turn.question.strip() or _opening_question(sink, state)
    if not question:
        return turn, stop
    return turn.model_copy(update={"question": question}), False


@safe_node
def interviewer_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
    runnable_config = config or {}
    # Cursor changes survive this invocation: they all go into one update dict.
    cursor: dict[str, Any] = _interviewees(sink, state)
    state = _merged(state, cursor)
    if orchestrator.interviews_complete(state):
        cursor.update(orchestrator.open_cycle_update())
        state = _merged(state, cursor)
    named = set(state.get("interview_only") or []) | _named_to_be_asked(state, runnable_config)

    while True:
        if _left_as_it_is(state, sink, named):
            if int(state["active_persona_index"]) + 1 >= len(state["personas"]):
                return {**cursor, "interviewer_stop": True, "current_stage": "interviewing"}
            cursor.update(orchestrator.advance_update(state))
            state = _merged(state, cursor)
            continue

        if orchestrator.exceeded_max_turns(
            state, turns_per_persona=cfg.parameters.max_turns
        ) or _interview_budget_spent(state, runnable_config):
            persona = orchestrator.active_persona(state, sink)
            transcript, messages = _transcript_of(state, sink, persona)
            last = _ask_interviewer(
                state,
                runnable_config,
                persona,
                messages,
                limit_reached=True,
                not_yet=""
                if orchestrator.exceeded_max_turns(
                    state, turns_per_persona=cfg.parameters.max_turns
                )
                else RUN_OUT_OF_STEPS,
            )
            _record_what_the_last_answer_gave(sink, messages, last)
            closed = _close_interview(
                sink,
                transcript,
                "max_turns",
                last,
                _coverage_of(data_items_of(state, sink), messages, last.covered_by_last_answer),
            )
            if int(state["active_persona_index"]) + 1 >= len(state["personas"]):
                return {
                    **cursor,
                    "interviewer_stop": True,
                    "interview_transcripts": _merge_transcripts(state, dict(closed)),
                    "current_stage": "interviewing",
                }
            cursor.update(orchestrator.advance_update(state))
            state = _merged(state, cursor)
            continue

        persona = orchestrator.active_persona(state, sink)
        transcript, messages = _transcript_of(state, sink, persona)
        turn_no = int(state["interview_turn"]) + 1
        turn = _ask_interviewer(state, runnable_config, persona, messages, limit_reached=False)

        # Gate point 1/3 — interview_turn_policy: the bounded decision layer
        # (Jev/mock via DECISION_PROVIDER, off by default) may stop an
        # interview earlier than the interviewer's own `stop`, never later.
        done_spec = DecisionSpec(
            name="persona_complete",
            kind="noul",
            criteria=(
                "this persona's answers substantially cover the elicitation-plan "
                "topics and information gaps they can speak to; remaining gaps "
                "belong to other personas or later rounds"
            ),
            default=turn.stop,
        )
        decision_result = run_decision(
            "interview_turn_policy",
            {
                "persona": {
                    "key": persona["key"],
                    "name": persona["content"].get("name"),
                    "stakeholder_type": persona["content"].get("stakeholder_type"),
                },
                "transcript": [
                    {
                        "role": _role_of(transcript, entry),
                        "content": entry["content"]["content"],
                    }
                    for entry in messages[-TRANSCRIPT_TAIL:]
                ],
                "plan_topics": _plan_topics(sink, state),
                "turn": turn_no,
                "max_turns": cfg.parameters.max_turns,
                "llm_stop": turn.stop,
                "llm_question": turn.question,
            },
            [done_spec],
        )
        stop = bool(turn.stop)
        if decision_result is not None:
            applied = apply_confidence_policy(
                decision_result, done_spec, turn.stop, policy_from_environment()
            )
            verdict = decision_result.value("persona_complete")
            if verdict is not None and applied.action in {"auto", "applied_unrated"}:
                stop = stop or bool(verdict)
            _log_decision(
                "interviewer",
                "interview_turn_policy",
                decision_result,
                [applied],
                f"persona {persona['key']} llm_stop={turn.stop} final_stop={stop}",
            )

        if stop:
            # A round that comes back to an interview is there to ask: a stop before its first
            # question is questioned once.
            back = bool(messages) and not int(state["interview_turn"])
            missing = (
                ""
                if _interview_budget_spent(state, runnable_config)
                else (ASK_AGAIN if back else "")
                or _too_early_to_stop(state, sink, messages, turn, cfg.parameters.max_turns)
            )
            if missing:
                # The interviewer stopped before the plan was covered and before the shortest
                # interview: it is asked once more, told what is missing, and its answer stands.
                turn = _ask_interviewer(
                    state,
                    runnable_config,
                    persona,
                    messages,
                    limit_reached=False,
                    not_yet=missing,
                )
                # An interviewee that the user named is asked what the interviewer wrote, even
                # when it still says it would stop.
                stop = bool(turn.stop) and not (
                    back and persona["key"] in named and turn.question.strip()
                )
                logger.info(
                    "early interview stop refused",
                    persona=str(persona["key"]),
                    turn=turn_no,
                    stopped_again=stop,
                )

        turn, stop = _opened(sink, state, messages, turn, stop)

        _record_what_the_last_answer_gave(sink, messages, turn)
        if stop:
            closed = _close_interview(
                sink,
                transcript,
                "interviewer_stopped",
                turn,
                _coverage_of(data_items_of(state, sink), messages, turn.covered_by_last_answer),
            )
            if int(state["active_persona_index"]) + 1 >= len(state["personas"]):
                return {
                    **cursor,
                    "interviewer_stop": True,
                    "interview_transcripts": _merge_transcripts(state, dict(closed)),
                    "current_stage": "interviewing",
                }
            cursor.update(orchestrator.advance_update(state))
            state = _merged(state, cursor)
            continue

        sink.add_item(
            transcript["artifact_id"],
            "interview_message",
            {
                "turn": turn_no,
                "speaker": INTERVIEWER_KEY,
                "content": turn.question,
                "iteration": int(state["iteration_count"]),
                "topic": turn.topic,
                "message_kind": "opening" if not messages else (turn.question_kind or "follow_up"),
                "follows_up_on": turn.follows_up_on,
                "covers": [],
            },
        )
        return {
            **cursor,
            "interview_transcripts": _merge_transcripts(state, transcript),
            "asked_again": list(
                dict.fromkeys([*state.get("asked_again", []), str(persona["key"])])
            ),
            "current_stage": "interviewing",
        }


def _left_as_it_is(state: REState, sink: ArtifactSink, named: Collection[str]) -> bool:
    """Whether the interview in turn is not held again: the user asked for others (`named`), and
    this person has been interviewed already."""
    if not named or int(state["interview_turn"]):
        return False
    persona = orchestrator.active_persona(state, sink)
    return persona["key"] not in named and bool(_transcript_of(state, sink, persona)[1])


# What the interviewer is told when it would end a round that came back to an interview without a
# question, and when the steps of the run, not the turn limit, end an interview.
ASK_AGAIN = (
    "Do not stop yet: the interviews are held again, and this person has not been asked anything "
    "this time. Ask the one question that the directive above needs from them."
)
RUN_OUT_OF_STEPS = (
    "This interview ends now because the run is nearly out of steps, not because the turn limit "
    "is reached. If you say why it ends, say that."
)

# The shortest interview the interviewer may end on its own while the plan still lacks data: one
# answer is a reaction, not an interview. The turn limit of the run caps it.
MIN_INTERVIEW_TURNS = 3


def _too_early_to_stop(
    state: REState,
    sink: ArtifactSink,
    messages: Sequence[ItemRecord],
    turn: InterviewerTurnOutput,
    max_turns: int,
) -> str:
    """Why a stop of the interviewer comes too early, as an instruction, or empty when it may stop.

    A stop is refused while this persona has answered fewer than the shortest interview and the
    plan still lacks data; the rule is in code because the prompt's "the topics this persona can
    speak to" let an interviewer end after a single answer (seen on real runs)."""
    answered = sum(
        1 for message in messages if message["content"].get("speaker") != INTERVIEWER_KEY
    )
    if answered >= min(MIN_INTERVIEW_TURNS, max_turns):
        return ""
    coverage = _coverage_of(data_items_of(state, sink), messages, turn.covered_by_last_answer)
    lacking = [str(entry["data"]) for entry in coverage if not entry["covered"]]
    if not lacking:
        return ""
    listed = "\n".join(f"- {item}" for item in lacking[:8])
    return (
        f"Do not stop yet: this persona has answered {answered} question(s), and the plan still "
        f"lacks this data. Ask the next question about the item this persona is most likely to "
        f"know.\n{listed}"
    )


def plan_data_items(plan: Mapping[str, Any] | None) -> list[str]:
    """Every item of the data that the plan asks the interviews to bring back, once, in the order of
    the plan."""
    items: list[str] = []
    for entry in [] if plan is None else plan.get("data_to_collect", []):
        items.extend(str(item) for item in entry["needed"] if str(item) not in items)
    return items


def _covers_of(message: ItemRecord) -> list[str]:
    """The data of the plan that the judged answer gave; empty for a question."""
    return [str(item) for item in cast("list[object]", message["content"].get("covers", []))]


def coverage_lines(data_items: Sequence[str], messages: Sequence[ItemRecord]) -> str:
    """What the interview has brought back so far, one line for each item of data of the plan: the
    ones that an answer gave are ticked."""
    if not data_items:
        return "(the plan lists no data to collect)"
    covered = {item for message in messages for item in _covers_of(message)}
    return "\n".join(f"- [{'x' if item in covered else ' '}] {item}" for item in data_items)


def _coverage_of(
    data_items: Sequence[str], messages: Sequence[ItemRecord], last: Sequence[str]
) -> list[dict[str, Any]]:
    """For each item of data of the plan, whether any answer of the interview gave it."""
    covered = {item for message in messages for item in _covers_of(message)}
    covered.update(last)
    return [{"data": item, "covered": item in covered} for item in data_items]


ITEM_WRITE_ATTEMPTS = 3


def _record_what_the_last_answer_gave(
    sink: ArtifactSink, messages: Sequence[ItemRecord], turn: InterviewerTurnOutput
) -> None:
    """The interviewer judged what the last answer of the persona told: it is written on that
    message, which the persona never reads.

    Another run of the project may write the same message in between, so the write carries the
    version it read and is tried again with a fresh read; a message that keeps moving fails the run
    with `item_conflict` (runtime.md §6).
    """
    if not messages or messages[-1]["content"]["speaker"] == INTERVIEWER_KEY:
        return
    answer_id = str(messages[-1]["item_id"])
    current = messages[-1]
    for attempt in range(ITEM_WRITE_ATTEMPTS):
        current = sink.read_item(answer_id)
        try:
            sink.update_item_content(
                answer_id,
                {**current["content"], "covers": list(turn.covered_by_last_answer)},
                reason="generated",
                by_user=False,
                expected_version=int(current["version"]),
            )
            return
        except StaleItemError:
            logger.warning(
                "item changed while the step wrote it",
                item=current["key"],
                attempt=attempt + 1,
            )
    raise RunLimitError(
        "item_conflict",
        f"{current['key']} kept changing while the step wrote it",
    )


def plan_lines_of(plan: Mapping[str, Any]) -> str:
    """The plan as the interviewer reads it, one line each: the questions to open with, the topics
    with the data to bring back for each, and when to stop."""
    lines = [f"opening question: {question}" for question in plan.get("opening_questions", [])]
    needed = {
        str(entry["topic"]): [str(item) for item in entry["needed"]]
        for entry in plan.get("data_to_collect", [])
    }
    for topic in plan.get("topics", []):
        lines.append(f"topic: {topic}")
        lines.extend(f"  data to collect: {item}" for item in needed.get(str(topic), []))
    lines.extend(f"stop when: {condition}" for condition in plan.get("stopping_conditions", []))
    return "\n".join(lines)


# The headings of the groups of characteristics of a persona, by the tier of the aspect: the
# aspects that the system defines for every persona, and the ones that the plan adds.
ASPECT_GROUP_TITLES = {
    "system": "Standard characteristics",
    "plan": "Characteristics for this project",
}


def persona_aspect_list(plan: Mapping[str, Any] | None) -> list[dict[str, str]]:
    """The aspects every persona is scored on: the ones the system defines (the first tier), then
    the ones that the plan proposes for the project (the second tier), without a repeated key."""
    aspects = [{**entry, "tier": "system"} for entry in definition_persona_aspects()]
    taken = {entry["key"] for entry in aspects}
    for entry in [] if plan is None else plan.get("persona_aspects", []):
        if str(entry["key"]) not in taken:
            taken.add(str(entry["key"]))
            aspects.append({**{k: str(v) for k, v in entry.items()}, "tier": "plan"})
    return aspects


def aspect_lines(aspects: Sequence[Mapping[str, str]]) -> str:
    """The aspects as the persona generator reads them, one line each."""
    return "\n".join(
        f"- {entry['key']} ({entry['tier']}): {entry['title']}. {entry['description']} "
        f"1 means: {entry['low']}. 5 means: {entry['high']}."
        for entry in aspects
    )


PERSONA_ANSWER_LIMIT = 600


def _clip_answer(text: str, limit: int = PERSONA_ANSWER_LIMIT) -> str:
    """A persona answer that is far longer than a person would say is cut at the end of the last
    sentence that fits; a text of one long sentence is cut at a word."""
    text = text.strip()
    if len(text) <= limit:
        return text
    head = text[:limit]
    ends = [head.rfind(mark) for mark in (". ", "? ", "! ")]
    end = max(ends)
    if end > limit // 2:
        return head[: end + 1]
    return head[: head.rfind(" ")].rstrip(",;:") + "..."


PERSONA_KNOWLEDGE_LINES = 12
PERSONA_KNOWLEDGE_CHARS = 4000


def _persona_knowledge(state: REState, sink: ArtifactSink, persona: ItemRecord) -> str:
    """What the persona knows from research, besides its own profile: what the stakeholder group it
    is built from said in the research documents, one line for each observation. The observations
    the persona is grounded in come first. Without mined observations the persona has only its
    profile."""
    records = [sink.read_item(reference["item_id"]) for reference in state.get("observations", [])]
    if not records:
        return "(none)"
    grounded = set(cast("list[str]", persona["content"].get("grounded_in", [])))
    groups = {
        str(record["content"]["stakeholder_name"])
        for record in records
        if record["key"] in grounded
    }
    own = [record for record in records if record["key"] in grounded]
    others = [
        record
        for record in records
        if record["key"] not in grounded and str(record["content"]["stakeholder_name"]) in groups
    ]
    lines: list[str] = []
    for record in [*own, *others][:PERSONA_KNOWLEDGE_LINES]:
        content = record["content"]
        lines.append(
            f"- {content['stakeholder_name']}, judging by {content['dimension']}: "
            f'{content["description"]} In a research document: "{content["evidence"]}"'
        )
    return "\n".join(lines)[:PERSONA_KNOWLEDGE_CHARS] or "(none)"


@safe_node
def persona_agent_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
    persona = orchestrator.active_persona(state, sink)
    transcript, messages = _transcript_of(state, sink, persona)
    turn_no = int(state["interview_turn"]) + 1

    question = next(
        (
            str(entry["content"]["content"])
            for entry in reversed(messages)
            if entry["content"]["speaker"] == INTERVIEWER_KEY
        ),
        None,
    )
    if question is None:
        msg = f"no interviewer question to answer for persona {persona['key']}"
        raise ValueError(msg)

    answer: PersonaAnswerOutput = _invoke(
        "persona_agent",
        config or {},
        PersonaAnswerOutput,
        {
            "output_language": _language(cfg),
            "persona": json.dumps(prompt_view(persona), ensure_ascii=False),
            "knowledge": _persona_knowledge(state, sink, persona),
            "question": question,
            "conversation": "\n".join(transcript_lines(persona["key"], messages[-TRANSCRIPT_TAIL:]))
            or "(none)",
        },
    )

    sink.add_item(
        transcript["artifact_id"],
        "interview_message",
        {
            "turn": turn_no,
            "speaker": str(persona["key"]),
            "content": _clip_answer(answer.answer),
            "iteration": int(state["iteration_count"]),
            "topic": messages[-1]["content"].get("topic"),
            "message_kind": "answer",
            "follows_up_on": None,
            "covers": [],
        },
    )
    closed = sink.update_artifact_content(
        transcript["artifact_id"],
        dict(transcript["content"]) | {"turn_count": turn_no},
    )
    return {
        "interview_transcripts": _merge_transcripts(state, dict(closed)),
        "interview_turn": turn_no,
    }


# ---------------------------------------------------------------------------
# The analyst and the rework control node


def _normalize_raw_topics(analysis: AnalystOutput, plan_topic_values: list[str]) -> None:
    """The plan's topics are the lawful vocabulary of a raw requirement's
    topic; the model's phrasing resolves to the plan term, and a topic
    matching none becomes None — the field is optional, an unresolvable
    phrasing loses the linkage rather than failing the whole run."""
    for draft in analysis.raw_requirements:
        if draft.topic and plan_topic_values:
            matched = match_plan_value(draft.topic, plan_topic_values)
            if matched is not None:
                draft.topic = matched
            else:
                logger.warning(
                    "analyst topic dropped",
                    ref=str(draft.ref),
                    dropped=str(draft.topic),
                    note="no plan topic matched; topic is optional (str | None)",
                )
                draft.topic = None


# Valid target kinds per link field, from definition.v3.json link_types.
_PERSONA = frozenset({"persona"})
_MSG = frozenset({"interview_message"})
_REQ_LEVEL = frozenset({"raw_requirement", "analyzed_requirement", "spec_requirement"})
_AR_OR_RAW = frozenset({"raw_requirement", "latent_need"})


def _normalize_analyzed_quality(analysis: AnalystOutput) -> None:
    """quality_category is an optional enum: a model value outside the
    value list becomes None (the field is str | None in the schema)."""
    allowed = frozenset(
        str(entry["key"]) for entry in get_value_lists().get("quality_category", [])
    )
    if not allowed:
        return
    for analyzed_draft in analysis.analyzed_requirements:
        if analyzed_draft.quality_category and str(analyzed_draft.quality_category) not in allowed:
            logger.warning(
                "analyst quality_category normalized",
                ref=str(analyzed_draft.ref),
                dropped=str(analyzed_draft.quality_category),
                note="value outside the quality_category value list",
            )
            analyzed_draft.quality_category = None


_AMBIGUITY_SYNONYMS = {
    "ambiguous": "vague",
    "inconsistent": "semantic",
    "contradictory": "semantic",
    "conflicting": "semantic",
    "unclear": "vague",
    "missing": "incomplete",
    "undefined": "incomplete",
    "grammar": "syntactic",
    "wording": "lexical",
    "terminology": "lexical",
}
_CONFLICT_SYNONYMS = {
    "requirements": "between_requirements",
    "requirement": "between_requirements",
    "stakeholders": "between_stakeholders",
    "stakeholder": "between_stakeholders",
    "constraint": "with_constraint",
    "constraints": "with_constraint",
}
_PRIORITY_SYNONYMS = {
    "high": "must",
    "critical": "must",
    "mandatory": "must",
    "required": "must",
    "medium": "should",
    "normal": "should",
    "low": "could",
    "optional": "could",
}


def _normalize_enum(
    value: object, allowed: list[str], synonyms: dict[str, str], fallback: str
) -> str:
    text = str(value)
    if text in allowed:
        return text
    matched = match_plan_value(text, allowed) or synonyms.get(text.strip().casefold())
    return matched if matched in allowed else fallback


def _normalize_analyst_enums(analysis: AnalystOutput) -> None:
    """Map the model's enum words onto the value lists before the items are
    written (an out-of-list value would fail the whole run at the sink)."""
    ambiguity_values = [str(e["key"]) for e in get_value_lists().get("ambiguity_type", [])]
    if ambiguity_values:
        fallback = "vague" if "vague" in ambiguity_values else ambiguity_values[0]
        for ambiguity in analysis.ambiguity_issues:
            ambiguity.ambiguity_type = _normalize_enum(
                ambiguity.ambiguity_type, ambiguity_values, _AMBIGUITY_SYNONYMS, fallback
            )
    conflict_values = [str(e["key"]) for e in get_value_lists().get("conflict_type", [])]
    if conflict_values:
        fallback = (
            "between_requirements"
            if "between_requirements" in conflict_values
            else conflict_values[0]
        )
        for conflict in analysis.conflicts:
            conflict.conflict_type = _normalize_enum(
                conflict.conflict_type, conflict_values, _CONFLICT_SYNONYMS, fallback
            )
    priorities = [str(e["key"]) for e in get_value_lists().get("priority", [])]
    if priorities:
        fallback = "should" if "should" in priorities else priorities[0]
        for analyzed in analysis.analyzed_requirements:
            analyzed.priority = _normalize_enum(
                analyzed.priority, priorities, _PRIORITY_SYNONYMS, fallback
            )


def _normalize_analyst_links(analysis: AnalystOutput, known: Known) -> None:
    """Drop link refs whose target kind the trace law doesn't allow for
    that field — a model citing a latent_need in concerns is over-citing.
    AR derived_from is normalized SEPARATELY after RAW items are in `known`, and
    `concerns` after the analyzed requirements are (`_normalize_concerns`)."""
    for latent in analysis.latent_needs:
        latent.involves = _keep_valid(latent.involves, known, _PERSONA)
    for ar in analysis.analyzed_requirements:
        ar.involves = _keep_valid(ar.involves, known, _PERSONA)
    for conflict in analysis.conflicts:
        conflict.involves = _keep_valid(conflict.involves, known, _PERSONA)


def _normalize_concerns(analysis: AnalystOutput, known: Known) -> None:
    """Drop the `concerns` that name no requirement. Run once the analyzed requirements of this
    pass are written: an assumption or an issue is usually about one of them, by its ref."""
    for assumption in analysis.assumptions:
        assumption.concerns = _keep_valid(assumption.concerns, known, _REQ_LEVEL)
    for ambiguity in analysis.ambiguity_issues:
        ambiguity.concerns = _keep_valid(ambiguity.concerns, known, _REQ_LEVEL)
    for conflict in analysis.conflicts:
        conflict.concerns = _keep_valid(conflict.concerns, known, _REQ_LEVEL)


def _keep_valid[RefT: str | ItemLink](
    references: list[RefT],
    known: Known,
    valid_kinds: frozenset[str],
) -> list[RefT]:
    kept = [ref for ref in references if known.get(_key_of(ref), {}).get("kind") in valid_kinds]
    dropped = [_key_of(ref) for ref in references if ref not in kept]
    if dropped:
        logger.warning(
            "analyst link refs filtered",
            dropped=dropped,
            valid_kinds=sorted(valid_kinds),
        )
    return kept


@safe_node
def analyst_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
    runnable_config = config or {}
    interviewees = _interviewees(sink, state)
    state = _merged(state, interviewees)
    _close_what_the_user_settled(sink, state)
    known = _known_of(sink, state)

    personas = [sink.read_item(entry["item_id"]) for entry in state["personas"]]
    held = {
        str(persona["key"]): sink.read_items(_transcript_of(state, sink, persona)[0]["artifact_id"])
        for persona in personas
    }
    transcript_rendered, new_messages = _transcripts_for_analysis(state, held)
    plan_record = sink.read_artifact(state["project_id"], "elicitation_plan")
    topics = ""
    plan_topic_values: list[str] = []
    if plan_record is not None:
        plan_topics = cast("dict[str, list[str]]", plan_record["content"])["topics"]
        plan_topic_values = list(plan_topics)
        topics = "\n".join(plan_topics)

    analysis_record = sink.read_artifact(state["project_id"], "requirements_analysis")
    every_item = (
        sink.read_items(analysis_record["artifact_id"]) if analysis_record is not None else []
    )
    # What the user had taken out is not read as part of the analysis again.
    removed = state.get("taken_out") or {}
    taken_out = [item for item in every_item if str(item["key"]) in removed]
    current_items = [item for item in every_item if str(item["key"]) not in removed]
    current_keys: dict[str, dict[str, Any]] = {
        str(entry["key"]): dict(entry) for entry in current_items
    }
    current_lines = prompt_views(current_items) if current_items else "(empty)"
    # A pass names the items that stand, not only those it writes itself.
    known |= _refs_of(current_items)

    asked_of_the_user = _open_requests(state, runnable_config, ledger.ANALYST)
    earlier_record = sink.read_artifact(state["project_id"], "requirements_analysis")
    earlier_frame = None if earlier_record is None else dict(earlier_record["content"])
    earlier_items = live_items(sink, earlier_record)
    own_decisions = _decisions_of(state, "checkpoint_analysis")
    analysis: AnalystOutput = _invoke(
        "analyst",
        runnable_config,
        AnalystOutput,
        {
            "output_language": _language(cfg),
            "idea": str(state.get("initial_intent") or ""),
            "topics": topics,
            "personas": prompt_views(personas),
            "transcripts": str(transcript_rendered),
            "current_analysis": current_lines,
            "directive": _instruction(
                _decided_earlier(state),
                own_decisions,
                _directive_for(state, runnable_config, "checkpoint_analysis", ANALYSIS_STEPS),
                _own_work(sink, analysis_record, taken_out),
                ledger.listing(asked_of_the_user),
                _decided_elsewhere(state, own_decisions),
            ),
        },
    )

    if analysis_record is not None:
        analysis_ref = sink.update_artifact_content(
            analysis_record["artifact_id"],
            {
                "key_findings": analysis.key_findings,
                "open_questions": analysis.open_questions,
            },
        )
        artifact_id: str = str(analysis_ref["artifact_id"])
        _set_summary(sink, artifact_id, analysis.summary)
    else:
        created = sink.create_artifact(
            state["project_id"],
            "requirements_analysis",
            title="Requirements analysis",
            content={
                "key_findings": analysis.key_findings,
                "open_questions": analysis.open_questions,
            },
            summary=analysis.summary,
        )
        artifact_id = str(created["artifact_id"])

    refs: dict[str, list[dict[str, Any]]] = {
        "raw_requirements": [],
        "analyzed_requirements": [],
        "latent_needs": [],
        "assumptions": [],
        "ambiguities": [],
        "conflicts": [],
    }

    def write(
        kind: str,
        draft: Any,
        content: dict[str, Any],
        slot: str,
    ) -> dict[str, Any]:
        """Write one item of the response, or rewrite one the analysis already holds.

        The prompt asks the model to name an item it already wrote by its key when it only changes
        a lifecycle field; that is an update of that item, never a second copy of it.
        """
        existing = current_keys.get(str(draft.ref))
        if existing is not None and str(existing["kind"]) == kind:
            try:
                item = dict(
                    sink.update_item_content(
                        str(existing["item_id"]),
                        content,
                        reason="rework",
                        by_user=False,
                        expected_version=int(str(existing["version"])),
                    )
                )
            except StaleItemError as exc:
                raise RunLimitError("item_conflict", str(exc)) from exc
        else:
            item = dict(sink.add_item(artifact_id, kind, content, ref=draft.ref))
        known[str(draft.ref)] = item
        known[str(item["key"])] = item
        refs[slot].append(item)
        return item

    _normalize_raw_topics(analysis, plan_topic_values)
    _normalize_analyst_enums(analysis)
    _normalize_analyst_links(analysis, known)
    _normalize_analyzed_quality(analysis)

    _keep_issue_keys(analysis, earlier_items)
    _respect_the_analysis_of_the_user(
        sink,
        state,
        analysis,
        known,
        ledger.claimed(analysis.requests, asked_of_the_user),
        taken_out,
    )
    _keep_the_decided_of_the_analysis(
        sink, analysis, current_items, ledger.reached(analysis.requests, asked_of_the_user)
    )
    _hold_the_issues(sink, state, runnable_config, analysis, current_keys)
    for draft in analysis.raw_requirements:
        item = write(
            "raw_requirement",
            draft,
            draft.model_dump(
                mode="json", exclude={"ref", "supersedes", "stated_by", "evidenced_by"}
            ),
            "raw_requirements",
        )
        _link_each(sink, item["item_id"], "stated_by", known, [draft.stated_by])
        _evidence_links(sink, item["item_id"], known, draft.evidenced_by)
        _supersede_each(sink, current_keys, item["item_id"], draft.supersedes)

    analysis.latent_needs = _grounded_latent_needs(
        sink, analysis.latent_needs, str(state.get("initial_intent") or ""), current_keys
    )
    for latent in analysis.latent_needs:
        item = write(
            "latent_need",
            latent,
            latent.model_dump(
                mode="json", exclude={"ref", "supersedes", "evidenced_by", "involves"}
            ),
            "latent_needs",
        )
        _evidence_links(sink, item["item_id"], known, latent.evidenced_by)
        _link_each(sink, item["item_id"], "involves", known, latent.involves)
        _supersede_each(sink, current_keys, item["item_id"], latent.supersedes)

    # AR derived_from is normalized here — after RAW items are in `known`:
    # the model may cite a latent_need it promoted; the trace law only
    # allows derived_from between analyzed_requirement and raw_requirement
    # or latent_need, and a ref of any other kind is dropped (logged).
    for analyzed_draft in analysis.analyzed_requirements:
        analyzed_draft.derived_from = _keep_valid(analyzed_draft.derived_from, known, _AR_OR_RAW)

    for analyzed_draft in analysis.analyzed_requirements:
        item = write(
            "analyzed_requirement",
            analyzed_draft,
            analyzed_draft.model_dump(
                mode="json", exclude={"ref", "supersedes", "derived_from", "involves"}
            ),
            "analyzed_requirements",
        )
        _link_each(sink, item["item_id"], "derived_from", known, analyzed_draft.derived_from)
        _link_each(sink, item["item_id"], "involves", known, analyzed_draft.involves)
        _supersede_each(sink, current_keys, item["item_id"], analyzed_draft.supersedes)
        _keep_the_sources_of_the_replaced(sink, artifact_id, item, analyzed_draft.supersedes, known)

    _normalize_concerns(analysis, known)
    for assumption in analysis.assumptions:
        _keep_the_decision(current_keys, assumption)
        item = write(
            "assumption",
            assumption,
            assumption.model_dump(mode="json", exclude={"ref", "supersedes", "concerns"}),
            "assumptions",
        )
        _link_each(sink, item["item_id"], "concerns", known, assumption.concerns)
        _supersede_each(sink, current_keys, item["item_id"], assumption.supersedes)

    for ambiguity in analysis.ambiguity_issues:
        content = ambiguity.model_dump(
            mode="json", exclude={"ref", "supersedes", "concerns", "resolved_by", "user_words"}
        )
        item = write("ambiguity_issue", ambiguity, content, "ambiguities")
        _link_each(sink, item["item_id"], "concerns", known, ambiguity.concerns)
        if ambiguity.resolved_by is not None:
            _link_each(sink, item["item_id"], "resolved_by", known, [ambiguity.resolved_by])
        _supersede_each(sink, current_keys, item["item_id"], ambiguity.supersedes)

    for conflict in analysis.conflicts:
        content = conflict.model_dump(
            mode="json",
            exclude={"ref", "supersedes", "concerns", "involves", "resolved_by", "user_words"},
        )
        item = write("conflict", conflict, content, "conflicts")
        _link_each(sink, item["item_id"], "concerns", known, conflict.concerns)
        _link_each(sink, item["item_id"], "involves", known, conflict.involves)
        if conflict.resolved_by is not None:
            _link_each(sink, item["item_id"], "resolved_by", known, [conflict.resolved_by])
        _supersede_each(sink, current_keys, item["item_id"], conflict.supersedes)

    withdrawn = _withdraw_from_the_analysis(sink, state, runnable_config, analysis, current_items)

    idea = str(state.get("initial_intent") or "")
    gaps = _needs_of_the_idea_without_requirement(
        [item for item in sink.read_items(artifact_id) if str(item["key"]) not in withdrawn], idea
    )

    def carry(gaps: list[ItemRecord]) -> None:
        """One more call, named by key: the analysis must carry every need of the idea into an
        analyzed requirement, or the specification has nothing to trace it to."""
        if not gaps:
            return
        follow_up: AnalystOutput = _invoke(
            "analyst",
            runnable_config,
            AnalystOutput,
            {
                "output_language": _language(cfg),
                "idea": idea,
                "topics": topics,
                "personas": prompt_views(personas),
                "transcripts": str(transcript_rendered),
                "current_analysis": prompt_views(
                    live_items(
                        sink, sink.read_artifact(state["project_id"], "requirements_analysis")
                    )
                ),
                "directive": _promotion_directive(gaps),
            },
        )
        _normalize_analyst_enums(follow_up)
        _normalize_analyzed_quality(follow_up)
        gap_keys = {str(entry["key"]) for entry in gaps}
        for entry in gaps:
            known[str(entry["key"])] = dict(entry)
        for analyzed_draft in follow_up.analyzed_requirements:
            analyzed_draft.derived_from = [
                ref for ref in analyzed_draft.derived_from if _key_of(ref) in gap_keys
            ]
            if not analyzed_draft.derived_from or analyzed_draft.ref in current_keys:
                continue
            item = write(
                "analyzed_requirement",
                analyzed_draft,
                analyzed_draft.model_dump(
                    mode="json", exclude={"ref", "supersedes", "derived_from", "involves"}
                ),
                "analyzed_requirements",
            )
            _link_each(sink, item["item_id"], "derived_from", known, analyzed_draft.derived_from)
            _link_each(sink, item["item_id"], "involves", known, analyzed_draft.involves)
        _settle_needs_of_the_idea(sink, artifact_id, idea)

    carry(gaps)

    unresolved = [
        issue
        for issue in analysis.conflicts
        if issue.status == "open" and not issue.proposed_resolutions
    ]
    needs_interviews = bool(unresolved) and _may_rework(
        sink, state, runnable_config, len(unresolved), cfg.parameters.max_iterations
    )
    # Messages that are new since the last analysis are a round that was held: what the user
    # left to the interviewees has had it, and is theirs to be asked about again.
    round_held = bool(new_messages)
    asks = _hold_the_questions_to_one_round(analysis, state, round_held=round_held)
    # The pass that writes the answers of the user into the analysis goes on to their review: it
    # does not send the interviews back by itself.
    needs_interviews = needs_interviews and not _answering(state, "ask_analysis")
    _tell_user(sink, analysis)
    _say_what_is_new(sink, state, personas, new_messages)
    now = sink.read_artifact(state["project_id"], "requirements_analysis")
    answered = _answered(
        sink,
        state,
        analysis.requests,
        asked_of_the_user,
        _changes(earlier_items, live_items(sink, now), known),
        now is not None and earlier_frame != now["content"],
        _not_asked(state, runnable_config, sink, asked_of_the_user),
        written=known,
        earlier=earlier_items,
    )
    closed = _close_what_was_applied(
        sink, state, asked_of_the_user, answered.get("handled_requests") or {}
    )
    state = _merged(state, closed)
    live = live_items(sink, sink.read_artifact(state["project_id"], "requirements_analysis"))
    sink.add_notes(
        [
            {
                "kind": "finding",
                "text": decided.count_line(
                    live, cfg.output_language, _answered_issues(state, live)
                ),
            }
        ]
    )
    return {
        **answered,
        **closed,
        **({"taken_out": {**removed, **withdrawn}} if withdrawn else {}),
        **interviewees,
        **refs,
        "asked_again": [],
        "interview_only": [],
        "read_messages": [str(entry["key"]) for entries in held.values() for entry in entries],
        "response_analyst_status": "needs_interviews" if needs_interviews else "ok",
        "current_stage": "analysis",
        **_questions_about_open_issues(
            sink,
            state,
            _questions_by_key_of_issue(_review_for(state, "checkpoint_analysis", analysis), known),
            asks=asks,
            language=str(cfg.output_language),
        ),
    }


def _the_analysis_asks(state: Mapping[str, Any], *, round_held: bool) -> bool:
    """Whether this pass of the analysis stops the user with questions. They are one round: a pass
    asks when the user has not stood at the analysis yet, or when a new round of interviews was
    held. What a later pass raises is listed at the review, to be answered or left."""
    return round_held or not any(
        outcome["node"] in {"ask_analysis", "checkpoint_analysis"}
        for outcome in state.get("checkpoint_outcomes", [])
    )


def _hold_the_questions_to_one_round(draft: Any, state: REState, *, round_held: bool) -> bool:
    """Keep the questions of the analyst only on a pass that asks them; returns whether it does."""
    asks = _the_analysis_asks(state, round_held=round_held)
    if asks:
        _ask_once_a_round(draft, state, "ask_analysis", round_held=round_held)
    elif draft.review is not None:
        draft.review.questions = []
    return asks


def _answering(state: Mapping[str, Any], ask_node: str) -> bool:
    """Whether the step at work is the one the answers at `ask_node` sent the run back to."""
    outcomes = state.get("checkpoint_outcomes", [])
    return bool(outcomes) and outcomes[-1]["node"] == ask_node


def _questions_about_open_issues(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    update: dict[str, Any],
    *,
    asks: bool,
    language: str,
) -> dict[str, Any]:
    """The review of an analysis with the questions the user can answer to some effect, one about
    every open issue as far as there is room.

    A question of the agent that is about no issue the user has still to decide is not asked. An
    open issue that no question is about gets one made from the issue itself: whatever the agents
    write, the user can settle a point by choosing, and the server closes it with that choice. A
    point left to the interviewees went to them before this pass, so one that is still open is the
    user's again. A point the user answered is not asked again. A pass that only writes the
    answers in asks nothing (`asks` false): the points it raised are listed at the review."""
    if not asks:
        return update
    record = sink.read_artifact(state["project_id"], "requirements_analysis")
    live = live_items(sink, record)
    done = set(state.get("settled_issues") or {}) | _answered_issues(state, live)
    waiting = [entry for entry in decided.open_issues(live) if str(entry["key"]) not in done]
    asking = {str(entry["key"]) for entry in waiting}
    briefs = dict(update.get("review_briefs", state.get("review_briefs", {})))
    brief = briefs.get("checkpoint_analysis")
    kept: list[dict[str, Any]] = []
    # A brief that this pass did not write is of an earlier pass, and was judged then.
    for question in (brief or {}).get("questions") or [] if "review_briefs" in update else []:
        if str(question.get("issue") or "") in asking:
            kept.append(question)
        else:
            _report_dropped(
                sink,
                f'Not asked: "{question.get("prompt", "")}" settles no open point that waits for '
                "you.",
            )
    covered = {str(question["issue"]) for question in kept}
    for entry in sorted(waiting, key=_urgency):
        if len(kept) >= review.MAX_QUESTIONS:
            break
        if str(entry["key"]) in covered:
            continue
        content = entry["content"]
        kept.append(
            review.open_point_question(
                str(entry["key"]),
                str(content.get("title") or entry["key"]),
                content.get("interpretations") or content.get("proposed_resolutions") or [],
                language,
                asked=str(content.get("clarifying_question") or ""),
            )
        )
    if brief is None:
        if not kept:
            return update
        brief = {"prompt": "", "options": []}
    briefs["checkpoint_analysis"] = {**brief, "questions": kept}
    return {**update, "review_briefs": briefs}


def _answered_issues(state: Mapping[str, Any], items: Sequence[Mapping[str, Any]]) -> set[str]:
    """The issues the user answered in their own words, and those that replace one of them under
    the same title: none of them is asked again."""
    typed = state.get("typed_points") or {}
    if not typed:
        return set()
    return set(decided.settled_by_the_user(items, typed))


def _close_what_was_applied(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    asked: Sequence[ledger.Request],
    handled: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    """Close each issue whose typed answer this pass carried out, with that answer: a step that
    says it applied an answer leaves no point of it open."""
    done = {
        " ".join(request.text.split())
        for request in asked
        if (handled.get(request.key) or {}).get("action") in {"applied", "already_met"}
    }
    found = {
        issue: line for issue, line in (state.get("typed_points") or {}).items() if line in done
    }
    if not found:
        return {}
    settled = {**(state.get("settled_issues") or {}), **found}
    _close_what_the_user_settled(sink, {**state, "settled_issues": settled})
    return {"settled_issues": settled}


def _urgency(issue: Mapping[str, Any]) -> tuple[int, int, int]:
    """The order in which open issues are asked: conflicts first, the most severe first, then in
    the order they were written."""
    severity = {"high": 0, "medium": 1}.get(str(issue["content"].get("severity")), 2)
    return (int(issue["kind"] != "conflict"), severity, _number_of(str(issue["key"])))


def _transcripts_for_analysis(
    state: Mapping[str, Any], held: Mapping[str, list[ItemRecord]]
) -> tuple[str, list[ItemRecord]]:
    """The interviews as the analyst reads them, and the messages that are new since the latest
    analysis. A pass that comes back is told which ones those are: shown every message alike, it
    could not tell a round that was held from one that was not."""
    read = set(state.get("read_messages") or [])
    new = [
        entry
        for entries in held.values()
        for entry in entries
        if read and str(entry["key"]) not in read
    ]
    marked = {str(entry["key"]) for entry in new}
    lines = [
        line for key, entries in held.items() for line in transcript_lines(key, entries, new=marked)
    ]
    if not lines:
        return "(no interviews yet)", new
    if read:
        lines.insert(
            0,
            f"{len(new)} message(s) are new since the latest analysis, marked (new)."
            if new
            else "No message is new since the latest analysis: no interview was held after it.",
        )
    return "\n".join(lines), new


def _say_what_is_new(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    personas: Sequence[ItemRecord],
    new: Sequence[ItemRecord],
) -> None:
    """On a later analysis, say who answered since the one before."""
    if state.get("read_messages"):
        sink.add_notes([{"kind": "finding", "text": _new_answers_line(personas, new)}])


def _new_answers_line(personas: Sequence[ItemRecord], new: Sequence[ItemRecord]) -> str:
    """Who answered since the latest analysis, counted by the code."""
    answered = [str(entry["content"].get("speaker")) for entry in new]
    names = [
        str(persona["content"].get("name", persona["key"]))
        for persona in personas
        if str(persona["key"]) in answered
    ]
    if not names:
        return "No new interview answer came in since the last analysis."
    total = sum(speaker != INTERVIEWER_KEY for speaker in answered)
    return (
        f"Since the last analysis: {total} new answer(s) from {len(names)} of "
        f"{len(personas)} interviewee(s): {', '.join(names)}."
    )


# The steps the run keeps for what follows the interviews: the analyst, its questions, the pass
# that writes the answers in and the review; the specification with its questions, its check, one
# repair and its review; the backlog manager and the validator.
AFTER_INTERVIEW_STEPS = 14


def _steps_left(config: Mapping[str, Any]) -> int | None:
    """The steps the run may still take, None when no limit is known (a run outside the API)."""
    steps_left = _configurable(config).get("steps_left")
    return None if steps_left is None else int(steps_left())


def _interview_budget_spent(state: REState, config: Mapping[str, Any]) -> bool:
    """Whether the interview of this persona must end now so that the others, the analysis and the
    specification still fit in the steps of the run: each persona still to come keeps one turn."""
    left = _steps_left(config)
    if left is None:
        return False
    still_to_come = len(state["personas"]) - int(state["active_persona_index"]) - 1
    return left < AFTER_INTERVIEW_STEPS + 2 * max(0, still_to_come) + 2


def _may_rework(
    sink: ArtifactSink, state: REState, config: Mapping[str, Any], open_count: int, limit: int
) -> bool:
    """Whether open conflicts may send the interviews back once more. When the run has held them
    again as often as it allows, the conflicts go to the review of the analysis instead, and the
    user is told (runtime.md §7: a loop limit does not fail a run, it goes on with what it has)."""
    reworks = _elicitation_reworks(state, config)
    left = _steps_left(config)
    # One more round asks every persona at least once and then runs the analysis again.
    room = left is None or left >= AFTER_INTERVIEW_STEPS + 2 * len(state["personas"]) + 2
    if reworks < limit and room:
        return True
    _report_dropped(
        sink,
        f"{open_count} conflict(s) are still open after {reworks} more round(s) of interviews; "
        "they go to the review of the analysis.",
        reworks=reworks,
    )
    return False


def _elicitation_reworks(state: REState, config: Mapping[str, Any]) -> int:
    """How many times this run sent the interviews back for open issues of the analysis."""
    sink = _directive_sink(config)
    count = 0
    for directive_id in state["rework_directives"]:
        record = sink.read_directive(directive_id)
        if (
            record is not None
            and record["kind"] == "rework"
            and record["target_node"] == "interviewer"
        ):
            count += 1
    return count


def _rework_items(
    sink: ArtifactSink, state: REState, open_issues: list[dict[str, Any]]
) -> list[DirectiveItem]:
    """The items a rework directive refers to: the open issues that caused it (`about`) and the
    personas that those issues involve, to interview again (`addressed_to`)."""
    items: list[DirectiveItem] = [
        {"item_id": str(issue["item_id"]), "role": "about"} for issue in open_issues
    ]
    catalog = sink.read_artifact(state["project_id"], "persona_catalog")
    if catalog is None:
        return items
    personas = {
        entry["key"]: str(entry["item_id"]) for entry in sink.read_items(catalog["artifact_id"])
    }
    involved = dict.fromkeys(
        key
        for issue in open_issues
        for link in issue["links"]
        if link["link_type"] == "involves"
        for key in link["targets"]
    )
    items += [
        {"item_id": personas[key], "role": "addressed_to"} for key in involved if key in personas
    ]
    return items


def _just_left_to_interviewees(state: Mapping[str, Any]) -> set[str]:
    """The issues that the answers which sent the run here left to the interviewees."""
    outcomes = state.get("checkpoint_outcomes", [])
    if not outcomes or outcomes[-1]["node"] != "ask_analysis":
        return set()
    return {str(key) for key in outcomes[-1].get("to_interviews", [])}


def _people_behind(
    sink: ArtifactSink, state: Mapping[str, Any], issues: Sequence[Mapping[str, Any]]
) -> list[str]:
    """The interviewees an issue is between, or who want the requirements it is about. Empty, which
    is everyone, when one of the issues names nobody."""
    record = sink.read_artifact(state["project_id"], "requirements_analysis")
    items = {str(item["key"]): item for item in live_items(sink, record)}
    interviewees = {str(entry["key"]) for entry in state.get("personas", [])}

    def targets(item: Mapping[str, Any], link_type: str) -> list[str]:
        return [
            str(target)
            for link in item["links"]
            if link["link_type"] == link_type
            for target in link["targets"]
        ]

    found: dict[str, None] = {}
    for issue in issues:
        behind = targets(issue, "involves") + [
            person
            for key in targets(issue, "concerns")
            if key in items
            for person in targets(items[key], "involves")
        ]
        behind = [key for key in behind if key in interviewees]
        if not behind:
            return []
        found.update(dict.fromkeys(behind))
    return list(found)


@safe_node
def rework_elicitation_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """The control node behind `analyst --not OK-->` (mapping §2.1).

    Gathers the open issues of the requirements analysis and records a rework
    directive for the interviewer; every later round of the interview appends
    to the same artifacts (the state gains the directive id only).
    """
    sink = _sink(config or {})
    analysis = sink.read_artifact(state["project_id"], "requirements_analysis")
    open_issues = [dict(entry) for entry in decided.open_issues(live_items(sink, analysis))]
    left = _just_left_to_interviewees(state)
    ask: list[str] = []
    if left:
        open_issues = [entry for entry in open_issues if str(entry["key"]) in left]
        ask = _people_behind(sink, state, open_issues)

    if open_issues:
        listing = "; ".join(
            f"{entry['key']} ({entry['content'].get('description', '')})" for entry in open_issues
        )
        instruction = f"Interview the stakeholders again to settle the open issues: {listing}."
    else:
        instruction = "Interview the stakeholders again to gather more evidence."
    directive_id = _directive_sink(config or {}).create_directive(
        _run_id(config or {}),
        "rework",
        target_node="interviewer",
        iteration=int(state["iteration_count"]),
        instruction=instruction,
        items=_rework_items(sink, state, open_issues),
        ask=ask,
    )
    return {"rework_directives": [directive_id], "current_stage": "rework_planning"}


def _normalize_engineer_quality(draft: EngineerOutput) -> None:
    """quality_category is an optional enum (value list): a model value outside
    the list becomes None — same normalization the analyst already applies."""
    allowed = frozenset(
        str(entry["key"]) for entry in get_value_lists().get("quality_category", [])
    )
    if not allowed:
        return
    for spec_draft in draft.requirements:
        if spec_draft.quality_category and str(spec_draft.quality_category) not in allowed:
            logger.warning(
                "engineer quality_category normalized",
                ref=str(spec_draft.ref),
                dropped=str(spec_draft.quality_category),
            )
            spec_draft.quality_category = None


def _analyzed_requirements_behind(analysis_items: Sequence[ItemRecord]) -> dict[str, list[str]]:
    """For each latent need and assumption of the analysis, the analyzed requirements that carry
    it: the ones derived from the need, and the ones the assumption concerns."""
    analyzed = {
        entry["key"]
        for entry in analysis_items
        if entry["kind"] == "analyzed_requirement" and entry["review_status"] != "superseded"
    }
    promoted: dict[str, list[str]] = {}
    for entry in analysis_items:
        if entry["review_status"] == "superseded":
            continue
        for link in entry["links"]:
            if entry["kind"] == "analyzed_requirement" and link["link_type"] == "derived_from":
                for target in link["targets"]:
                    promoted.setdefault(str(target), []).append(entry["key"])
            elif entry["kind"] == "assumption" and link["link_type"] == "concerns":
                promoted.setdefault(entry["key"], []).extend(
                    str(target) for target in link["targets"] if str(target) in analyzed
                )
    return promoted


def _normalize_engineer_derived_from(
    sink: ArtifactSink,
    draft: EngineerOutput,
    known: Known,
    analysis_items: Sequence[ItemRecord],
) -> None:
    """Keep derived_from lawful: only analyzed_requirement refs.

    The trace law allows derived_from only between spec_requirement and analyzed_requirement. The
    engineer reads the latent needs and the assumptions as well and cites one it builds on; a
    latent need that the analysis promoted is reached through the analyzed requirements derived
    from it, and an assumption through the analyzed requirements it concerns, so the cited item is
    replaced by them. A need that no analyzed requirement carries is dropped, and the step
    says so; a requirement left with no analyzed requirement fails the trace check honestly.

    A source that the analysis replaced is the one that stands in its place: the engineer reads
    the key in the history of the analysis and names it. Its quotes were of the old words, so
    they are not kept.
    """
    promoted = _analyzed_requirements_behind(analysis_items)
    successors = _successors(analysis_items)
    replaced = {
        str(entry["key"]) for entry in analysis_items if entry["review_status"] == "superseded"
    }
    for spec_draft in draft.requirements:
        lawful: list[LinkRef] = []
        for cited in spec_draft.derived_from:
            ref, key = cited, _key_of(cited)
            if key in replaced and key in successors:
                ref = key = successors[key]
            kind = None if key in replaced else known.get(key, {}).get("kind")
            if kind == "analyzed_requirement":
                carried: list[LinkRef] = [ref]
            elif kind in {"latent_need", "assumption"} and promoted.get(key):
                carried = list(promoted[key])
            else:
                _report_dropped(
                    sink,
                    f"The requirement {spec_draft.ref} cites {key} as its source, which is not a "
                    "standing analyzed requirement and was not made into one, so the link was "
                    "left out.",
                    requirement=str(spec_draft.ref),
                    key=key,
                )
                continue
            for source in carried:
                if all(_key_of(source) != _key_of(seen) for seen in lawful):
                    lawful.append(source)
        spec_draft.derived_from = lawful


def _with_the_replaced(sink: ArtifactSink, record: ArtifactRecord | None) -> list[ItemRecord]:
    """The items of an artifact with those that were replaced."""
    return [] if record is None else sink.read_items(str(record["artifact_id"]))


def live_items(sink: ArtifactSink, record: ArtifactRecord | None) -> list[ItemRecord]:
    """The items of an artifact without the superseded history.

    A superseded item is what a requirement used to say: judging it, or writing it again, would
    work on a row no reader of the present document sees.
    """
    if record is None:
        return []
    items = sink.read_items(str(record["artifact_id"]))
    return [item for item in items if item["review_status"] != "superseded"]


def _title_of(item: Mapping[str, Any]) -> str:
    """The title of an item as a value to compare: case and spacing do not make another item."""
    content = item.get("content")
    title = content.get("title") if isinstance(content, Mapping) else None
    return " ".join(str(title or "").split()).casefold()


def _successors(items: Sequence[ItemRecord]) -> dict[str, str]:
    """The key of each replaced item, mapped to the live item that replaced it, followed to the end
    of the chain (a requirement replaced twice maps to the one that stands now)."""
    replaced_by = {
        str(target): str(item["key"])
        for item in items
        for link in item["links"]
        if link["link_type"] == "supersedes"
        for target in link["targets"]
    }
    live = {str(item["key"]) for item in items if item["review_status"] != "superseded"}
    result: dict[str, str] = {}
    for old, first in replaced_by.items():
        new, seen = first, {old}
        while new in replaced_by and new not in seen:
            seen.add(new)
            new = replaced_by[new]
        if new in live:
            result[old] = new
    return result


def _keep_the_sources_of_the_replaced(
    sink: ArtifactSink,
    artifact_id: str,
    item: Mapping[str, Any],
    replaced: Sequence[str],
    known: Known,
) -> None:
    """An analyzed requirement that names no source and replaces others rests on what they
    rested on: it is derived from their sources, or from what stands in the place of those, and
    each link says where it comes from."""
    if any(
        link["link_type"] == "derived_from" for link in sink.read_item(item["item_id"])["links"]
    ):
        return
    standing = sink.read_items(artifact_id)
    successors = _successors(standing)
    sources: dict[str, str] = {}
    for old in standing:
        if str(old["key"]) not in replaced or old["kind"] != "analyzed_requirement":
            continue
        for link in old["links"]:
            if link["link_type"] != "derived_from":
                continue
            for target in map(str, link["targets"]):
                key = successors.get(target, target)
                if known.get(key, {}).get("kind") in _AR_OR_RAW:
                    sources.setdefault(key, str(old["key"]))
    if not sources:
        return
    for key, old_key in sources.items():
        _add_link(
            sink,
            source_id=item["item_id"],
            target_id=known[key]["item_id"],
            link_type="derived_from",
            note=f"Kept from {old_key}, which this requirement replaces.",
        )
    sink.add_notes(
        [
            {
                "kind": "finding",
                "text": f"{item['key']} names no source, so it keeps those of "
                f"{', '.join(dict.fromkeys(sources.values()))}, which it replaces.",
            }
        ]
    )


_QUOTED = re.compile(r'["\u201c]([^"\u201d]{3,})["\u201d]')
_IDEA_QUOTE_WORDS = 2


def _quotes_the_idea(reasoning: str, idea: str) -> bool:
    """Whether the reasoning quotes, in double quotes, a run of at least two words of the idea."""
    folded = " ".join(idea.split()).casefold()
    return any(
        len(quote.split()) >= _IDEA_QUOTE_WORDS and " ".join(quote.split()).casefold() in folded
        for quote in _QUOTED.findall(reasoning)
    )


def _needs_of_the_idea_without_requirement(
    items: Sequence[ItemRecord], idea: str
) -> list[ItemRecord]:
    """The latent needs that quote the idea and that no analyzed requirement is derived from,
    whatever disposition the analyst gave them: a need marked promoted with nothing derived from
    it is not promoted."""
    carried = {
        str(target)
        for entry in items
        if entry["kind"] == "analyzed_requirement" and entry["review_status"] != "superseded"
        for link in entry["links"]
        if link["link_type"] == "derived_from"
        for target in link["targets"]
    }
    return [
        entry
        for entry in items
        if entry["kind"] == "latent_need"
        and entry["review_status"] != "superseded"
        and entry["content"].get("disposition") != "dismissed"
        and entry["key"] not in carried
        and _quotes_the_idea(str(entry["content"].get("reasoning") or ""), idea)
    ]


def _promotion_directive(gaps: Sequence[ItemRecord]) -> str:
    listed = "\n".join(f"- {entry['key']}: {entry['content'].get('title')}" for entry in gaps)
    return (
        "These needs of the idea have no analyzed requirement derived from them, so the "
        "specification cannot build on them:\n"
        f"{listed}\n"
        "For each, write the analyzed requirement derived from it, and set the disposition of the "
        "need to promoted. Return nothing else."
    )


def _settle_needs_of_the_idea(sink: ArtifactSink, artifact_id: str, idea: str) -> None:
    """After the analysis is written: a need of the idea that is still carried by no analyzed
    requirement is open, whatever the analyst said, and the step says so, because the
    specification builds only on analyzed requirements."""
    for entry in _needs_of_the_idea_without_requirement(sink.read_items(artifact_id), idea):
        if entry["content"].get("disposition") == "promoted":
            sink.update_item_content(
                str(entry["item_id"]),
                {**entry["content"], "disposition": "open"},
                reason="rework",
                by_user=False,
                expected_version=int(entry["version"]),
            )
        _report_dropped(
            sink,
            f"The need '{entry['content'].get('title')}' comes from the idea, and no analyzed "
            "requirement is derived from it, so the specification cannot build on it.",
            ref=str(entry["key"]),
        )


def _grounded_latent_needs(
    sink: ArtifactSink, latent_needs: list[Any], idea: str, current: Mapping[str, Any]
) -> list[Any]:
    """The latent needs that stand on something: messages of the interviews, or the words of the
    idea. A need of the idea that no interviewee spoke about has no message to cite; its reasoning
    quotes the idea instead, and the code checks that the words are the idea's. A new need with
    neither is an inference from nothing, and is left out and reported. A need of the current
    analysis returned to change its lifecycle keeps the grounds it was written with."""
    kept = []
    for latent in latent_needs:
        if (
            latent.evidenced_by
            or str(latent.ref) in current
            or _quotes_the_idea(str(latent.reasoning), idea)
        ):
            kept.append(latent)
            continue
        _report_dropped(
            sink,
            f"The latent need '{latent.title}' was left out: it cites no message of the "
            "interviews and quotes no words of the idea.",
            ref=str(latent.ref),
        )
    return kept


def _refs_of(items: Sequence[ItemRecord]) -> Known:
    """The items by key, as link targets."""
    return {
        str(entry["key"]): {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }
        for entry in items
        if entry["review_status"] != "superseded"
    }


def _follow_replacements(
    sink: ArtifactSink,
    state: REState,
    current: Mapping[str, Mapping[str, Any]],
    drafts: Sequence[Any],
    written: Mapping[str, Mapping[str, Any]],
) -> None:
    """The stories and epics derived from a requirement that this round replaced are derived from
    the requirement that replaced it.

    The replacement is written by the engineer, and the backlog is written after it, by a node that
    only rewrites the stories it is told about: a story it left alone kept pointing at the old
    requirement, and the next validation found a link to a requirement the specification no longer
    held. The link is moved by the code, because which requirement replaced which is a fact the
    engineer already wrote."""
    replaced: dict[str, str] = {}
    for spec_draft in drafts:
        new = written.get(str(spec_draft.ref))
        for old_key in spec_draft.supersedes or []:
            old = current.get(_key_of(old_key))
            if new is not None and old is not None and str(old["item_id"]) != str(new["item_id"]):
                replaced[str(old["item_id"])] = str(new["item_id"])
    if not replaced:
        return
    backlog = sink.read_artifact(state["project_id"], "product_backlog")
    for story in live_items(sink, backlog):
        record = sink.read_item(str(story["item_id"]))
        targets = [
            str(target)
            for link in record["links"]
            if link["link_type"] == "derived_from"
            for target in link["targets"]
        ]
        ids = {key: str(entry["item_id"]) for key, entry in current.items()} | {
            str(entry["key"]): str(entry["item_id"]) for entry in written.values()
        }
        linked = {ids[key] for key in targets if key in ids}
        for target_key in targets:
            target = current.get(target_key)
            if target is None or str(target["item_id"]) not in replaced:
                continue
            sink.remove_link(
                source_id=str(story["item_id"]),
                target_id=str(target["item_id"]),
                link_type="derived_from",
            )
            successor = replaced[str(target["item_id"])]
            if successor not in linked:
                _add_link(
                    sink,
                    source_id=str(story["item_id"]),
                    target_id=successor,
                    link_type="derived_from",
                )
                linked.add(successor)


def write_or_update(  # noqa: PLR0913 - the sink, the artifact, the kind, the words and the ref
    sink: ArtifactSink,
    artifact_id: str,
    kind: str,
    content: dict[str, Any],
    *,
    ref: str,
    current: Mapping[str, Any],
    supersedes: Sequence[str] = (),
    claimed: set[str] | None = None,
    parent_id: str | None = None,
) -> dict[str, Any]:
    """The item a draft stands for: the one it names in the artifact, or a new one.

    A ref that is the key of an item already there is a change to that item, and so is a draft
    that carries the title of one, unless it says it replaces that item: writing either as a new
    row is how one requirement ends up in the document twice, saying two things. `claimed` holds
    the keys that other drafts of the same answer write: a title does not lead to one of them,
    since an item is written once in an answer. A new item is written inside `parent_id`; where
    an item already there sits is not changed here.
    """
    entry = current.get(ref)
    if not isinstance(entry, Mapping) or str(entry.get("kind")) != kind:
        wanted = " ".join(str(content.get("title") or "").split()).casefold()
        entry = next(
            (
                item
                for item in current.values()
                if isinstance(item, Mapping)
                and str(item.get("kind")) == kind
                and _title_of(item) == wanted
                and str(item.get("key")) not in supersedes
                and str(item.get("key")) not in (claimed or ())
            ),
            None,
        )
        if entry is not None and claimed is not None:
            claimed.add(str(entry["key"]))
    if not isinstance(entry, Mapping):
        if parent_id is None:
            return dict(sink.add_item(artifact_id, kind, content, ref=ref))
        return dict(sink.add_item(artifact_id, kind, content, ref=ref, parent_id=parent_id))
    if entry.get("content") == content:
        # The same words again are no change: a new version would say the item changed, and a
        # review that approved it would no longer hold.
        return dict(entry)
    try:
        return dict(
            sink.update_item_content(
                str(entry["item_id"]),
                content,
                reason="rework",
                by_user=False,
                expected_version=int(entry["version"]),
            )
        )
    except StaleItemError as exc:
        raise RunLimitError("item_conflict", str(exc)) from exc


def _one_draft_per_item(
    sink: ArtifactSink, drafts: Sequence[Any], current: Mapping[str, Any]
) -> list[Any]:
    """The drafts of an answer with each standing item written once: of those that name one by its
    key, the last stands, and the step says that the others were not written."""
    last = {
        str(draft.ref): place for place, draft in enumerate(drafts) if str(draft.ref) in current
    }
    kept = []
    for place, draft in enumerate(drafts):
        ref = str(draft.ref)
        if last.get(ref, place) != place:
            _report_dropped(
                sink, f"The answer wrote {ref} twice; only the later one was kept.", item=ref
            )
            continue
        kept.append(draft)
    return kept


# What opens the answers that are added to the idea; the questions in them are an agent's.
CLARIFICATIONS_HEADING = "\n\nClarifications from the user:"


def _every_word_of_the_user(state: Mapping[str, Any], config: Mapping[str, Any]) -> list[str]:
    """What the user said in this run, and what earlier runs kept of what they said. Only what
    follows a question counts of an answer: the question is an agent's. The idea is their words
    too, without the answers that were added to it."""
    earlier = [
        {"feedback": f"{review.ANSWERS_HEADING}\n{line}" if "?" in line else line}
        for line in state.get("earlier_decisions") or []
    ]
    idea = str(state.get("initial_intent") or "").partition(CLARIFICATIONS_HEADING)[0]
    return [
        idea,
        *_said_by_the_user(state, config),
        *withdrawal.words_of_the_user(earlier, []),
    ]


def _typed_whole(state: Mapping[str, Any], config: Mapping[str, Any] | RunnableConfig) -> list[str]:
    """Each thing the user typed in the run, whole: a feedback, a written answer, a message. A
    quote of all of one counts as their words however short it is."""
    written = [
        str(text)
        for outcome in state.get("checkpoint_outcomes", [])
        if not outcome.get("automatic")
        for text in outcome.get("typed") or []
    ]
    return [*written, *_typed_in_messages(state, config)]


def _hold_claims(
    sink: ArtifactSink,
    drafts: Sequence[Any],
    said: Sequence[str],
    stored: Mapping[str, str],
    typed: Sequence[str] = (),
) -> None:
    """Hold each resolution that says the user decided to words the user said. With them, the
    words are written beside it; without them the issue is not settled by it. `stored` is the
    resolution each issue already has, which was judged when it was written."""
    for draft in drafts:
        ref = str(getattr(draft, "ref", "") or getattr(draft, "ambiguity", ""))
        resolution = str(draft.resolution or "")
        if not resolution or stored.get(ref) == resolution:
            continue
        words = decided.quoted(draft.user_words, said, typed)
        if words:
            draft.resolution = f'{resolution} (You said: "{words}")'
        elif decided.claims_the_user(resolution):
            _report_dropped(
                sink,
                f'"{getattr(draft, "title", ref)}" stays open: the answer given for it says that '
                "you decided it, and nothing you said matches that.",
                issue=ref,
            )
            draft.resolution = None
            if hasattr(draft, "status"):
                draft.status = "open"
            if hasattr(draft, "resolution_strategy"):
                draft.resolution_strategy = None


def _keep_issue_keys(analysis: AnalystOutput, standing: Sequence[ItemRecord]) -> None:
    """An issue written again under a new ref, with the title of one that stands and replacing
    nothing else, is that issue: it keeps its key. Under a new key each pass, the point the user
    saw and decided turned into another one."""
    renamed: dict[str, str] = {}
    for kind, drafts in (
        ("ambiguity_issue", analysis.ambiguity_issues),
        ("conflict", analysis.conflicts),
    ):
        by_title = {_title_of(item): str(item["key"]) for item in standing if item["kind"] == kind}
        keys = set(by_title.values())
        taken = {str(draft.ref) for draft in drafts}
        for draft in drafts:
            key = by_title.get(_title_of({"content": {"title": draft.title}}))
            if str(draft.ref) in keys or key is None or key in taken:
                continue
            if set(map(str, draft.supersedes)) - {key}:
                continue
            renamed[str(draft.ref)] = key
            taken.add(key)
            draft.ref, draft.supersedes = key, []
    for request in analysis.requests:
        request.items = [renamed.get(str(ref), ref) for ref in request.items]
    for question in getattr(analysis.review, "questions", None) or []:
        if question.issue in renamed:
            question.issue = renamed[question.issue]


def _keep_the_decision(current: Mapping[str, Mapping[str, Any]], draft: Any) -> None:
    """An assumption that was confirmed or found wrong stays so while it is written with the same
    words, whatever its key: only other words are asked about again."""
    if draft.validation_status != "unverified":
        return
    for item in current.values():
        content = item.get("content") or {}
        status = content.get("validation_status")
        if status in {"confirmed", "invalidated"} and _same_words(
            content.get("statement"), draft.statement
        ):
            draft.validation_status = status
            return


def _latest_words(state: Mapping[str, Any], config: Mapping[str, Any]) -> list[str]:
    """What the user wrote in what sent the step to work: the latest checkpoint, and the latest
    message when it is the newest instruction."""
    typed: list[str] = []
    directives = state.get("rework_directives", [])
    if directives:
        newest = _directive_sink(config).read_directive(directives[-1])
        if newest is not None and newest["kind"] == "intent":
            typed = list(newest.get("said", []))
    return withdrawal.words_of_the_user(state.get("checkpoint_outcomes", [])[-1:], typed)


def _hold_the_issues(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    config: Mapping[str, Any],
    analysis: AnalystOutput,
    current_keys: Mapping[str, Mapping[str, Any]],
) -> None:
    """The issues of an analysis as the user's decisions leave them: one the user decided stays
    settled as they decided it, under whatever key this pass writes it, until their later words
    decide it anew; and no other is settled in their name without their words."""
    record = sink.read_artifact(state["project_id"], "requirements_analysis")
    every = [] if record is None else sink.read_items(str(record["artifact_id"]))
    settled = decided.settled_by_the_user(every, state.get("settled_issues") or {})
    latest = _latest_words(state, config)
    typed = [
        str(text)
        for outcome in state.get("checkpoint_outcomes", [])[-1:]
        for text in outcome.get("typed") or []
    ]
    issues: list[AmbiguityIssueDraft | ConflictDraft] = [
        *analysis.ambiguity_issues,
        *analysis.conflicts,
    ]
    held: list[AmbiguityIssueDraft | ConflictDraft] = []
    for draft in issues:
        replaced = [str(key) for key in draft.supersedes if str(key) in current_keys]
        points = list(dict.fromkeys([str(draft.ref), *replaced]))
        theirs = [key for key in points if key in settled]
        if not theirs:
            continue
        before = settled[theirs[0]]
        words = decided.quoted(draft.user_words, latest, typed)
        if draft.status == "resolved" and words and words.casefold() not in before.casefold():
            continue
        others = [
            key
            for key in points
            if key in current_keys
            and str(current_keys[key]["kind"]) in decided.ISSUE_KINDS
            and key not in settled
        ]
        title = _title_of({"content": {"title": draft.title}})
        # The same point written again: under its key, under its title, or closed again.
        restated = draft.status != "open" or any(
            key == str(draft.ref) or _title_of(current_keys.get(key, {})) == title for key in theirs
        )
        if others or not restated:
            # Joined with a point that is not decided, or another question than the one the user
            # answered: the decided one stands as it is.
            draft.supersedes = [key for key in draft.supersedes if str(key) not in theirs]
            continue
        draft.status, draft.resolution = "resolved", before
        held.append(draft)
    _hold_claims(
        sink,
        [draft for draft in issues if draft not in held],
        _every_word_of_the_user(state, config),
        {key: str(item["content"].get("resolution")) for key, item in current_keys.items()},
        _typed_whole(state, config),
    )


def _replace_older_copies(sink: ArtifactSink, record: ArtifactRecord) -> None:
    """Of the issues that stand under one title, the one written last replaces the others: they
    are one point, and each copy was counted as open on its own. What the user wrote stays."""
    standing = live_items(sink, record)
    theirs = hand.own_items(standing)
    copies: dict[tuple[str, str], list[ItemRecord]] = {}
    for item in standing:
        if item["kind"] in decided.ISSUE_KINDS and _title_of(item):
            copies.setdefault((str(item["kind"]), _title_of(item)), []).append(item)
    for same in copies.values():
        same.sort(key=lambda item: _number_of(str(item["key"])))
        for older in same[:-1]:
            if str(older["key"]) in theirs:
                continue
            if _add_link(
                sink,
                source_id=same[-1]["item_id"],
                target_id=older["item_id"],
                link_type="supersedes",
            ):
                sink.mark_item_superseded(older["item_id"])


def _number_of(key: str) -> int:
    """The number a key ends with, which grows with every item written."""
    number = key.rpartition("-")[2]
    return int(number) if number.isdigit() else 0


def _close_what_the_user_settled(sink: ArtifactSink, state: Mapping[str, Any]) -> None:
    """Close each open issue of the analysis that the user decided, itself or the one it
    replaced, as they decided it. Older copies of a point are replaced first, so that a decision
    taken on one of them reaches the copy that stands."""
    record = sink.read_artifact(state["project_id"], "requirements_analysis")
    if record is None:
        return
    _replace_older_copies(sink, record)
    every = sink.read_items(str(record["artifact_id"]))
    settled = decided.settled_by_the_user(every, state.get("settled_issues") or {})
    for entry in decided.open_issues(live_items(sink, record)):
        resolution = settled.get(str(entry["key"]))
        if resolution is None:
            continue
        try:
            sink.update_item_content(
                str(entry["item_id"]),
                {**entry["content"], "status": "resolved", "resolution": resolution},
                reason="rework",
                by_user=False,
                expected_version=int(entry["version"]),
            )
        except StaleItemError as exc:
            raise RunLimitError("item_conflict", str(exc)) from exc


def _questions_by_key_of_issue(state_update: dict[str, Any], known: Known) -> dict[str, Any]:
    """The review of a step with each question that names an issue by the ref of a draft naming it
    by the key under which it was written."""
    for brief in state_update.get("review_briefs", {}).values():
        for question in brief.get("questions") or []:
            ref = question.get("issue")
            if ref and ref in known:
                question["issue"] = str(known[ref]["key"])
    return state_update


def _close_resolved(
    sink: ArtifactSink,
    analysis_items: Sequence[ItemRecord],
    resolutions: Sequence[ResolutionDraft],
) -> None:
    """The questions this specification answers are closed on the analysis itself.

    An ambiguity left open is a hole the validator reports again in every iteration and a tester
    can never fill, so the requirement that settles it records the decision where the question was
    raised. A question that is not open (already resolved, dismissed, or written by another run) is
    left as it is.
    """
    open_questions: dict[str, ItemRecord] = {
        str(entry["key"]): entry
        for entry in analysis_items
        if entry["kind"] in {"ambiguity_issue", "conflict"}
        and str(entry["content"].get("status")) == "open"
    }
    for resolution in resolutions:
        entry = open_questions.get(str(resolution.ambiguity))
        if entry is None:
            logger.warning(
                "resolution of a question that is not open",
                ambiguity=resolution.ambiguity,
            )
            continue
        try:
            sink.update_item_content(
                str(entry["item_id"]),
                {
                    **entry["content"],
                    "status": "resolved",
                    "resolution": str(resolution.resolution),
                },
                reason="generated",
                by_user=False,
                expected_version=int(entry["version"]),
            )
        except StaleItemError:
            logger.warning(
                "question changed while the step closed it",
                ambiguity=resolution.ambiguity,
            )


def _assumption_views(items: Sequence[ItemRecord]) -> str:
    """The assumptions that stand, as the engineer reads them: one written after the user
    corrected it says so. `items` are those of the analysis with the replaced ones."""
    lines = []
    for item in sorted(items, key=lambda entry: str(entry["key"])):
        if item["kind"] != "assumption" or item["review_status"] == "superseded":
            continue
        view = prompt_view(item)
        if decided.after_a_correction(item, items):
            view["follows_correction"] = True
        lines.append(json.dumps(view, ensure_ascii=False))
    return "\n".join(lines)


@safe_node
def requirement_engineer_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
    _close_what_the_user_settled(sink, state)
    runnable_config = config or {}
    known = _known_of(sink, state)

    analysis_items: list[ItemRecord] = []
    analysis_record = sink.read_artifact(state["project_id"], "requirements_analysis")
    if analysis_record is not None:
        analysis_items = sink.read_items(analysis_record["artifact_id"])
    for entry in analysis_items:
        known[entry["key"]] = {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }

    spec_record = sink.read_artifact(state["project_id"], "requirement_specification")
    spec_items = [] if spec_record is None else sink.read_items(spec_record["artifact_id"])
    current_items = live_items(sink, spec_record)
    current_keys: dict[str, dict[str, Any]] = {
        str(entry["key"]): dict(entry) for entry in current_items
    }
    said_before = {str(entry["key"]): _wording(entry) for entry in current_items}
    # A run saved before the checks kept what they read: it is read now, before this pass writes.
    seen_before: dict[str, Any] = {}
    if state.get("validation_report") and not state.get("checked_spec"):
        seen_before = {
            "checked_spec": spec_snapshot(spec_record, current_items),
            "checked_requests": list(state.get("handled_requests") or {}),
        }
    deleted = _deleted_by_user(sink, spec_record)
    current_lines = prompt_views(current_items) if current_items else "(empty)"

    # The engineer reads what the analysis says now: what was replaced stays in the history, and
    # an issue that was replaced is not open work, whatever status it was left with.
    standing = [entry for entry in analysis_items if entry["review_status"] != "superseded"]
    # Only verified analysis flows back into the law the way analyst.v1 demands.
    verified_lines = prompt_views(standing) if standing else "(none)"

    asked_of_the_user = _open_requests(state, runnable_config, ledger.ENGINEER)
    draft: EngineerOutput = _invoke(
        "requirement_engineer",
        runnable_config,
        EngineerOutput,
        {
            "output_language": _language(cfg),
            "idea": str(state.get("initial_intent") or ""),
            "analyzed_requirements": verified_lines,
            "latent_needs": prompt_views(
                [
                    entry
                    for entry in standing
                    if entry["kind"] == "latent_need"
                    and entry["content"].get("disposition") == "open"
                ]
            )
            or "(none)",
            "assumptions": _assumption_views(analysis_items) or "(none)",
            "conflicts": prompt_views(
                [
                    entry
                    for entry in standing
                    if entry["kind"] == "conflict" and entry["content"].get("status") == "open"
                ]
            )
            or "(none)",
            "open_questions": prompt_views(
                [
                    entry
                    for entry in standing
                    if entry["kind"] in {"ambiguity_issue", "conflict"}
                    and entry["content"].get("status") == "open"
                ]
            )
            or "(none)",
            "current_specification": current_lines,
            "directive": _instruction(
                _decided_earlier(state),
                _decisions_of(state, "checkpoint_analysis"),
                _decisions_of(state, "checkpoint_spec"),
                _directive_for(state, runnable_config, "checkpoint_spec", {"requirement_engineer"}),
                validation_directive(sink, state),
                _withdrawn_so_far(spec_record, spec_items),
                hand.listing(current_items, deleted),
                _their_words(state, runnable_config),
                ledger.listing(asked_of_the_user),
                _decided_elsewhere(
                    state,
                    _decisions_of(state, "checkpoint_analysis"),
                    _decisions_of(state, "checkpoint_spec"),
                ),
            ),
        },
    )

    _normalize_engineer_quality(draft)
    _keep_what_is_built_on(sink, draft.requirements, current_keys)
    withdrawals = _judge_withdrawals(sink, state, runnable_config, draft, spec_items)
    draft.requirements = _respect_the_user(
        sink,
        draft.requirements,
        (current_items, deleted),
        asked=ledger.claimed(draft.requests, asked_of_the_user),
    )
    draft.requirements = _keep_the_decided(
        sink,
        draft.requirements,
        current_items,
        ledger.reached(draft.requests, asked_of_the_user)
        | _flagged_by_the_repair(sink, state, "specification"),
    )
    rework = _hold_the_rework(
        sink, state, draft, current_keys, ledger.claimed(draft.requests, asked_of_the_user)
    )
    _ask_once_a_round(draft, state, "ask_spec")
    new_subjects = _ask_only_to_fix(
        sink,
        draft,
        state,
        {
            *(str(item["key"]) for item in _issues_of_the_rework(sink, state)),
            *(str(item["key"]) for item in decided.open_issues(standing)),
            *(
                key
                for entry in asked_of_the_user
                if ledger.point_of(entry.text) is None
                for key in (entry.keys or (entry.key,))
            ),
        },
    )

    # Gate point 2/3 — spec_type_priority_review: the bounded decision layer
    # (Jev/mock via DECISION_PROVIDER, off by default) reviews every
    # requirement's type and priority; high-confidence answers replace the
    # engineer's, low-confidence ones keep them, very low ones flag review.
    decision_specs: list[DecisionSpec] = []
    for index, spec_draft in enumerate(draft.requirements):
        decision_specs.append(
            DecisionSpec(
                name=f"req_{index + 1:03d}_type",
                kind="choice",
                options=[
                    {"value": "functional", "what": "a behaviour the system does"},
                    {"value": "non_functional", "what": "a quality the system must hold"},
                    {"value": "constraint", "what": "a limit the design must respect"},
                ],
                default=spec_draft.type,
            )
        )
        decision_specs.append(
            DecisionSpec(
                name=f"req_{index + 1:03d}_priority",
                kind="choice",
                options=[
                    {"value": "must", "what": "non-negotiable for launch"},
                    {"value": "should", "what": "important but deferrable"},
                    {"value": "could", "what": "nice to have"},
                    {"value": "wont", "what": "explicitly out of scope this release"},
                ],
                default=spec_draft.priority,
            )
        )
    decision_applied: dict[str, AppliedDecision] = {}
    decision_result = (
        run_decision(
            "spec_type_priority_review",
            {
                "requirements": [
                    {
                        "ref": spec_draft.ref,
                        "title": spec_draft.title,
                        "statement": spec_draft.statement,
                        "llm_type": spec_draft.type,
                        "llm_priority": spec_draft.priority,
                        "acceptance_criteria": spec_draft.acceptance_criteria,
                    }
                    for spec_draft in draft.requirements
                ],
                "scope": draft.scope,
                "out_of_scope": draft.out_of_scope,
            },
            decision_specs,
        )
        if decision_specs
        else None
    )
    if decision_result is not None:
        policy = policy_from_environment()
        for spec in decision_specs:
            decision_applied[spec.name] = apply_confidence_policy(
                decision_result, spec, spec.default, policy
            )
        for index, spec_draft in enumerate(draft.requirements):
            type_choice = decision_applied.get(f"req_{index + 1:03d}_type")
            if type_choice is not None and type_choice.action in {"auto", "applied_unrated"}:
                spec_draft.type = type_choice.chosen
            priority_choice = decision_applied.get(f"req_{index + 1:03d}_priority")
            if priority_choice is not None and priority_choice.action in {
                "auto",
                "applied_unrated",
            }:
                spec_draft.priority = priority_choice.chosen
        _log_decision(
            "requirement_engineer",
            "spec_type_priority_review",
            decision_result,
            list(decision_applied.values()),
            f"{decision_result.provider} reviewed type/priority of "
            f"{len(draft.requirements)} requirement(s)",
        )

    _normalize_engineer_derived_from(sink, draft, known, analysis_items)

    frame = _frame_of(draft, spec_record, spec_items, withdrawals)
    frame_changed = spec_record is None or any(
        spec_record["content"].get(name) != value for name, value in frame.items()
    )
    if spec_record is not None:
        ref = sink.update_artifact_content(spec_record["artifact_id"], frame)
        artifact_id: str = str(ref["artifact_id"])
        _set_summary(sink, artifact_id, draft.summary)
    else:
        created = sink.create_artifact(
            state["project_id"],
            "requirement_specification",
            title="Requirement specification",
            content=frame,
            summary=draft.summary,
        )
        artifact_id = str(created["artifact_id"])

    written: list[dict[str, Any]] = []
    placeholder: dict[str, dict[str, Any]] = {}
    draft.requirements = _one_draft_per_item(sink, draft.requirements, current_keys)
    claimed = {str(entry.ref) for entry in draft.requirements} & current_keys.keys()
    for spec_draft in draft.requirements:
        content = spec_draft.model_dump(
            mode="json",
            exclude={"ref", "supersedes", "derived_from", "depends_on"},
        )
        item = write_or_update(
            sink,
            artifact_id,
            "spec_requirement",
            content,
            ref=str(spec_draft.ref),
            current=current_keys,
            supersedes=spec_draft.supersedes,
            claimed=claimed,
        )
        known[str(spec_draft.ref)] = item
        known[str(item["key"])] = item
        placeholder[spec_draft.ref] = item
        written.append(item)
        _link_each(sink, str(item["item_id"]), "derived_from", known, spec_draft.derived_from)
        _supersede_each(sink, current_keys, str(item["item_id"]), spec_draft.supersedes)
    # depends_on links need every ref → key mapping: attach them after all writes. A requirement
    # may depend on one this round left as it was, so the live ones are known by key too.
    depends_known: Known = {**_refs_of(current_items), **placeholder}
    _link_dependencies(sink, draft.requirements, written, depends_known)
    _follow_replacements(sink, state, current_keys, draft.requirements, placeholder)
    _take_out(sink, state, withdrawals, current_keys, placeholder)

    _hold_claims(
        sink,
        draft.resolutions,
        _every_word_of_the_user(state, runnable_config),
        {},
        _typed_whole(state, runnable_config),
    )
    _close_resolved(sink, analysis_items, [r for r in draft.resolutions if r.resolution])
    _tell_user(sink, draft)
    settled = _answer_the_requests(
        sink,
        draft.requests,
        asked_of_the_user,
        _what_changed(draft.requirements, placeholder, current_keys, withdrawals),
        frame_changed,
        _still_reported(sink, state, asked_of_the_user),
        written=placeholder,
        earlier=current_items,
    )
    return {
        **seen_before,
        **_close_what_was_applied(sink, state, asked_of_the_user, settled),
        "handled_requests": {**(state.get("handled_requests") or {}), **settled},
        "requirement_specification": written,
        "current_stage": "specification",
        "repair_fresh": False,
        "earlier_wording": _earlier_wording(sink, state, rework, current_items, said_before),
        **_naming_the_unasked(state, _spec_review(state, draft, rework), new_subjects),
    }


def _judge_withdrawals(
    sink: ArtifactSink,
    state: REState,
    config: Mapping[str, Any] | RunnableConfig,
    draft: EngineerOutput,
    items: Sequence[ItemRecord],
) -> list[withdrawal.Withdrawal]:
    """The requirements this pass may take out; the step says which it may not, and why. The draft
    keeps only the accepted ones, so that an issue is not answered by one that was refused.

    One proposed again for a requirement that is already out asks for nothing: it is passed over,
    not refused."""
    current = {str(item["key"]): item for item in items if item["review_status"] != "superseded"}
    out = {str(item["key"]) for item in items} - current.keys()
    draft.withdrawn = [entry for entry in draft.withdrawn if str(entry.requirement) not in out]
    if not draft.withdrawn:
        return []
    issues = _issues_to_repair(sink, state)
    flagged: set[str] = set()
    if _a_rework_of_the_validation(state, issues, "specification"):
        flagged = set().union(*(_flagged(issue) for issue in issues))
    accepted, refused = withdrawal.judge(
        draft.withdrawn,
        live=current,
        written={str(entry.ref) for entry in draft.requirements}
        | {str(key) for entry in draft.requirements for key in entry.supersedes},
        flagged=flagged,
        said=_said_by_the_user(state, config),
    )
    for key, why in refused:
        title = _title_for_a_note(current.get(key), key)
        _report_dropped(sink, f"{title} was not taken out: {why}.", item=key)
    kept = {entry.key for entry in accepted}
    draft.withdrawn = [entry for entry in draft.withdrawn if str(entry.requirement) in kept]
    return accepted


def _title_for_a_note(item: Mapping[str, Any] | None, key: str) -> str:
    content = item.get("content") if item is not None else None
    title = str(content.get("title") or "") if isinstance(content, Mapping) else ""
    return title or key


def _frame_of(
    draft: EngineerOutput,
    record: ArtifactRecord | None,
    items: Sequence[ItemRecord],
    withdrawals: Sequence[withdrawal.Withdrawal],
) -> dict[str, Any]:
    """The content of the specification itself, whose `out_of_scope` keeps a line for every
    requirement that the user took out."""
    before = cast("list[object]", record["content"].get("out_of_scope") or []) if record else []
    gone = {entry.key for entry in withdrawals}
    standing = [entry.title for entry in draft.requirements] + [
        _title_for_a_note(item, str(item["key"]))
        for item in items
        if item["review_status"] != "superseded" and str(item["key"]) not in gone
    ]
    return {
        "purpose": draft.purpose,
        "scope": draft.scope,
        "out_of_scope": withdrawal.out_of_scope_with(
            draft.out_of_scope,
            withdrawal.recorded(items, before).values(),
            withdrawals,
            standing,
        ),
        "definitions": [item.model_dump(mode="json") for item in draft.definitions],
    }


def _withdrawn_so_far(record: ArtifactRecord | None, items: Sequence[ItemRecord]) -> str:
    """What the engineer is told of the requirements that were taken out, so that a later pass
    does not write one again from the analysis, which still holds its need."""
    if record is None:
        return ""
    before = cast("list[object]", record["content"].get("out_of_scope") or [])
    lines = withdrawal.recorded(items, before).values()
    if not lines:
        return ""
    return "\n".join(
        [
            "Taken out of the specification earlier. Do not write any of these again unless the "
            "user asks for it:",
            *(f"- {line}" for line in lines),
        ]
    )


def _take_out(
    sink: ArtifactSink,
    state: REState,
    withdrawals: Sequence[withdrawal.Withdrawal],
    current: Mapping[str, Mapping[str, Any]],
    written: Mapping[str, Mapping[str, Any]],
) -> None:
    """Take the accepted withdrawals out of the specification and the backlog, and say so. A
    merged requirement is replaced by the one that says it, and its stories follow it."""
    if not withdrawals:
        return
    merged = [entry for entry in withdrawals if entry.covered_by]
    for entry in merged:
        successor = current[str(entry.covered_by)]
        _add_link(
            sink,
            source_id=str(successor["item_id"]),
            target_id=entry.item_id,
            link_type="supersedes",
        )
    _follow_replacements(
        sink,
        state,
        current,
        [SimpleNamespace(ref=entry.covered_by, supersedes=[entry.key]) for entry in merged],
        {str(entry.covered_by): current[str(entry.covered_by)] for entry in merged},
    )
    spec = sink.read_artifact(state["project_id"], "requirement_specification")
    standing = live_items(sink, spec)
    gone = {entry.key: entry.item_id for entry in withdrawals if not entry.covered_by}
    for entry in withdrawals:
        sink.mark_item_superseded(entry.item_id)
    withdrawal.drop_dependencies(
        sink, standing, gone | {entry.key: entry.item_id for entry in merged}
    )
    backlog = sink.read_artifact(state["project_id"], "product_backlog")
    retired = withdrawal.take_out_of_backlog(
        sink,
        live_items(sink, backlog),
        gone,
        {str(item["key"]) for item in standing} - {entry.key for entry in withdrawals},
    )
    notes = []
    for entry in withdrawals:
        into = (
            f"merged into {_title_for_a_note(current[entry.covered_by], entry.covered_by)}"
            if entry.covered_by
            else "taken out"
        )
        notes.append(f"{entry.title}: {into}. {entry.reason}")
    if retired:
        _settle_epics(sink, state["project_id"])
        notes.append(f"Taken out of the backlog with them: {', '.join(retired)}.")
    for text in notes:
        sink.add_notes([{"kind": "finding", "text": text}])
    for entry in withdrawals:
        _tell_the_basis(sink, entry)


def _what_changed(
    drafts: Sequence[Any],
    written: Mapping[str, Mapping[str, Any]],
    current: Mapping[str, Mapping[str, Any]],
    withdrawals: Sequence[withdrawal.Withdrawal],
) -> tuple[set[str], set[str]]:
    """The requirements this pass changed, by key and by the ref of their draft, and those the
    specification holds after it."""
    changed: set[str] = {entry.key for entry in withdrawals}
    gone = set(changed)
    standing: set[str] = set(current)
    for entry in drafts:
        item = written.get(str(entry.ref))
        if item is None:
            continue
        key = str(item["key"])
        names = {key, str(entry.ref)}
        standing |= names
        before = current.get(key)
        if before is None:
            replaced = {_key_of(old) for old in entry.supersedes} & set(current)
            changed |= names | replaced
            gone |= replaced
        elif int(item["version"]) != int(before["version"]):
            changed |= names
    return changed, standing - gone


def _changed_line(
    changed: Collection[str], standing: Collection[str], keys: Mapping[str, str]
) -> str:
    """What a pass changed, from what it wrote and not from what it says it did."""
    gone = {keys.get(name, name) for name in changed if name not in standing}
    now = {keys.get(name, name) for name in changed if name in standing} - gone
    parts = [f"written or rewritten: {', '.join(sorted(now))}"] if now else []
    parts += [f"taken out or replaced: {', '.join(sorted(gone))}"] if gone else []
    if not parts:
        return "This pass changed no item."
    return f"What this pass changed: {'; '.join(parts)}."


def _answer_the_requests(  # noqa: PLR0913, PLR0917 - the store, the answers and what the pass did
    sink: ArtifactSink,
    answers: Sequence[Any],
    asked: Sequence[ledger.Request],
    outcome: tuple[set[str], set[str]],
    frame_changed: bool,
    unmet: Mapping[str, ledger.Unmet] | None = None,
    written: Mapping[str, Any] | None = None,
    earlier: Sequence[ItemRecord] | None = None,
) -> dict[str, dict[str, str]]:
    """The requests of the user that this pass settled, told to the user one line each, with the
    ones it left open. `outcome` is what the pass changed and what stands after it, and `written`
    the items by the ref the pass wrote them under. The changes made for a request are kept with
    the versions they led to."""
    changed, standing = outcome
    settled, said = ledger.judge(
        answers,
        asked,
        changed=changed,
        standing=standing,
        frame_changed=frame_changed,
        unmet=unmet,
        earlier=None if earlier is None else {str(item["key"]) for item in earlier},
    )
    keys = {str(ref): str(item["key"]) for ref, item in (written or {}).items()}
    traced: list[AnsweredChange] = [
        {
            "request": request.key,
            "words": request.text,
            "items": sorted({keys.get(name, name) for name in names}),
        }
        for request, names in ledger.changes_made(answers, asked, settled, changed)
    ]
    if traced:
        sink.record_answers(traced)
    if said:
        sink.add_report(
            "\n".join(
                ["What you asked or decided, and what this pass did:"]
                + [f"- {line}" for line in said]
                + [_changed_line(changed, standing, keys)]
            )
        )
    return settled


def _respect_the_user(
    sink: ArtifactSink,
    drafts: Sequence[Any],
    work: tuple[Sequence[ItemRecord], Sequence[ItemRecord]],
    known: dict[str, Any] | None = None,
    asked: Collection[str] = (),
) -> list[Any]:
    """The drafts that leave what the user wrote, edited and deleted as they left it, unless a
    request of theirs asks otherwise; the step says what was not written. A link of the answer to
    a draft that was not written goes to the item of the user it would have touched. `work` is
    the standing items of the document and the ones the user deleted."""
    kept, held, told = hand.respect(drafts, work[0], work[1], asked)
    for text in told:
        _report_dropped(sink, text)
    if known is not None:
        for entry in held:
            if not entry.deleted:
                known[str(entry.draft.ref)] = {
                    name: entry.item[name] for name in ("item_id", "kind", "key", "version")
                }
    return kept


def _deleted_by_user(sink: ArtifactSink, record: ArtifactRecord | None) -> list[ItemRecord]:
    return [] if record is None else sink.user_deleted(str(record["artifact_id"]))


def _own_work_for_validation(sink: ArtifactSink, record: ArtifactRecord | None) -> str:
    """The requirements the user wrote, edited or deleted themselves, as decisions of theirs: a
    number they wrote has them as its source, and what they deleted is not missing."""
    lines = [
        f"- The user wrote or edited the requirement {key} themselves."
        for key in sorted(hand.own_items(live_items(sink, record)))
    ]
    lines += [
        f"- The user deleted the requirement '{hand.title_of(item)}'."
        for item in _deleted_by_user(sink, record)
    ]
    return "\n".join(lines)


# The items of the analysis that a pass may take out with nothing in their place; an issue is
# closed instead.
_REMOVABLE = frozenset({"raw_requirement", "analyzed_requirement", "latent_need", "assumption"})


def _withdraw_from_the_analysis(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    config: Mapping[str, Any] | RunnableConfig,
    analysis: Any,
    items: Sequence[ItemRecord],
) -> dict[str, str]:
    """Take out of the analysis what the user asked to have removed, and say so; the step says
    what it could not. Returns the title of each item taken out, by key."""
    current = {
        str(item["key"]): item
        for item in items
        if item["review_status"] != "superseded" and item["kind"] in _REMOVABLE
    }
    if not analysis.withdrawn:
        return {}
    drafts = [
        *analysis.raw_requirements,
        *analysis.analyzed_requirements,
        *analysis.latent_needs,
        *analysis.assumptions,
    ]
    accepted, refused = withdrawal.judge(
        analysis.withdrawn,
        live=current,
        written={str(entry.ref) for entry in drafts}
        | {str(key) for entry in drafts for key in entry.supersedes},
        flagged=set(),
        said=_said_by_the_user(state, config),
    )
    for key, why in refused:
        title = _title_for_a_note(current.get(key), key)
        _report_dropped(sink, f"{title} was not taken out: {why}.", item=key)
    for entry in accepted:
        sink.mark_item_superseded(entry.item_id)
        sink.add_notes([{"kind": "finding", "text": f"{entry.title}: taken out. {entry.reason}"}])
        _tell_the_basis(sink, entry)
    return {entry.key: entry.title for entry in accepted}


def _respect_the_analysis_of_the_user(  # noqa: PLR0913, PLR0917 - the store and the user's work
    sink: ArtifactSink,
    state: Mapping[str, Any],
    analysis: Any,
    known: Known,
    asked: Collection[str],
    taken_out: Sequence[ItemRecord] = (),
) -> None:
    """Hold every list of the analysis to what the user wrote, edited and deleted in it, and to
    what they had taken out."""
    record = sink.read_artifact(state["project_id"], "requirements_analysis")
    work = (
        live_items(sink, record),
        [*_deleted_by_user(sink, record), *taken_out],
    )
    for name in (
        "raw_requirements",
        "analyzed_requirements",
        "latent_needs",
        "assumptions",
        "ambiguity_issues",
        "conflicts",
    ):
        drafts = _respect_the_user(
            sink,
            getattr(analysis, name),
            work,
            cast("dict[str, Any]", known),
            asked=asked,
        )
        setattr(analysis, name, drafts)


def _keep_the_decided(
    sink: ArtifactSink, drafts: Sequence[Any], items: Sequence[ItemRecord], reached: set[str]
) -> list[Any]:
    """The drafts that may be written beside what stands on the user's decisions; the step says
    what it held back."""
    kept, told = hand.keep_decided(drafts, items, reached)
    for text in told:
        _report_dropped(sink, text)
    return kept


def _keep_the_decided_of_the_analysis(
    sink: ArtifactSink, analysis: Any, items: Sequence[ItemRecord], reached: set[str]
) -> None:
    for name in ("raw_requirements", "analyzed_requirements", "latent_needs", "assumptions"):
        setattr(analysis, name, _keep_the_decided(sink, getattr(analysis, name), items, reached))


def _flagged_by_the_repair(sink: ArtifactSink, state: Mapping[str, Any], target: str) -> set[str]:
    """The items that the points this pass has to fix are about."""
    return set().union(
        set(), *(_flagged(issue) for issue in _points_this_pass_fixes(sink, state, target))
    )


def _points_this_pass_fixes(
    sink: ArtifactSink, state: Mapping[str, Any], target: str
) -> list[ItemRecord]:
    """The points a pass over `target` has to fix: those of the repair a check sent back, or else
    those the user chose to have fixed."""
    issues = _issues_to_repair(sink, state)
    if _a_rework_of_the_validation(state, issues, target):
        return issues
    chosen = set(state.get("targeted_points") or [])
    return [item for item in _issues_of_the_rework(sink, state) if str(item["key"]) in chosen]


def _ref_of(item: Mapping[str, Any]) -> ItemRefDict:
    return cast("ItemRefDict", {name: item[name] for name in ("item_id", "kind", "key", "version")})


def _interviewees(sink: ArtifactSink, state: REState) -> dict[str, Any]:
    """The state's list of interviewees brought up to what the persona catalog holds, as the user
    left it: one they deleted is not interviewed or read, one they added is interviewed after the
    others. Empty when nothing differs."""
    record = sink.read_artifact(state["project_id"], "persona_catalog")
    standing = {
        str(item["item_id"]): item for item in live_items(sink, record) if item["kind"] == "persona"
    }
    listed = state["personas"]
    kept = [ref for ref in listed if str(ref["item_id"]) in standing]
    known_ids = {str(ref["item_id"]) for ref in listed}
    added = [
        _ref_of(item)
        for item_id, item in standing.items()
        if item_id not in known_ids and item.get("by_user")
    ]
    if len(kept) == len(listed) and not added:
        return {}
    if not kept and not added:
        msg = "no interviewee is left in the persona catalog; add one and run this step again"
        raise ValueError(msg)
    index = int(state["active_persona_index"])
    update: dict[str, Any] = {
        "personas": [*kept, *added],
        "active_persona_index": sum(1 for ref in listed[:index] if str(ref["item_id"]) in standing),
    }
    if index < len(listed) and str(listed[index]["item_id"]) not in standing:
        update["interview_turn"] = 0
    return update


def _keep_the_interviewees_of_the_user(
    sink: ArtifactSink, project_id: str, draft: Any
) -> list[ItemRefDict]:
    """The interviewees the user wrote or edited, which stand in the new catalog as they are.
    A drafted persona that repeats one of them, or one the user deleted, leaves the draft."""
    record = sink.read_artifact(project_id, "persona_catalog")
    standing = live_items(sink, record)
    own = [item for item in hand.own_items(standing).values() if item["kind"] == "persona"]
    drafts, told = hand.newcomers(draft.personas, standing, _deleted_by_user(sink, record))
    for text in told:
        _report_dropped(sink, text)
    draft.personas = drafts[: max(0, MAX_PERSONAS - len(own))]
    return [_ref_of(item) for item in own]


def _said_by_the_user(state: Mapping[str, Any], config: Mapping[str, Any]) -> list[str]:
    return withdrawal.words_of_the_user(
        state.get("checkpoint_outcomes", []), _typed_in_messages(state, config)
    )


def _own_work(
    sink: ArtifactSink, record: ArtifactRecord | None, taken_out: Sequence[ItemRecord] = ()
) -> str:
    """What the user wrote, edited and deleted in a document, as the agent that writes it reads
    it."""
    return hand.listing(live_items(sink, record), [*_deleted_by_user(sink, record), *taken_out])


def _requirements_without_story(
    spec_items: Sequence[ItemRecord], backlog_items: Sequence[ItemRecord]
) -> list[ItemRecord]:
    """The requirements that no item of the backlog is derived from."""
    implemented = {
        str(target)
        for item in backlog_items
        for link in item["links"]
        if link["link_type"] == "derived_from"
        for target in link["targets"]
    }
    return [entry for entry in spec_items if str(entry["key"]) not in implemented]


def _left_as_found(
    issues: Sequence[ItemRecord],
    before: Sequence[ItemRecord],
    now: Sequence[ItemRecord],
) -> dict[str, list[ItemRecord]]:
    """The items of the backlog that a blocking issue flags and that are still as the validator
    read them, each with the issues that flag it."""
    standing = {str(item["key"]): int(item["version"]) for item in now}
    left: dict[str, list[ItemRecord]] = {}
    for item in before:
        key = str(item["key"])
        if standing.get(key) != int(item["version"]):
            continue
        found = [
            issue
            for issue in issues
            if issue["content"].get("severity") != "low" and key in _flagged(issue)
        ]
        if found:
            left[key] = found
    return left


def _still_to_write(
    issues: Sequence[ItemRecord],
    before: Sequence[ItemRecord],
    now: Sequence[ItemRecord],
) -> dict[str, list[ItemRecord]]:
    """The items left as the validator read them that a rewrite has to fix: an epic that was
    found to hold no story is fixed by its stories, not by writing it again."""
    left = {}
    for key, found in _left_as_found(issues, before, now).items():
        rest = [
            issue
            for issue in found
            if not validation_checks.is_bare_epic_title(str(issue["content"].get("title")))
        ]
        if rest:
            left[key] = rest
    return left


def _backlog_follow_up_directive(
    gaps: Sequence[ItemRecord],
    left: Mapping[str, Sequence[ItemRecord]],
    bare: Sequence[ItemRecord] = (),
) -> str:
    parts: list[str] = []
    if bare:
        listed = "\n".join(f"- {entry['key']}: {entry['content'].get('title')}" for entry in bare)
        parts.append(
            "These epics hold no user story, so they group no work:\n"
            f"{listed}\n"
            "For each, return every story of the backlog that belongs to it, under its own key "
            "and in the same words, with `epic` set to the key of the epic, or write a story of "
            "it that is missing."
        )
    if gaps:
        listed = "\n".join(f"- {entry['key']}: {entry['content'].get('title')}" for entry in gaps)
        parts.append(
            "The backlog has no story for these requirements, so the work to build them is not "
            "planned:\n"
            f"{listed}\n"
            "Write the user stories that implement each of them, derived from it."
        )
    if left:
        listed = "\n".join(
            f"{key}:\n" + "\n".join(_issue_line(issue) for issue in found)
            for key, found in left.items()
        )
        parts.append(
            "The validation found these items of the backlog, and they are still as it read "
            "them:\n"
            f"{listed}\n"
            "Write each of them again under its own key, so that its criteria say what fixes "
            "the issue."
        )
    parts.append("Return only those items, and keep the frame of the backlog as it is.")
    return "\n\n".join(parts)


def _tell_the_basis(sink: ArtifactSink, entry: withdrawal.Withdrawal) -> None:
    """The words of the user that a withdrawal quotes, so that they can see whether those words
    meant this item."""
    if entry.quote:
        text = f'{entry.title} was taken out on your words: "{entry.quote}"'
        sink.add_notes([{"kind": "finding", "text": text}])


def _gone_from_the_backlog(sink: ArtifactSink, artifact_id: str) -> list[ItemRecord]:
    """The items that may not come back to the backlog by themselves: those the user deleted, and
    those a pass took out on their own."""
    return [
        *sink.user_deleted(artifact_id),
        *withdrawal.retired(sink.read_items(artifact_id)),
    ]


def _take_out_of_the_backlog(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    config: Mapping[str, Any] | RunnableConfig,
    draft: BacklogOutput,
    before: tuple[Sequence[ItemRecord], Sequence[ItemRecord]],
) -> None:
    """Take out of the backlog what the answer proposes and has a ground for, once its items are
    written, and say what was taken out and what was not, and why. `before` is the backlog as the
    agent read it and the standing requirements."""
    current = {str(item["key"]): item for item in before[0]}
    proposed = [entry for entry in draft.withdrawn if str(entry.item) in current]
    if not proposed:
        return
    issues = _issues_to_repair(sink, state)
    flagged: set[str] = set()
    if _a_rework_of_the_validation(state, issues, "backlog"):
        flagged = set().union(*(_flagged(issue) for issue in issues))
    accepted, refused = withdrawal.judge(
        proposed,
        live=current,
        written={str(entry.ref) for entry in draft.items}
        | {str(key) for entry in draft.items for key in entry.supersedes},
        flagged=flagged,
        said=_said_by_the_user(state, config),
    )
    record = sink.read_artifact(state["project_id"], "product_backlog")
    standing = live_items(sink, record)
    accepted, alone = withdrawal.only_stories(
        accepted, standing, {str(item["key"]) for item in before[1]}
    )
    for key, why in [*refused, *alone]:
        title = _title_for_a_note(current.get(key), key)
        _report_dropped(sink, f"{title} was not taken out: {why}.", item=key)
    for entry in accepted:
        into = "taken out of the backlog"
        if entry.covered_by:
            successor = current[entry.covered_by]
            _add_link(
                sink,
                source_id=str(successor["item_id"]),
                target_id=entry.item_id,
                link_type="supersedes",
            )
            into = f"merged into {_title_for_a_note(successor, entry.covered_by)}"
        sink.mark_item_superseded(entry.item_id)
        sink.add_notes([{"kind": "finding", "text": f"{entry.title}: {into}. {entry.reason}"}])
        _tell_the_basis(sink, entry)
    withdrawal.drop_dependencies(sink, standing, {entry.key: entry.item_id for entry in accepted})


def _write_backlog_items(  # noqa: PLR0913, PLR0917 - the document, its items, the links and the user's words
    sink: ArtifactSink,
    artifact_id: str,
    drafts: Sequence[Any],
    current_items: Sequence[ItemRecord],
    known: Known,
    asked: Collection[str] = (),
    reached: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Write the items of one answer of the backlog manager, with their links, leaving what the
    user wrote, edited and deleted as it is, and what stands on their decisions unless `reached`
    names it."""
    drafts = _respect_the_user(
        sink,
        drafts,
        (current_items, _gone_from_the_backlog(sink, artifact_id)),
        cast("dict[str, Any]", known),
        asked=asked,
    )
    current_keys: dict[str, dict[str, Any]] = {
        str(entry["key"]): dict(entry) for entry in current_items
    }
    written: list[dict[str, Any]] = []
    placeholder: dict[str, dict[str, Any]] = {}
    drafts = _one_draft_per_item(sink, drafts, current_keys)
    _keep_what_is_built_on(sink, drafts, current_keys)
    # The epics first: a story is written into its epic.
    drafts = sorted(drafts, key=lambda entry: entry.item_type != "epic")
    claimed = {str(entry.ref) for entry in drafts} & current_keys.keys()
    standing_before = {str(entry["item_id"]): dict(entry) for entry in current_items}
    epics = _epics_by_name(current_items)
    for draft_item in drafts:
        content = draft_item.model_dump(
            mode="json",
            exclude={"ref", "supersedes", "derived_from", "depends_on", "epic"},
        )
        existing = current_keys.get(str(draft_item.ref))
        says, epic_id = _wanted_epic(sink, draft_item, epics)
        if not says and existing is None and draft_item.item_type == "user_story":
            # A story that replaces one stays in the epic that one was in.
            epic_id = _epic_of_the_replaced(draft_item.supersedes, current_keys, epics)
        # A story already in flight keeps the state it reached: a rework changes its words, not
        # how far the team has got with it.
        content["delivery_status"] = (
            str(existing["content"].get("delivery_status") or "todo")
            if existing is not None
            else "todo"
        )
        item = write_or_update(
            sink,
            artifact_id,
            "backlog_item",
            content,
            ref=str(draft_item.ref),
            current=current_keys,
            supersedes=draft_item.supersedes,
            claimed=claimed,
            parent_id=epic_id,
        )
        held = standing_before.get(str(item["item_id"]))
        if held is not None and says:
            item["version"] = _put_in_epic(sink, held, epic_id, item["version"], epics)
        if draft_item.item_type == "epic":
            # A story may name it by its ref, its key, or the key of the epic it replaces.
            for name in (draft_item.ref, item["key"], *draft_item.supersedes):
                epics[str(name)] = str(item["item_id"])
        known[str(draft_item.ref)] = item
        known[str(item["key"])] = item
        placeholder[draft_item.ref] = item
        written.append(item)
        _link_each(sink, str(item["item_id"]), "derived_from", known, draft_item.derived_from)
        _supersede_each(sink, current_keys, str(item["item_id"]), draft_item.supersedes)
    depends_known: Known = {**_refs_of(current_items), **placeholder}
    _link_dependencies(sink, drafts, written, depends_known)
    return written


def _epics_by_name(items: Sequence[ItemRecord]) -> dict[str, str]:
    """The id of each epic among the live items of a backlog, by its key."""
    return {
        str(item["key"]): str(item["item_id"])
        for item in items
        if item["content"].get("item_type") == "epic"
    }


def _wanted_epic(
    sink: ArtifactSink, draft: Any, epics: Mapping[str, str]
) -> tuple[bool, str | None]:
    """Whether a draft says which epic its story is in, and the id of that epic: None for a
    story it takes out of every epic. A name that is no epic of the backlog says nothing."""
    named = " ".join(str(draft.epic or "").split())
    if draft.item_type != "user_story" or not named:
        return False, None
    if named.casefold() == "none":
        return True, None
    if named in epics:
        return True, epics[named]
    _report_dropped(
        sink,
        f"The story '{draft.title}' was not put in {named}: the backlog has no such epic.",
        ref=str(draft.ref),
    )
    return False, None


def _epic_of_the_replaced(
    supersedes: Sequence[str], current: Mapping[str, Any], epics: Mapping[str, str]
) -> str | None:
    for key in supersedes:
        parent = str((current.get(key) or {}).get("parent") or "")
        if parent in epics:
            return epics[parent]
    return None


def _put_in_epic(
    sink: ArtifactSink,
    held: Mapping[str, Any],
    epic_id: str | None,
    version: Any,
    epics: Mapping[str, str],
) -> int:
    """Move a story of the backlog (`held`, as it was) to an epic, unless the user put it where
    it is. The version the item has afterwards."""
    if epics.get(str(held.get("parent") or "")) == epic_id:
        return int(version)
    if held.get("placed_by_user"):
        title = _title_for_a_note(held, str(held["key"]))
        _report_dropped(sink, f"{title} stays where you put it.", item=str(held["key"]))
        return int(version)
    return int(sink.set_parent(str(held["item_id"]), epic_id)["version"])


def _settle_epics(sink: ArtifactSink, project_id: str) -> None:
    """No story stays in an epic that was taken out or replaced: it moves to the epic that
    replaced it, and out of every epic when none did."""
    record = sink.read_artifact(project_id, "product_backlog")
    if record is None:
        return
    items = sink.read_items(record["artifact_id"])
    by_key = {str(item["key"]): item for item in items}
    successors = _successors(items)
    for story in live_items(sink, record):
        epic = by_key.get(_epic_of(story))
        if epic is None or epic["review_status"] != "superseded":
            continue
        into = by_key.get(successors.get(str(epic["key"]), ""))
        if into is not None and into["content"].get("item_type") != "epic":
            into = None
        sink.set_parent(str(story["item_id"]), None if into is None else str(into["item_id"]))


def _tell_the_stories_alone(sink: ArtifactSink, backlog: Sequence[ItemRecord]) -> None:
    """Say how many stories belong to no epic, when the backlog has epics at all."""
    stories = [item for item in backlog if item["content"].get("item_type") == "user_story"]
    alone = [item for item in stories if not _epic_of(item)]
    if alone and len(stories) < len(backlog):
        text = f"{len(alone)} of {len(stories)} user stories belong to no epic."
        sink.add_notes([{"kind": "finding", "text": text}])


@safe_node
def backlog_manager_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
    _close_what_the_user_settled(sink, state)
    runnable_config = config or {}
    spec_record = sink.read_artifact(state["project_id"], "requirement_specification")
    spec_items: list[ItemRecord] = []
    if spec_record is not None:
        spec_items = sink.read_items(spec_record["artifact_id"])
    standing_spec = live_items(sink, spec_record)
    spec_lines = prompt_views(standing_spec) if standing_spec else "(none)"

    backlog_record = sink.read_artifact(state["project_id"], "product_backlog")
    current_items = live_items(sink, backlog_record)
    own_work = hand.listing(
        current_items,
        []
        if backlog_record is None
        else _gone_from_the_backlog(sink, str(backlog_record["artifact_id"])),
    )
    earlier_frame = None if backlog_record is None else dict(backlog_record["content"])
    asked_of_the_user = _open_requests(state, runnable_config, ledger.BACKLOG)
    current_lines = prompt_views(current_items) if current_items else "(empty)"

    draft: BacklogOutput = _invoke(
        "backlog_manager",
        runnable_config,
        BacklogOutput,
        {
            "output_language": _language(cfg),
            "specification": spec_lines,
            "current_backlog": current_lines,
            "directive": _instruction(
                _decided_earlier(state),
                _decisions_of(state, "checkpoint_spec"),
                _directive_for(state, runnable_config, "checkpoint_spec", {"backlog_manager"}),
                validation_directive(sink, state, validation_checks.BACKLOG_CATEGORIES),
                own_work,
                _their_words(state, runnable_config),
                ledger.listing(asked_of_the_user),
            ),
        },
    )

    known: Known = {
        entry["key"]: {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }
        for entry in spec_items
    }
    # A story written from a requirement that another replaced is derived from the one that
    # replaced it: the backlog manager reads the old key in the history of the specification and
    # names it, and the trace would then point at a requirement the specification no longer holds.
    for old_key, new_key in _successors(spec_items).items():
        if new_key in known:
            known[old_key] = known[new_key]

    if backlog_record is not None:
        ref = sink.update_artifact_content(
            backlog_record["artifact_id"],
            dict(backlog_record["content"])
            | {
                "product_goal": draft.product_goal,
                "prioritization_notes": draft.prioritization_notes,
                "definition_of_done": list(draft.definition_of_done),
            },
        )
        artifact_id: str = str(ref["artifact_id"])
        _set_summary(sink, artifact_id, draft.summary)
    else:
        created = sink.create_artifact(
            state["project_id"],
            "product_backlog",
            title="User stories",
            content={
                "product_goal": draft.product_goal,
                "prioritization_notes": draft.prioritization_notes,
                "definition_of_done": list(draft.definition_of_done),
            },
            summary=draft.summary,
        )
        artifact_id = str(created["artifact_id"])

    claimed = ledger.claimed(draft.requests, asked_of_the_user)
    reached = ledger.reached(draft.requests, asked_of_the_user) | _flagged_by_the_repair(
        sink, state, "backlog"
    )
    written = _write_backlog_items(
        sink, artifact_id, draft.items, current_items, known, claimed, reached
    )
    _take_out_of_the_backlog(sink, state, runnable_config, draft, (current_items, standing_spec))

    def follow_up() -> None:
        """One more call, named by key, for what the first answer left undone: a requirement with
        no story, and an item that a point being fixed flags and that is still as the validator
        read it."""
        backlog = live_items(sink, sink.read_artifact(state["project_id"], "product_backlog"))
        # A requirement that another replaced needs no story: the validator does not ask for
        # one either.
        standing = live_items(sink, spec_record)
        gaps = _requirements_without_story(standing, backlog)
        issues = _points_this_pass_fixes(sink, state, "backlog")
        # What the user wrote is not written again: the validation report says what it found.
        own = hand.own_items(backlog)
        left = {
            key: found
            for key, found in _still_to_write(issues, current_items, backlog).items()
            if key not in own
        }
        bare = [
            entry
            for entry in validation_checks.epics_without_story(backlog)
            if str(entry["key"]) not in own
        ]
        if not gaps and not left and not bare:
            return
        again: BacklogOutput = _invoke(
            "backlog_manager",
            runnable_config,
            BacklogOutput,
            {
                "output_language": _language(cfg),
                "specification": spec_lines,
                "current_backlog": prompt_views(backlog) if backlog else "(empty)",
                "directive": _instruction(
                    _decisions_of(state, "checkpoint_spec"),
                    _backlog_follow_up_directive(gaps, left, bare),
                    own_work,
                ),
            },
        )
        wanted = {str(entry["key"]) for entry in gaps}
        taken = {str(entry["key"]) for entry in backlog}
        # Only what was asked: the items to write again, and new stories for the gaps. What else
        # the first answer wrote stays as it is.
        empty = {str(entry["key"]) for entry in bare}
        added = [
            item
            for item in again.items
            if str(item.ref) in left
            or set(item.supersedes) & set(left)
            or (
                str(item.ref) not in taken
                and (
                    wanted & {_key_of(ref) for ref in item.derived_from}
                    or str(item.epic or "") in empty
                )
            )
        ]
        for item in added:
            item.supersedes = [key for key in item.supersedes if key in left]
        written.extend(
            _write_backlog_items(sink, artifact_id, added, backlog, known, claimed, reached)
        )
        # A story that stands in no epic joins the one it was asked for; its words stay.
        standing_stories = {str(item["key"]): item for item in backlog if not _epic_of(item)}
        epics = _epics_by_name(backlog)
        rewritten = {str(item.ref) for item in added}
        for item in again.items:
            story = standing_stories.get(str(item.ref))
            into = str(item.epic or "")
            if (
                story is not None
                and str(item.ref) not in rewritten
                and str(item.ref) not in own
                and story["content"].get("item_type") == "user_story"
                and into in empty
            ):
                _put_in_epic(sink, story, epics[into], story["version"], epics)
        now = live_items(sink, sink.read_artifact(state["project_id"], "product_backlog"))
        for entry in validation_checks.epics_without_story(now):
            _report_dropped(
                sink,
                f"The epic '{entry['content'].get('title')}' still holds no user story, also "
                "after asking for it again.",
                ref=str(entry["key"]),
            )
        for entry in _requirements_without_story(standing, now):
            _report_dropped(
                sink,
                f"No story implements the requirement '{entry['content'].get('title')}', also "
                "after asking for it again.",
                ref=str(entry["key"]),
            )
        for key in _still_to_write(issues, current_items, now).keys() - own.keys():
            _report_dropped(
                sink,
                f"The backlog item {key} is still as the validation found it, also after asking "
                "for it again.",
                ref=key,
            )

    follow_up()
    _settle_epics(sink, state["project_id"])

    _tell_user(sink, draft)
    now = sink.read_artifact(state["project_id"], "product_backlog")
    standing_now = live_items(sink, now)
    _tell_the_stories_alone(sink, standing_now)
    return {
        **_answered(
            sink,
            state,
            draft.requests,
            asked_of_the_user,
            _changes(current_items, standing_now, known),
            now is not None and earlier_frame != now["content"],
            _still_reported(sink, state, asked_of_the_user),
            written=known,
            earlier=current_items,
        ),
        "product_backlog": [
            entry for entry in written if entry["key"] in {item["key"] for item in standing_now}
        ],
        "current_stage": "backlog",
        "repair_fresh": False,
    }


def _normalized_check(check: Any) -> dict[str, str]:
    """A check of the validator as the report keeps it: a result that is not in the value list
    reads as the closest one, and `partly` when none is close."""
    allowed = sorted(str(entry["key"]) for entry in get_value_lists().get("check_result", []))
    result = str(check.result)
    if result not in allowed:
        result = match_plan_value(result, allowed) or "partly"
    return {"check": str(check.check), "result": result, "note": str(check.note)}


def untestable_issues(spec_items: Sequence[ItemRecord]) -> list[ValidationIssueDraft]:
    """The requirements that cannot be tested, read off the items instead of trusted to an eye.

    A requirement without an acceptance criterion, and a quality requirement without a number to
    check it against, always fail a test; the validator's model usually says so, but a model that
    misses one lets an untestable requirement into the law. These are appended to the issues of the
    report, so the rework loop of the run handles them every time and no run fails over a sentence.
    """
    issues: list[ValidationIssueDraft] = []
    for index, item in enumerate(spec_items, start=1):
        content = item["content"]
        raw_criteria = content.get("acceptance_criteria")
        listed = raw_criteria if isinstance(raw_criteria, list) else []
        criteria = [str(entry).strip() for entry in listed if str(entry).strip()]
        fit = str(content.get("fit_criterion") or "").strip()
        missing: list[str] = []
        if not criteria:
            missing.append("no acceptance criterion")
        if str(content.get("type")) == "non_functional" and not fit:
            missing.append("no fit criterion with a number to check it against")
        if not missing:
            continue
        key = str(item["key"])
        issues.append(
            ValidationIssueDraft(
                ref=f"check{index:03d}",
                title=f"{key} cannot be tested",
                category="specification",
                severity="high",
                description=f"{key} '{content.get('title')}' has {' and '.join(missing)}.",
                suggestion=(
                    "Write the criterion a tester can run, with the number the sources gave; "
                    "when no number was given, say at the review what has to be decided."
                ),
                flags=[key],
            )
        )
    return issues


# The steps of a repair of the specification before its review: the requirement engineer, its
# questions and the check again, and what follows, the review, the backlog manager and the
# validator.
SPEC_REPAIR_STEPS = 6
# The steps of a repair of the backlog: the backlog manager and the validator.
BACKLOG_REPAIR_STEPS = 2
# The questions about what the last check left open, and the longest way back from them: the
# requirement engineer, its questions, the check, one repair of it with the same two steps, the
# review, the backlog manager and the validator.
OPEN_ISSUE_STEPS = 10


def _room_for(config: Mapping[str, Any], needed: int) -> bool:
    """Whether the run can still take `needed` steps within its step limit."""
    left = _steps_left(config)
    return left is None or left >= needed


def _specification_for_validation(record: ArtifactRecord | None, items: list[ItemRecord]) -> str:
    """The specification as the validator reads it: its frame first (purpose, scope and the
    definitions of its terms), then its requirements.

    The frame is content of the artifact, not an item, so the prompt views of the items alone never
    showed the validator a definition it was asked to check every term against."""
    if not items:
        return "(none)"
    lines = []
    if record is not None:
        content = cast("dict[str, Any]", record["content"])
        frame: dict[str, object] = {
            "key": "frame",
            **{
                field: content[field]
                for field in ("purpose", "scope", "out_of_scope", "definitions")
                if field in content
            },
        }
        lines.append(json.dumps(frame, ensure_ascii=False))
    lines.append(prompt_views(items))
    return "\n".join(lines)


_WORDING = ("statement", "acceptance_criteria", "fit_criterion")


def _wording(item: ItemRecord) -> dict[str, Any]:
    """What a requirement asks for, in the fields a tester holds the product to."""
    return {field: copy.deepcopy(item["content"].get(field)) for field in _WORDING}


def _rewritten(before: Mapping[str, Any], now: Sequence[ItemRecord]) -> dict[str, dict[str, Any]]:
    """The requirements that say something else than before under the same key, as they said it."""
    return {
        str(item["key"]): before[str(item["key"])]
        for item in now
        if str(item["key"]) in before and _wording(item) != before[str(item["key"])]
    }


def _earlier_wording(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    rework: bool,
    items: Sequence[ItemRecord],
    before: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    """What the next validation compares with: the wording of every requirement that the rework of
    a failed validation changed under its key. The oldest is kept, because a rework may write one
    twice, before and after the answers of the user. A change that a review or a message of the
    user asked for is not compared."""
    earlier = dict(state.get("earlier_wording") or {})
    if not rework:
        return earlier
    now = [sink.read_item(str(item["item_id"])) for item in items]
    return {**_rewritten(before, now), **earlier}


def _replaced_for_validation(
    sink: ArtifactSink,
    record: ArtifactRecord | None,
    earlier: Mapping[str, Mapping[str, Any]],
) -> str:
    """What requirements said before another replaced them, or before the rework of the last
    validation wrote them again, one line each.

    The validator reads the standing requirements, so a behaviour or a condition that a change
    left out was gone without a trace: it can only be missed by one who sees what was there."""
    items = [] if record is None else sink.read_items(str(record["artifact_id"]))
    left_out = (
        {}
        if record is None
        else withdrawal.recorded(
            items, cast("list[object]", record["content"].get("out_of_scope") or [])
        )
    )
    successors = _successors(items)
    lines = []
    for item in sorted(items, key=lambda entry: str(entry["key"])):
        key = str(item["key"])
        if item["review_status"] == "superseded":
            said = earlier.get(key) or _wording(item)
            why = {"withdrawn_by_the_user": left_out[key]} if key in left_out else {}
            lines.append({"key": key, **said, "replaced_by": successors.get(key), **why})
        elif key in earlier and _wording(item) != earlier[key]:
            lines.append({"key": key, **earlier[key], "rewritten": True})
    return "\n".join(json.dumps(line, ensure_ascii=False) for line in lines) or "(none)"


def _previous_issues(sink: ArtifactSink, state: Mapping[str, Any]) -> list[ItemRecord]:
    """The issues of the last validation report that are still open."""
    ref = state.get("validation_report")
    if not ref:
        return []
    return [
        item
        for item in sink.read_items(str(ref["artifact_id"]))
        if str(item["content"].get("status")) == "open"
    ]


def _code_issue_drafts(
    findings: Sequence[validation_checks.Finding],
) -> list[ValidationIssueDraft]:
    """The findings of the checks of the code as issues of the report, each flagging its item."""
    return [
        ValidationIssueDraft(
            ref=f"{finding.check}-{finding.key}",
            title=finding.title,
            category=finding.category,
            severity=cast("Any", finding.severity),
            description=finding.description,
            suggestion=finding.suggestion,
            flags=[finding.key],
        )
        for finding in findings
    ]


def _carry_previous(
    sink: ArtifactSink,
    previous: Sequence[ItemRecord],
    draft: ValidatorOutput,
    code_refs: Mapping[str, str],
) -> tuple[list[ValidationIssueDraft], dict[str, str]]:
    """Settle every open issue of the last pass: fixed, or carried into this report.

    An issue of the last pass is closed as `fixed` only when this pass says so: by the model's
    verdict, or, for an issue the code found, because the code no longer finds it. An issue the
    pass did not mention, or said is still open without listing it again, is carried into this
    report as it was, so a problem never leaves the report by being forgotten. Returns the issues to
    add, and which new issue carries which old one (by ref)."""
    verdicts = {entry.issue: entry for entry in draft.previous}
    carried_by = {
        str(issue.carries): str(issue.ref) for issue in draft.issues if issue.carries is not None
    }
    added: list[ValidationIssueDraft] = []
    for item in previous:
        key = str(item["key"])
        content = item["content"]
        title = str(content.get("title"))
        if title in code_refs and key not in carried_by:
            carried_by[key] = code_refs[title]
            continue
        if validation_checks.is_code_title(title):
            if title not in code_refs:
                _close_issue(sink, item, "fixed")
            continue
        verdict = verdicts.get(key)
        if verdict is not None and verdict.status == "fixed" and key not in carried_by:
            _close_issue(sink, item, "fixed")
            continue
        if key in carried_by:
            continue
        ref = f"carried-{key}"
        added.append(
            ValidationIssueDraft(
                ref=ref,
                title=cast("Any", title),
                category=str(content.get("category") or "specification"),
                severity=cast("Any", content.get("severity") or "medium"),
                description=str(content.get("description") or ""),
                suggestion=cast("str | None", content.get("suggestion")),
                flags=[
                    str(target)
                    for link in item["links"]
                    if link["link_type"] == "flags"
                    for target in link["targets"]
                ],
            )
        )
        carried_by[key] = ref
    return added, carried_by


def _close_issue(sink: ArtifactSink, item: ItemRecord, status: str) -> None:
    sink.update_item_content(
        str(item["item_id"]),
        {**item["content"], "status": status},
        reason="generated",
        by_user=False,
    )


def _reviewed_status(
    llm_status: str,
    issues: Sequence[ValidationIssueDraft],
    code_issues: Sequence[ValidationIssueDraft],
    counts: tuple[int, int, int],
) -> str:
    """The verdict after the decision layer reviewed it."""
    requirement_count, backlog_count, iteration = counts
    # Gate point 3/3 — validation_status_review: the bounded decision layer
    # (Jev/mock via DECISION_PROVIDER, off by default) reviews the verdict; a high-confidence
    # override can fail a passing report, and can pass a failing one only when nothing the
    # code found and no issue of high severity stands against it.
    status_spec = DecisionSpec(
        name="validation_passes",
        kind="noul",
        criteria=(
            "taken together, the artifacts satisfy all nine validation dimensions "
            "(completeness, consistency, ambiguity, correctness, feasibility, "
            "testability, traceability, stakeholder coverage, conflicts) — true passes"
        ),
        default=(llm_status == "pass"),
    )
    human_spec = DecisionSpec(
        name="needs_human_attention",
        kind="noul",
        criteria=(
            "the validation verdict is close, contested or consequential enough "
            "that a human reviewer should look at it before it is accepted"
        ),
        default=False,
    )
    decision_result = run_decision(
        "validation_status_review",
        {
            "llm_verdict": llm_status,
            "llm_issues": [
                {
                    "category": issue.category,
                    "severity": issue.severity,
                    "description": issue.description,
                }
                for issue in issues
            ],
            "requirement_count": requirement_count,
            "backlog_count": backlog_count,
            "iteration_count": iteration,
        },
        [status_spec, human_spec],
    )
    final_status = llm_status
    if decision_result is not None:
        policy = policy_from_environment()
        status_applied = apply_confidence_policy(decision_result, status_spec, final_status, policy)
        human_applied = apply_confidence_policy(decision_result, human_spec, False, policy)
        verdict = decision_result.value("validation_passes")
        overridable = not code_issues and not any(issue.severity == "high" for issue in issues)
        if status_applied.action in {"auto", "applied_unrated"} and verdict is not None:
            if not verdict:
                final_status = "fail"
            elif overridable:
                final_status = "pass"
        bits = [f"llm={llm_status}", f"final={final_status}"]
        if human_applied.needs_human:
            bits.append("flagged for human attention")
        _log_decision(
            "validator",
            "validation_status_review",
            decision_result,
            [status_applied, human_applied],
            f"{decision_result.provider} reviewed the validation verdict ({' · '.join(bits)})",
        )

    return final_status


def _normalize_categories(issues: Sequence[ValidationIssueDraft]) -> None:
    """A category outside the value list reads as the closest stage word."""
    # validation_category is an enum (value list): a model value outside the
    # list maps to the closest stage word — the field is required (str).
    _vc_allowed = frozenset(
        str(entry["key"]) for entry in get_value_lists().get("validation_category", [])
    )
    if _vc_allowed:
        for issue in issues:
            if str(issue.category) not in _vc_allowed:
                original = str(issue.category)
                matched = match_plan_value(original, sorted(_vc_allowed))
                issue.category = matched if matched is not None else "specification"
                logger.warning(
                    "validator category normalized",
                    ref=str(issue.ref),
                    dropped=original,
                    mapped=str(issue.category),
                )


@dataclass(frozen=True)
class _Pass:
    """What one pass of the validator found and wrote."""

    report: dict[str, Any]
    status: str
    issues: list[ValidationIssueDraft]
    draft: ValidatorOutput
    # The issues that hold up the pass.
    blocking: list[ValidationIssueDraft]
    # Those of them the user has not left as they are: theirs to decide.
    undecided: list[ValidationIssueDraft]
    # Those of them a repair may still take by itself, with the key of each.
    repairable: dict[str, ValidationIssueDraft]
    # What the state keeps about the open issues of this report.
    marks: dict[str, Any]
    # The open points the user has neither answered nor left as they are, those that block and
    # the remarks: what may still be asked.
    new_blocking: int
    new_remarks: int


def _fingerprint(item: ItemRecord) -> str:
    """What an item says, as a fingerprint: an approval or a change of how far it has come writes
    a new version that says the same. The epic of a story is part of what it says."""
    if epic := _epic_of(item):
        return _fingerprint_of({**item["content"], "epic": epic})
    return _fingerprint_of(item["content"])


def _fingerprint_of(content: Mapping[str, Any]) -> str:
    words = {field: value for field, value in content.items() if field not in hand.LIFECYCLE_FIELDS}
    written = json.dumps(words, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(written.encode("utf-8")).hexdigest()[:16]


# The name under which the frame of the specification stands in what a check read.
FRAME = "frame"


def spec_snapshot(record: ArtifactRecord | None, items: Sequence[ItemRecord]) -> dict[str, str]:
    """What the specification says: each requirement and the frame, as fingerprints."""
    said = {str(item["key"]): _fingerprint(item) for item in items}
    if record is not None:
        content = cast("Mapping[str, Any]", record["content"])
        said[FRAME] = _fingerprint_of(content)
    return said


def _changed_since(
    state: Mapping[str, Any], previous: Sequence[ItemRecord], now: Mapping[str, str]
) -> dict[str, list[str]]:
    """For each open issue of the last pass, by key: the items it flags that no longer say what
    they said when it was described (`now` are the fingerprints of the items as they are)."""
    recorded = state.get("described_as") or {}
    found = {}
    for item in previous:
        if validation_checks.is_code_title(str(item["content"].get("title"))):
            continue
        before = recorded.get(str(item["key"])) or {}
        changed = sorted(key for key, said in before.items() if now.get(key) != said)
        if changed:
            found[str(item["key"])] = changed
    return found


def _previous_view(
    state: Mapping[str, Any], item: ItemRecord, changed: Mapping[str, Sequence[str]]
) -> ItemRecord:
    """An issue of the last pass as the validator reads it: with the items it flags that changed
    since, and what the user answered about any of them."""
    answered = state.get("settled_issues") or {}
    extra: dict[str, object] = {}
    if condition := (state.get("pass_conditions") or {}).get(str(item["key"])):
        extra["pass_condition"] = condition
    if since := changed.get(str(item["key"])):
        extra["changed_since"] = list(since)
    if said := [answered[key] for key in sorted(_flagged(item)) if key in answered]:
        extra["the_user_said"] = said
    if not extra:
        return item
    return cast("ItemRecord", {**item, "content": {**item["content"], **extra}})


def _closed_by_the_user(
    closed: Mapping[str, Mapping[str, Any]], issue: ValidationIssueDraft
) -> bool:
    return points.is_held(
        closed, str(issue.carries), issue.title, [_key_of(flag) for flag in issue.flags]
    )


def _same_words(first: object, second: object) -> bool:
    return " ".join(str(first).split()).casefold() == " ".join(str(second).split()).casefold()


def _repeated(
    draft: ValidatorOutput,
    previous: Sequence[ItemRecord],
    changed: Mapping[str, Sequence[str]],
    texts: Sequence[str],
) -> list[str]:
    """The issues whose items changed that this pass keeps open without describing them again:
    not listed, listed in the earlier words, or with no words of the documents as they are now
    (`texts`) that show the problem."""
    verdicts = {entry.issue: entry for entry in draft.previous}
    listed = {str(issue.carries): issue for issue in draft.issues if issue.carries is not None}
    found = []
    for item in previous:
        key = str(item["key"])
        if key not in changed:
            continue
        verdict, again = verdicts.get(key), listed.get(key)
        if again is None and verdict is not None and verdict.status == "fixed":
            continue
        if (
            again is None
            or _same_words(again.description, item["content"].get("description"))
            or verdict is None
            or not decided.quoted(verdict.quote, texts)
        ):
            found.append(key)
    return found


def _texts_of(value: object) -> list[str]:
    """Every text a content holds, however deep."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, Mapping):
        return [text for entry in value.values() for text in _texts_of(entry)]
    if isinstance(value, list):
        return [text for entry in value for text in _texts_of(entry)]
    return []


def _ask_again_about(keys: Sequence[str]) -> str:
    return (
        f"\nYour answer kept {', '.join(keys)} open without describing it against the documents "
        "as they are now, although the items it flags changed (`changed_since`). Read those items "
        "again. Where the problem is gone, say `fixed`. Where it is still there, list it again "
        "with `carries`, describe what the current words say, and give in `quote` words copied "
        "from the current documents that show it."
    )


@dataclass(frozen=True)
class _Written:
    """The issues a pass wrote, against those of the last one."""

    previous: Sequence[ItemRecord]
    issues: Sequence[ValidationIssueDraft]
    # For an issue of the last pass, by key: the ref of the one that carries it.
    carried_by: Mapping[str, str]
    # The key each issue got, by ref.
    keys: Mapping[str, str]


def _marks(
    state: Mapping[str, Any],
    written: _Written,
    stale: Mapping[str, Sequence[str]],
    now: Mapping[str, str],
) -> dict[str, Any]:
    """What the state keeps about the issues just written: which the user left, the answers to
    pick from, what each was described against, and which were not described again although
    their items changed (`stale`, by the key of the last pass)."""
    previous, issues = written.previous, written.issues
    carried_by, keys = written.carried_by, written.keys
    left = dict(state.get("left_points") or {})
    choices = dict(state.get("point_choices") or {})
    conditions = dict(state.get("pass_conditions") or {})
    described = dict(state.get("described_as") or {})
    came_from = {ref: old for old, ref in carried_by.items()}
    earlier = {str(item["key"]): item for item in previous}
    still_stale: dict[str, list[str]] = {}
    for issue in issues:
        ref = str(issue.ref)
        key, old = keys[ref], came_from.get(ref)
        flags = [_key_of(flag) for flag in issue.flags]
        if old is not None and old in earlier:
            before = earlier[old]
            if points.is_held(left, old, before["content"].get("title"), _flagged(before)):
                left[key] = {"title": str(issue.title), "items": flags}
        offered = [
            {
                "text": " ".join(choice.text.split()),
                "effect": choice.effect,
                "needs": " ".join(str(choice.needs or "").split()) or None,
            }
            for choice in issue.user_choices
            if choice.text.strip()
        ]
        # A problem that comes back is held to what it was first said to take.
        held = conditions.get(old) if old is not None else None
        if condition := held or " ".join(issue.pass_condition.split()):
            conditions[key] = condition
        if offered:
            choices[key] = offered
        elif old is not None and ref == f"carried-{old}" and old in choices:
            choices[key] = choices[old]
        if old is not None and old in stale:
            still_stale[key] = list(stale[old])
            described[key] = dict((state.get("described_as") or {}).get(old) or {})
        else:
            described[key] = {flag: now[flag] for flag in flags if flag in now}
    return {
        "left_points": left,
        "point_choices": choices,
        "pass_conditions": conditions,
        "described_as": described,
        "stale_points": still_stale,
    }


_SCOPES = {
    True: "The specification and the backlog.",
    False: (
        "The specification alone: the user has not reviewed it, and no backlog is written yet. "
        "Report nothing about stories, epics or a backlog."
    ),
}


def _look(
    state: Mapping[str, Any],
    spec_now: Mapping[str, str],
    backlog_now: Mapping[str, str],
    *,
    backlog: bool,
) -> tuple[rounds.Look, frozenset[str]]:
    """What this check looks at, and what was taken out since the last one."""
    checked_spec = state.get("checked_spec") or {}
    checked_backlog = state.get("checked_backlog") or {}
    changed = rounds.changed_since(checked_spec, spec_now)
    removed = rounds.removed_since(checked_spec, spec_now)
    if backlog:
        changed |= rounds.changed_since(checked_backlog, backlog_now)
        removed |= rounds.removed_since(checked_backlog, backlog_now)
    look = rounds.Look(
        final=backlog,
        full_spec=not checked_spec or (not backlog and bool(state.get("full_recheck"))),
        full_backlog=backlog and not checked_backlog,
        changed=changed,
    )
    return look, removed


def _review_of(look: rounds.Look, removed: Collection[str]) -> str:
    """What the validator is asked to do in this pass."""
    items = ", ".join(sorted(look.changed - {FRAME})) or "(none)"
    if FRAME in look.changed:
        items += "; the frame of the specification"
    if removed:
        items += f"; taken out: {', '.join(sorted(removed))}"
    if not look.final:
        if look.full_spec:
            return "A full review: list every problem of the specification."
        return (
            "A verification of the specification, which was reviewed in full before. Settle each "
            "issue of the last pass and each request. List a new problem only when it lives in "
            "what changed since, or a change took away something that is now missing, and it is "
            f"serious. What changed: {items}."
        )
    approved = (
        ""
        if look.full_spec
        else " The user approved the specification: report a new problem of it only when it is of "
        "high severity, or when it lives in what changed."
    )
    if look.full_backlog:
        return (
            "The check of the finished documents: review the backlog in full, and whether it "
            f"matches the specification.{approved}"
        )
    return (
        "A verification of the finished documents. Settle each issue of the last pass and each "
        "request. List a new problem only when it lives in what changed since the last check and "
        f"it is serious. What changed: {items}.{approved}"
    )


def _requests_to_verify(
    state: Mapping[str, Any], config: Mapping[str, Any] | RunnableConfig, *, backlog: bool
) -> list[ledger.Request]:
    """The changes the user asked for in their own words that this check verifies: those of the
    specification, and at the check of the finished documents those of the backlog. Each is
    verified once; one that is not done becomes an open point."""
    checked = set(state.get("checked_requests") or [])
    handled = state.get("handled_requests") or {}
    steps = {ledger.ENGINEER, ledger.BACKLOG} if backlog else {ledger.ENGINEER}
    found: dict[tuple[str, str], ledger.Request] = {}
    every = ledger.requests_of(
        state.get("checkpoint_outcomes", []), _messages_by_step(state, config)
    )
    for entry in every:
        passed_on = (handled.get(entry.key) or {}).get("action") == ledger.FOR_BACKLOG
        step = ledger.BACKLOG if passed_on else entry.step
        if not entry.own or entry.key in checked or step not in steps:
            continue
        about = (step, entry.text.casefold())
        before = found.get(about)
        keys = (*before.keys, entry.key) if before else (entry.key,)
        first = before.key if before else entry.key
        found[about] = ledger.Request(first, entry.text, keys, step, own=True)
    return list(found.values())


def _request_lines(
    requests: Sequence[ledger.Request], handled: Mapping[str, Mapping[str, str]]
) -> str:
    lines = []
    for entry in requests:
        said = next((handled[key] for key in reversed(entry.keys) if key in handled), None)
        lines.append(
            json.dumps(
                {
                    "id": entry.key,
                    "asked": entry.text,
                    "the_step_said": "nothing"
                    if said is None
                    else f"{said.get('action')}: {said.get('note', '')}",
                },
                ensure_ascii=False,
            )
        )
    return "\n".join(lines) or "(none)"


# How the ref of the point of a request begins: one the run knows is not done, and one that only
# the check calls not done.
_ASKED = "asked"
_DOUBTED = "doubted"


def _request_issues(
    found: Sequence[rounds.OpenRequest],
) -> list[ValidationIssueDraft]:
    return [
        ValidationIssueDraft(
            ref=f"{_ASKED if entry.by_code else _DOUBTED}-{entry.request.key}",
            title=entry.title,
            category="backlog" if entry.request.step == ledger.BACKLOG else "specification",
            severity="high",
            description=entry.description,
            suggestion=None,
            flags=[],
        )
        for entry in found
    ]


# The most characters the title of an item has.
TITLE_LENGTH = 60


def _check_issues(
    model_results: Mapping[str, tuple[str, str]], look: rounds.Look, *, serious: bool
) -> list[ValidationIssueDraft]:
    """A point for each check of the list that failed with nothing to act on: one the validator
    did not make, and in a full review one it failed while it listed nothing serious."""
    found = []
    for check in validation_checks.checks_of(validation_checks.MODEL_CHECKS, backlog=look.final):
        result, note = model_results.get(check.id, ("failed", ""))
        about_backlog = check.id in validation_checks.BACKLOG_CHECKS
        not_made = check.id not in model_results
        unbacked = result == "failed" and look.full(about_backlog) and not serious
        if not (not_made or unbacked):
            continue
        found.append(
            ValidationIssueDraft(
                ref=f"check-{check.id}",
                title=review.cut_between_words(f"{rounds.CHECK_TITLE}{check.text}", TITLE_LENGTH),
                category="backlog" if about_backlog else "specification",
                severity="medium",
                description=note
                or f"The validator did not report the check '{check.text}', so it was not made.",
                suggestion=None,
                flags=[],
            )
        )
    return found


def _is_certain(issue: ValidationIssueDraft) -> bool:
    """Whether a point is a fact the code holds, not a judgement of a model: a finding of the
    checks of the code, or a request of the user that the run knows is not done. A check of the
    list that the validator failed is its judgement, so it is none."""
    title = str(issue.title)
    if str(issue.ref).startswith(f"{_ASKED}-"):
        return True
    return validation_checks.is_code_title(title) and not title.startswith(rounds.CHECK_TITLE)


def _answers_carried(state: Mapping[str, Any], written: _Written) -> dict[str, Any]:
    """What the user answered about the issues that are still open, under their new keys: how
    often, and the value they typed."""
    answered = state.get("answered_points") or {}
    awaited = state.get("awaited_values") or {}
    found: dict[str, dict[str, Any]] = {"answered_points": {}, "awaited_values": {}}
    for old, ref in written.carried_by.items():
        if ref not in written.keys or not answered.get(old):
            continue
        key = written.keys[ref]
        found["answered_points"][key] = int(answered[old])
        if old in awaited:
            found["awaited_values"][key] = awaited[old]
    return found


def _standing_of(
    state: Mapping[str, Any],
    written: _Written,
    look: rounds.Look,
    blocking: Collection[str],
) -> dict[str, Any]:
    """Where each open issue of this report stands: a remark or not, whether a repair may take
    it, how many repairs have left it open, and whether the user accepted it. `blocking` names
    the issues that block, by ref."""
    came_from = {ref: old for old, ref in written.carried_by.items()}
    aimed = set(state.get("targeted_points") or [])
    before = state.get("fix_rounds") or {}
    accepted = state.get("accepted_points") or {}
    remarks, quiet, repairs, still_accepted = [], [], {}, {}
    for issue in written.issues:
        ref = str(issue.ref)
        key, old = written.keys[ref], came_from.get(ref)
        if old is not None and (count := int(before.get(old, 0)) + (old in aimed)):
            repairs[key] = count
        flags = {_key_of(flag) for flag in issue.flags}
        if not flags & look.changed and points.is_held(accepted, old or "", issue.title, flags):
            still_accepted[key] = {"title": str(issue.title), "items": sorted(flags)}
        if ref in blocking:
            continue
        remarks.append(key)
        quiet.append(key)  # no repair takes a remark unless the user chooses it
    return {
        "remarks": remarks,
        "quiet_points": quiet,
        "fix_rounds": repairs,
        "accepted_points": still_accepted,
        "targeted_points": [],
        "full_recheck": False,
        "recheck_offered": False,
    }


def _requests_after(
    state: Mapping[str, Any],
    written: _Written,
    unmet: Sequence[ledger.Request],
    verified: Sequence[ledger.Request],
) -> dict[str, Any]:
    """Which open issues stand for requests of the user after this check. A request the step had
    declined and the check finds done is settled. One that no step answered with something the
    code can hold stays in the ledger, so the run still says it was not confirmed."""
    before = state.get("request_points") or {}
    standing = {
        written.keys[new]: list(before[old])
        for old, new in written.carried_by.items()
        if old in before and new in written.keys
    }
    for entry in unmet:
        for ref in (f"{_ASKED}-{entry.key}", f"{_DOUBTED}-{entry.key}"):
            if ref in written.keys:
                standing[written.keys[ref]] = list(entry.keys or (entry.key,))
    open_ones = {key for keys in standing.values() for key in keys}
    open_ones |= {key for entry in unmet for key in entry.keys or (entry.key,)}
    done = {key for entry in verified for key in entry.keys or (entry.key,)} - open_ones
    done |= {key for keys in before.values() for key in keys} - open_ones
    handled = dict(state.get("handled_requests") or {})
    # An answer to a point that this check no longer finds is carried out.
    resolved = {str(item["key"]) for item in written.previous} - written.carried_by.keys()
    for entry in ledger.requests_of(state.get("checkpoint_outcomes", []), []):
        point = ledger.point_of(entry.text)
        if point is not None and point[0] in resolved and entry.key not in handled:
            handled[entry.key] = {"action": "already_met", "note": "Confirmed by the check."}
    for key in done & handled.keys():
        if handled[key].get("action") not in {"applied", "already_met"}:
            handled[key] = {"action": "applied", "note": "Confirmed by the check."}
    checked = [
        *(state.get("checked_requests") or []),
        *(key for entry in verified for key in entry.keys or (entry.key,)),
    ]
    return {
        "request_points": standing,
        "handled_requests": handled,
        "checked_requests": list(dict.fromkeys(checked)),
    }


@dataclass(frozen=True)
class _Judged:
    """What a pass knows when the answer of the validator is in."""

    draft: ValidatorOutput
    previous: Sequence[ItemRecord]
    look: rounds.Look
    code_issues: Sequence[ValidationIssueDraft]
    model_results: Mapping[str, tuple[str, str]]
    # The points the user closed, by key.
    closed: Mapping[str, Mapping[str, Any]]


@dataclass(frozen=True)
class _Gathered:
    """The issues of a report, those among them that block, and what links them to the past."""

    issues: list[ValidationIssueDraft]
    blocking: list[ValidationIssueDraft]
    carried_by: dict[str, str]
    # The requests of the user that stand in the report as not done.
    unmet: list[ledger.Request]


def _requests_not_done(
    state: Mapping[str, Any],
    requests: Sequence[ledger.Request],
    draft: ValidatorOutput,
    language: str,
    closed: Mapping[str, Mapping[str, Any]],
) -> list[tuple[ledger.Request, ValidationIssueDraft]]:
    """The requests this pass finds not done, each with the point it becomes."""
    verdicts = {str(entry.issue): entry for entry in draft.previous}
    handled = state.get("handled_requests") or {}
    found = rounds.requests_not_done(requests, handled, verdicts, language)
    return [
        (entry.request, issue)
        for entry, issue in zip(found, _request_issues(found), strict=True)
        if not _closed_by_the_user(closed, issue)
    ]


def _gather(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    judged: _Judged,
    unmet: Sequence[tuple[ledger.Request, ValidationIssueDraft]],
    *,
    backlog: bool,
) -> _Gathered:
    """The issues of this report: what the validator found, what the code found, the checks that
    failed with nothing to act on, the requests not done, and what is carried from the last pass;
    and which of them block."""
    found = [issue for issue in judged.draft.issues if backlog or str(issue.category) != "backlog"]
    earlier_remarks = _remarks(state, judged.previous)
    asked = [issue for _request, issue in unmet]
    # A model's own point never blocks, whatever ref it gave it.
    for issue in found:
        if str(issue.ref).startswith(f"{_ASKED}-"):
            issue.ref = f"{_DOUBTED}-{issue.ref}"
    serious = any(
        issue.severity != "low" for issue in [*found, *judged.code_issues, *asked]
    ) or any(str(item["key"]) not in earlier_remarks for item in judged.previous)
    check_issues = [
        issue
        for issue in _check_issues(judged.model_results, judged.look, serious=serious)
        if not _closed_by_the_user(judged.closed, issue)
    ]
    code_refs = {
        str(issue.title): str(issue.ref) for issue in [*judged.code_issues, *check_issues, *asked]
    }
    carried, carried_by = _carry_previous(sink, judged.previous, judged.draft, code_refs)
    issues = [*found, *judged.code_issues, *check_issues, *asked, *carried]
    blocking = [issue for issue in issues if _is_certain(issue)]
    return _Gathered(issues, blocking, carried_by, [request for request, _issue in unmet])


@dataclass(frozen=True)
class _Report:
    """What the report of a pass says beside its issues."""

    iteration: int
    backlog: bool
    status: str
    checks: list[dict[str, str]]
    # How many of its issues block.
    open_points: int


def _write_report(  # noqa: PLR0913, PLR0917 - the store, the report and what its issues point at
    sink: ArtifactSink,
    project_id: str,
    said: _Report,
    gathered: _Gathered,
    judged: Sequence[ItemRecord],
    previous: Sequence[ItemRecord],
) -> tuple[dict[str, Any], dict[str, str]]:
    """Write the report and its issues, linked to the items they flag (`judged`) and to the
    issues of the last pass that they carry. Returns the report and the key of each issue by
    ref."""
    known: Known = {
        entry["key"]: {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }
        for entry in judged
    }
    issues = gathered.issues
    _normalize_categories(issues)
    report = sink.create_artifact(
        project_id,
        "validation_report",
        title=(
            f"Verification report, iteration {said.iteration}"
            if said.backlog
            else validation_checks.SPEC_CHECK_TITLE
        ),
        content={
            "iteration": said.iteration if said.backlog else said.iteration - 1,
            "status": said.status,
            "checks": said.checks,
        },
        summary=f"{said.open_points} open point(s), {len(issues) - said.open_points} remark(s)",
    )
    written: dict[str, str] = {}
    keys: dict[str, str] = {}
    for issue in issues:
        content = issue.model_dump(
            mode="json",
            exclude={"ref", "flags", "carries", "user_choices", "pass_condition"},
        )
        content["status"] = "open"  # the schema's readOnly lifecycle field (§2.3)
        item = dict(
            sink.add_item(report["artifact_id"], "validation_issue", content, ref=issue.ref)
        )
        written[str(issue.ref)] = str(item["item_id"])
        keys[str(issue.ref)] = str(item["key"])
        # flags cite item keys: a model word that isn't a key is dropped
        # (logged) — the model sometimes writes a topic word like "backlog"
        # instead of a specific item key such as "US-001".
        _valid_flags = [f for f in issue.flags if _key_of(f) in known]
        _dropped_flags = [_key_of(f) for f in issue.flags if f not in _valid_flags]
        if _dropped_flags:
            logger.warning(
                "validator flags normalized",
                issue_ref=str(issue.ref),
                dropped=_dropped_flags,
            )
        _link_each(sink, str(item["item_id"]), "flags", known, _valid_flags)
    # A carried issue supersedes the one of the last pass that it is, so the history of a problem
    # reads as one line and no count takes it twice.
    previous_ids = {str(item["key"]): str(item["item_id"]) for item in previous}
    for old_key, new_ref in gathered.carried_by.items():
        if old_key in previous_ids and new_ref in written:
            _add_link(
                sink,
                source_id=written[new_ref],
                target_id=previous_ids[old_key],
                link_type="supersedes",
            )
    return dict(report), keys


def _close_what_was_given(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    draft: ValidatorOutput,
    previous: Sequence[ItemRecord],
    standing: Sequence[ItemRecord],
) -> set[str]:
    """Settle as fixed each issue whose answer was a value of the user that is now written into
    an item the issue flags: that is a fact of the documents, not a judgement. Returns their
    keys."""
    awaited = state.get("awaited_values") or {}
    texts = {str(item["key"]): rounds.words_of(item["content"]) for item in standing}
    closed: set[str] = set()
    for earlier in previous:
        key = str(earlier["key"])
        given = awaited.get(key) or {}
        item = rounds.value_written(_followed(given, standing), texts)
        if not item:
            continue
        closed.add(key)
        note = (
            f"The value you gave ({', '.join(awaited[key]['numbers'])}) is now written in {item}."
        )
        draft.issues = [issue for issue in draft.issues if str(issue.carries) != key]
        draft.previous = [
            *(entry for entry in draft.previous if str(entry.issue) != key),
            PreviousIssueVerdict(issue=key, status="fixed", note=note, quote=None),
        ]
        title = earlier["content"].get("title")
        sink.add_notes([{"kind": "finding", "text": f"Closed: {title}. {note}"}])
    return closed


def _followed(awaited: Mapping[str, Any], standing: Sequence[ItemRecord]) -> dict[str, Any]:
    """What is awaited, looked for also in the items that replaced a flagged one: a number that
    any item they replaced held then is not new in them."""
    had = dict(awaited.get("had") or {})
    keys = {str(item["key"]) for item in standing}
    successors: dict[str, set[str]] = {}
    for item in standing:
        for link in item.get("links") or []:
            if link["link_type"] != "supersedes":
                continue
            for old in (str(target) for target in link["targets"]):
                if old in had and old not in keys:
                    successors.setdefault(str(item["key"]), set()).update(had[old])
    for key, numbers in successors.items():
        had[key] = sorted(numbers.union(had.get(key) or []))
    return {**awaited, "had": had}


def _settled_for_validation(items: Sequence[ItemRecord]) -> str:
    """What the analysis settled, by the user or from the interviews, one line each: the issues
    that were resolved and the assumptions that were confirmed."""
    standing = [
        item
        for item in sorted(items, key=lambda entry: str(entry["key"]))
        if item["review_status"] != "superseded"
    ]
    lines = [
        f"- {item['content'].get('title')}: {' '.join(str(item['content']['resolution']).split())}"
        for item in standing
        if item["kind"] in decided.ISSUE_KINDS
        and item["content"].get("status") == "resolved"
        and item["content"].get("resolution")
    ]
    lines += [
        f"- {item['content'].get('title')}: this assumption is confirmed: "
        f"{' '.join(str(item['content'].get('statement')).split())}"
        for item in standing
        if item["kind"] == "assumption" and item["content"].get("validation_status") == "confirmed"
    ]
    lines += [
        f"- {item['content'].get('title')}: this assumption was written after the user corrected "
        f"it: {' '.join(str(item['content'].get('statement')).split())}"
        for item in standing
        if decided.after_a_correction(item, items)
    ]
    return "\n".join(lines) or "(none)"


def _validate(
    state: REState, runnable_config: RunnableConfig | Mapping[str, Any], *, backlog: bool
) -> _Pass:
    """Judge the specification, with the backlog when there is one, and write the report."""
    cfg = _run_config(state)
    sink = _sink(runnable_config)

    spec_record = sink.read_artifact(state["project_id"], "requirement_specification")
    spec_items = live_items(sink, spec_record)
    backlog_items = (
        live_items(sink, sink.read_artifact(state["project_id"], "product_backlog"))
        if backlog
        else []
    )
    closed = state.get("dismissed_points") or {}
    analysis_items: list[ItemRecord] = []
    analysis_record = sink.read_artifact(state["project_id"], "requirements_analysis")
    if analysis_record is not None:
        analysis_items = sink.read_items(analysis_record["artifact_id"])
    open_issues = decided.open_issues(
        [entry for entry in analysis_items if entry["review_status"] != "superseded"]
    )
    previous = []
    for earlier in _previous_issues(sink, state):
        if points.is_held(
            closed, str(earlier["key"]), earlier["content"].get("title"), _flagged(earlier)
        ):
            # The same point listed twice is closed with the one the user closed.
            _close_issue(sink, earlier, "dismissed")
        elif backlog or str(earlier["content"].get("category")) != "backlog":
            previous.append(earlier)

    # The checks the code makes: the links of the trace, and the shapes that always fail a test.
    findings = validation_checks.trace_findings(
        spec_items,
        backlog_items,
        {str(entry["key"]) for entry in analysis_items if entry["kind"] == "analyzed_requirement"},
    )
    findings = [
        finding
        for finding in findings
        if backlog or finding.check not in validation_checks.BACKLOG_CHECKS
    ]
    code_issues = [
        issue
        for issue in [*_code_issue_drafts(findings), *untestable_issues(spec_items)]
        if not _closed_by_the_user(closed, issue)
    ]

    iteration = int(state["iteration_count"]) + 1
    standing = [
        *spec_items,
        *live_items(sink, sink.read_artifact(state["project_id"], "product_backlog")),
    ]
    now = {str(item["key"]): _fingerprint(item) for item in standing}
    changed = _changed_since(state, previous, now)
    spec_now = spec_snapshot(spec_record, spec_items)
    backlog_now = {str(item["key"]): _fingerprint(item) for item in backlog_items}
    look, removed = _look(state, spec_now, backlog_now, backlog=backlog)
    requests = _requests_to_verify(state, runnable_config, backlog=backlog)
    handled = state.get("handled_requests") or {}
    inputs = {
        "output_language": _language(cfg),
        "idea": str(state.get("initial_intent") or ""),
        "decisions": _instruction(
            _user_decisions(state, runnable_config), _own_work_for_validation(sink, spec_record)
        )
        or "(none: the user answered no question and asked for nothing)",
        "checklist": validation_checks.checklist_lines(backlog=backlog),
        "scope": _SCOPES[backlog],
        "review": _review_of(look, removed),
        "requests": _request_lines(requests, handled),
        "specification": _specification_for_validation(spec_record, spec_items),
        "replaced": _replaced_for_validation(sink, spec_record, state.get("earlier_wording") or {}),
        "backlog": prompt_views(backlog_items)
        if backlog_items
        else "(none)"
        if backlog
        else "(not written yet)",
        "open_issues": prompt_views(cast("list[ItemRecord]", open_issues))
        if open_issues
        else "(empty)",
        "settled": _settled_for_validation(analysis_items),
        "previous_issues": prompt_views(
            [
                _previous_view(state, item, changed)
                for item in previous
                if not validation_checks.is_code_title(str(item["content"].get("title")))
            ]
        )
        or "(none: this is the first pass)",
        "iteration": str(iteration),
    }
    draft: ValidatorOutput = _invoke("validator", runnable_config, ValidatorOutput, inputs)
    texts = [text for item in standing for text in _texts_of(item["content"])]
    if repeated := _repeated(draft, previous, changed, texts):
        # The earlier words may no longer hold: they are judged once more before the user reads
        # them as what is wrong now.
        inputs["previous_issues"] += _ask_again_about(repeated)
        draft = _invoke("validator", runnable_config, ValidatorOutput, inputs)
        repeated = _repeated(draft, previous, changed, texts)
    for issue in draft.issues:
        if _closed_by_the_user(closed, issue):
            _report_dropped(
                sink, f"The check found a point again that you closed: {issue.title}.", issue=None
            )
    draft.issues = [issue for issue in draft.issues if not _closed_by_the_user(closed, issue)]
    given = _close_what_was_given(sink, state, draft, previous, standing)

    model_results = {
        str(check.check).strip().upper(): (
            _normalized_check(check)["result"],
            str(check.note),
        )
        for check in draft.checks
    }
    checks = validation_checks.check_results(
        model_results, findings, len(untestable_issues(spec_items)), backlog=backlog
    )
    gathered = _gather(
        sink,
        state,
        _Judged(draft, previous, look, code_issues, model_results, closed),
        _requests_not_done(state, requests, draft, str(cfg.output_language), closed),
        backlog=backlog,
    )
    issues, carried_by = gathered.issues, gathered.carried_by
    blocking = gathered.blocking
    final_status = rounds.verdict(blocking)
    if backlog:
        certain = [issue for issue in blocking if _is_certain(issue)]
        reviewed = _reviewed_status(
            final_status, blocking, certain, (len(spec_items), len(backlog_items), iteration)
        )
        if reviewed == "pass" and final_status == "fail":
            final_status, blocking = "pass", []
        elif reviewed == "fail" and final_status == "pass":
            # A verdict with no point behind it gives the user nothing to decide.
            sink.add_notes(
                [
                    {
                        "kind": "finding",
                        "text": "The decision review doubts that the documents pass; read the "
                        "remarks of the report.",
                    }
                ]
            )

    report, keys = _write_report(
        sink,
        state["project_id"],
        _Report(iteration, backlog, final_status, checks, len(blocking)),
        _Gathered(issues, blocking, carried_by, gathered.unmet),
        [*spec_items, *backlog_items],
        previous,
    )

    stale = {key: changed[key] for key in repeated if key not in given}
    written_now = _Written(previous, issues, carried_by, keys)
    marks = _marks(state, written_now, stale, now)
    marks.update(_standing_of(state, written_now, look, {str(issue.ref) for issue in blocking}))
    marks.update(_requests_after(state, written_now, gathered.unmet, requests))
    marks.update(_answers_carried(state, written_now))
    marks["checked_spec"] = spec_now
    if backlog:
        marks["checked_backlog"] = backlog_now
    not_left = [
        issue
        for issue in issues
        if not points.is_held(
            marks["left_points"],
            keys[str(issue.ref)],
            issue.title,
            [_key_of(flag) for flag in issue.flags],
        )
    ]
    holding = {str(issue.ref) for issue in blocking}
    undecided = [issue for issue in not_left if str(issue.ref) in holding]
    new = [
        str(issue.ref) in holding
        for issue in not_left
        if not marks["answered_points"].get(keys[str(issue.ref)])
    ]
    repairable = {
        keys[str(issue.ref)]: issue
        for issue in undecided
        if keys[str(issue.ref)] not in marks["request_points"]
        and not rounds.capped(marks["fix_rounds"], keys[str(issue.ref)])
    }
    return _Pass(
        dict(report),
        final_status,
        issues,
        draft,
        blocking,
        undecided,
        repairable,
        marks,
        sum(new),
        len(new) - sum(new),
    )


@safe_node
def spec_check_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Check the specification before the user reviews it, and send it back to the requirement
    engineer once when a point blocks it; the review that follows says what is still open. The
    first check of a run is a full review, and the later ones verify what changed."""
    runnable_config = config or {}
    sink = _sink(runnable_config)
    repaired = state.get("repairing") == "specification"
    checked = _validate(state, runnable_config, backlog=False)
    repair = (
        bool(checked.repairable) and not repaired and _room_for(runnable_config, SPEC_REPAIR_STEPS)
    )
    _tell_user(sink, checked.draft)
    if repair:
        sink.add_notes(
            [
                {
                    "kind": "finding",
                    "text": (
                        f"The check of the specification found {len(checked.repairable)} "
                        "issue(s) to repair; "
                        "it goes back to be repaired once before your review."
                    ),
                }
            ]
        )
    return {
        "validation_report": checked.report,
        "current_stage": "specification",
        "repairing": "specification" if repair else "",
        "repair_fresh": repair,
        # Compared by this pass; the next rework keeps its own.
        "earlier_wording": {},
        **checked.marks,
        "targeted_points": list(checked.repairable) if repair else [],
    }


@safe_node
def validator_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Validate the specification with its backlog. What the backlog manager can fix goes back to
    it; the specification the user approved is left as it is, with its issues in the report."""
    cfg = _run_config(state)
    runnable_config = config or {}
    sink = _sink(runnable_config)
    checked = _validate(state, runnable_config, backlog=True)
    iteration = int(state["iteration_count"]) + 1
    issues = checked.blocking
    fixable = [
        key
        for key, issue in checked.repairable.items()
        if str(issue.category) in validation_checks.BACKLOG_CATEGORIES
    ]
    goes_back = (
        checked.status == "fail"
        and bool(fixable)
        and iteration < cfg.parameters.max_iterations
        and _room_for(runnable_config, BACKLOG_REPAIR_STEPS)
    )
    # What is left for the user to decide is asked now, while the run can still act on it: a
    # point that blocks and that they have said nothing about, and, once in a run, the remarks.
    asked_before = any(
        outcome["node"] == "ask_open_issues" for outcome in state.get("checkpoint_outcomes", [])
    )
    asks = (
        not goes_back
        and bool(checked.new_blocking or (checked.new_remarks and not asked_before))
        and _pauses_at("ask_open_issues", cfg.review_checkpoints)
        and _room_for(runnable_config, OPEN_ISSUE_STEPS)
    )
    updates: dict[str, Any] = {
        "validation_report": checked.report,
        "iteration_count": iteration,
        "repairing": "backlog" if goes_back else "",
        "repair_fresh": goes_back,
        **checked.marks,
        "targeted_points": fixable if goes_back else [],
    }
    if goes_back or asks:
        updates["current_stage"] = "validation"
    else:
        # §2.1: a run whose documents still fail is not a failed run: they are delivered with the
        # issues of this report still open, which the reader must know.
        updates["status"] = "succeeded"
        updates["current_stage"] = "done"
    if asks:
        found = (
            f"The validation did not pass after {iteration} round(s): "
            f"{len(issues)} issue(s) are open. You are asked how to fix them."
            if checked.status == "fail"
            else f"The validation passed. {checked.new_remarks} remark(s) are listed for you: "
            "say how to fix any of them, or leave them empty and the run ends."
        )
        sink.add_notes([{"kind": "finding", "text": found}])
    elif checked.status == "fail" and not goes_back and issues:
        rest = len(issues) - sum(
            str(issue.category) in validation_checks.BACKLOG_CATEGORIES for issue in issues
        )
        notes = [
            f"Delivered with open issues: the validation did not pass after {iteration} "
            f"round(s), and {len(issues)} issue(s) of the last report are still open."
        ]
        if rest:
            notes.append(
                f"{rest} of them are in the specification you approved or in the analysis; "
                "nothing there changes without you. Send a message to change it."
            )
        sink.add_notes([{"kind": "finding", "text": text} for text in notes])
    _tell_user(sink, checked.draft)
    unanswered = [] if goes_back else _open_requests(state, runnable_config)
    if unanswered:
        sink.add_report(
            "\n".join(["Not confirmed as done:"] + [f"- {entry.text}" for entry in unanswered])
        )
    # A run that ends says what is still open, also when the documents pass with remarks.
    if not goes_back and not asks and checked.draft.issues:
        sink.add_report(_what_to_do_next(checked.draft.issues, str(cfg.output_language)))
    return {
        **updates,
        "response_validator_status": checked.status,
        # Compared by this pass; the next rework keeps its own.
        "earlier_wording": {},
    }


# ---------------------------------------------------------------------------
# The checkpoint factory (HITL per the v1 option keys: approval or feedback)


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


# The reviews whose user decides about the open issues of the analysis.
ISSUE_REVIEWS = frozenset({"checkpoint_analysis", "checkpoint_spec"})


# What a run that ends with open issues tells the user: the head, the line that carries the fix
# the validation suggests, the line for the issues not listed, and how to go on.
_NEXT_STEP_WORDS = {
    "en": (
        "What you can do next: {count} point(s) are still open, and the run has ended. Nothing "
        "more changes by itself.",
        "  - Suggested: {suggestion}",
        "- and {count} more in the verification report.",
        "To have them changed, send a message that says what each point should be (you can copy a "
        "suggestion above and correct it).",
    ),
    "vi": (
        "Bạn có thể làm tiếp: còn {count} điểm chưa xong và lượt chạy đã kết thúc. Không có gì "
        "tự thay đổi thêm.",
        "  - Gợi ý: {suggestion}",
        "- và {count} điểm nữa trong báo cáo kiểm tra.",
        "Để sửa, hãy gửi tin nhắn nói rõ mỗi điểm nên thế nào (có thể chép gợi ý ở trên rồi chỉnh "
        "lại).",
    ),
}
NEXT_STEP_ISSUES = 5


def _what_to_do_next(issues: Sequence[Any], language: str) -> str:
    """The open issues of the last report, the most severe first, with what the user can do."""
    head, suggested, more, how = _NEXT_STEP_WORDS.get(language, _NEXT_STEP_WORDS["en"])
    ranked = sorted(issues, key=lambda issue: {"high": 0, "medium": 1}.get(str(issue.severity), 2))
    lines = [head.format(count=len(ranked))]
    for issue in ranked[:NEXT_STEP_ISSUES]:
        lines.append(f"- {issue.title}")
        if issue.suggestion:
            lines.append(suggested.format(suggestion=" ".join(str(issue.suggestion).split())))
    if len(ranked) > NEXT_STEP_ISSUES:
        lines.append(more.format(count=len(ranked) - NEXT_STEP_ISSUES))
    # The blank line keeps the closing words out of the last item of the list.
    return "\n".join([*lines, "", how])


def _report_points(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    language: str,
    left: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """A question for each open point of the last report that the user has not answered yet, and
    has not left as it is when `left` names what they left."""
    issues = [
        item
        for item in _unanswered(state, _issues_of_the_rework(sink, state))
        if not points.is_held(
            left or {}, str(item["key"]), item["content"].get("title"), _flagged(item)
        )
    ]
    stale = state.get("stale_points") or {}
    answered = state.get("settled_issues") or {}
    remarks = _remarks(state, issues)
    repairs = state.get("fix_rounds") or {}
    capped = {
        str(item["key"])
        for item in issues
        if str(item["key"]) not in remarks and rounds.capped(repairs, str(item["key"]))
    }
    conditions = state.get("pass_conditions") or {}
    notes = {}
    for item in issues:
        key = str(item["key"])
        notes[key] = [
            *points.standing_note(
                language,
                remark=key in remarks,
                repairs=repairs[key] if key in capped else 0,
                condition=conditions.get(key, ""),
            ),
            *points.notes_of(item, language, stale.get(key, []), answered),
        ]
    return points.report_points(
        issues,
        language,
        state.get("point_choices"),
        notes,
        remarks=remarks,
        capped=capped,
    )


def _unanswered(state: Mapping[str, Any], issues: Sequence[ItemRecord]) -> list[ItemRecord]:
    """The points the user has said nothing about. One they answered is not asked again: it stays
    in the report, and a message of theirs asks for more."""
    answered = state.get("answered_points") or {}
    return [item for item in issues if not answered.get(str(item["key"]))]


def _points_of_a_review(
    sink: ArtifactSink, state: Mapping[str, Any], node_id: str, language: str
) -> list[dict[str, Any]]:
    """The open points a review lists, each to be answered or left: what the check of the
    specification found, at its review, the open issues of the analysis, and at the review of the
    analysis the assumptions that nobody has confirmed."""
    found: list[dict[str, Any]] = []
    report = state.get("validation_report")
    checked = report and str(report.get("title")) == validation_checks.SPEC_CHECK_TITLE
    if node_id == "checkpoint_spec" and checked:
        found += _report_points(sink, state, language)
    analysis = sink.read_artifact(state["project_id"], "requirements_analysis")
    live = live_items(sink, analysis)
    answered = _answered_issues(state, live)
    found += points.analysis_points(
        [item for item in decided.open_issues(live) if str(item["key"]) not in answered], language
    )
    if node_id == "checkpoint_analysis":
        found += points.assumption_points(_with_the_replaced(sink, analysis), language)
    return found


_SPEC_CHECK_WORDS = {
    "en": (
        "The check of the specification passed.",
        "The check of the specification left {count} point(s) open; they are listed below.",
        "{count} remark(s) are listed after them; they block nothing.",
        "{count} point(s) you already answered stay in the report and are not asked again.",
        "{count} point(s) you answered are still open, so the documents do not pass yet. To "
        "have them fixed, ask for changes and say how.",
    ),
    "vi": (
        "Bước kiểm tra đặc tả đã đạt.",
        "Bước kiểm tra đặc tả còn {count} điểm chưa xong, liệt kê bên dưới.",
        "{count} ghi chú liệt kê sau đó; chúng không chặn gì.",
        "{count} điểm bạn đã trả lời vẫn nằm trong báo cáo và không hỏi lại.",
        "{count} điểm bạn đã trả lời vẫn chưa xong nên tài liệu chưa đạt. Muốn sửa, hãy yêu cầu "
        "thay đổi và nói cách sửa.",
    ),
}


def _spec_check_line(sink: ArtifactSink, state: Mapping[str, Any], language: str) -> str:
    """What the check of the specification found, counted by the code; empty without a check."""
    ref = state.get("validation_report")
    if not ref or str(ref.get("title")) != validation_checks.SPEC_CHECK_TITLE:
        return ""
    passed, left, noted, held, stuck = _SPEC_CHECK_WORDS.get(language, _SPEC_CHECK_WORDS["en"])
    every = _issues_of_the_rework(sink, state)
    listed = {str(item["key"]) for item in _unanswered(state, every)}
    remarks = _remarks(state, every)
    keys = {str(item["key"]) for item in every}
    blocking = keys - set(remarks)
    said = [left.format(count=len(blocking & listed))] if blocking & listed else []
    if blocking - listed:
        said.append(stuck.format(count=len(blocking - listed)))
    said = said or [passed]
    if remarked := len(listed - blocking):
        said.append(noted.format(count=remarked))
    if kept := len(keys - listed - blocking):
        said.append(held.format(count=kept))
    return " ".join(said)


def _pauses_at(node_id: str, review_checkpoints: Collection[str]) -> bool:
    """Whether a run with these `review_checkpoints` stops at a checkpoint.

    The settings name the reviews, and the questions of the agents follow them: the questions
    before a review are asked when that review is on, and the questions about the idea or about a
    message when any review is on. A run that stops at nothing asks nothing."""
    if node_id in review_checkpoints:
        return True
    nodes = definition_nodes()
    spec = nodes.get(node_id, {})
    if spec.get("purpose") != "ask":
        return False
    before = spec.get("asks_before")
    if before:
        return before in review_checkpoints
    return any(nodes.get(name, {}).get("purpose") == "review" for name in review_checkpoints)


def _big_rework(sink: ArtifactSink, state: Mapping[str, Any]) -> tuple[int, int] | None:
    """How many requirements the rework under way wrote again or took out, of how many, when that
    is so many that the user is offered a full review again; None otherwise, and when they
    already answered."""
    checked = state.get("checked_spec") or {}
    if not checked or state.get("recheck_offered"):
        return None
    record = sink.read_artifact(state["project_id"], "requirement_specification")
    items = live_items(sink, record)
    now = spec_snapshot(record, items)
    changed = len(
        (rounds.changed_since(checked, now) | rounds.removed_since(checked, now)) - {FRAME}
    )
    total = max(len(items), 1)
    return (changed, total) if rounds.is_big(changed, total) else None


def _what_is_asked(
    sink: ArtifactSink,
    state: REState,
    spec: Mapping[str, Any],
    records: Sequence[ArtifactRecord],
) -> dict[str, Any] | None:
    """The prompt, the options and the questions of a pause at a checkpoint, or None when there
    is nothing to ask, or no document to review."""
    node_id = str(spec["id"])
    language = str(_run_config(state).output_language)
    asked = {"prompt": spec["prompt"], "options": list(spec.get("options", []))}
    if spec.get("revises"):
        found = _report_points(sink, state, language, state.get("left_points"))
        if not found:
            return None
        return {**asked, "questions": [*found, points.other_changes(language)]}
    if spec.get("purpose") == "ask":
        questions = _questions_to_ask(spec, state)
        if node_id == "ask_analysis" and state.get("personas"):
            questions = review.offer_interviewees(questions, language)
        if node_id == "ask_spec" and (big := _big_rework(sink, state)):
            questions = [*questions, points.recheck_question(language, *big)]
        return {**asked, "questions": questions} if questions else None
    if not records:
        return None
    brief = state.get("review_briefs", {}).get(node_id)
    reviewed = review.checkpoint_review(spec, brief)
    if node_id not in ISSUE_REVIEWS:
        return reviewed
    analysis = sink.read_artifact(state["project_id"], "requirements_analysis")
    live = live_items(sink, analysis)
    # What the code counted goes before what the agent says, the first line last added.
    if node_id == "checkpoint_spec":
        left_out = ((brief or {}).get("not_asked") or {}).get("questions") or []
        first = [
            points.not_asked_line(left_out, language),
            _spec_check_line(sink, state, language),
        ]
        # An analysis with nothing open has nothing to say at the review of the specification.
        if decided.open_issues(live):
            first.append(decided.count_line(live, language, _answered_issues(state, live)))
    else:
        every = _with_the_replaced(sink, analysis)
        corrected = sorted(
            str(item["key"]) for item in live if decided.after_a_correction(item, every)
        )
        first = [
            decided.corrected_line(corrected, language),
            decided.assumed_line(len(points.unconfirmed(every)), language),
            decided.count_line(live, language, _answered_issues(state, live)),
        ]
    for line in filter(None, first):
        reviewed["prompt"] = review.with_first_line(line, reviewed["prompt"])
    reviewed["questions"] = [
        *reviewed["questions"],
        *_points_of_a_review(sink, state, node_id, language),
    ]
    return reviewed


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
        if _stop_prior_failure(state):
            return {}
        sink = _sink(config or {})
        cfg = _run_config(state)
        if node_id in ISSUE_REVIEWS:
            # What the user answered just before is closed before they are shown what is open.
            _close_what_the_user_settled(sink, state)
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
        asked = (
            _what_is_asked(sink, state, spec, records)
            if _pauses_at(node_id, cfg.review_checkpoints)
            else None
        )
        if asked is not None:
            payload: dict[str, object] = {
                "node": node_id,
                "prompt": asked["prompt"],
                "options": asked["options"],
                "questions": asked["questions"],
                "allow_edits": bool(spec.get("allow_edits", False)),
                "review_artifacts": review_artifacts,
            }
            return {"status": "interrupted", "current_stage": stage, "interrupt_payload": payload}

        # The review is off, or there is nothing to ask or to show: the run goes on at once, with
        # the default recorded, instead of a pause that has no point.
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
        update: dict[str, Any] = {"checkpoint_outcomes": [outcome], "current_stage": stage}
        if spec.get("revises"):
            update["status"] = "succeeded"  # nothing follows the last questions of a run
        return update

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
ask_open_issues = make_checkpoint("ask_open_issues", "requirement_specification")


# The gateway in front of the models expires single completions that take too
# long (its proxy answers 504 at ~100s). Late interview turns resend the
# transcript each turn, so prompts (and their generation time) grow linearly;
# keeping only this tail bounds them: the conversational nodes answer coherently
# from the recent lines, and no late turn can outgrow the ceiling.
TRANSCRIPT_TAIL = 8


# ---------------------------------------------------------------------------
# The intent router and the state bookkeeping of later runs


# The steps that can start a walk, in the order of the work, each with what it needs to read.
_WORK_ORDER = (
    ("planner", None),
    ("persona_generator", "observations"),
    ("interviewer", "personas"),
    ("analyst", "interview_transcripts"),
    ("requirement_engineer", "analyzed_requirements"),
    ("backlog_manager", "requirement_specification"),
)


def _reachable_target(target: str, state: REState) -> str:
    """The step the router sends the message to: the one it chose when the project holds what that
    step reads, and otherwise the step that makes what is missing, the earliest one first. A new
    project holds nothing, so any choice leads to the planner."""
    # The persona generator is a step of the chain only for a message about the interviewees: a
    # later step reads the personas, not the research that made them.
    order = [step for step in _WORK_ORDER if step[0] != "persona_generator" or target == step[0]]
    names = [name for name, _needs in order]
    if target not in names:
        return target
    for index in range(1, names.index(target) + 1):
        needs = order[index][1]
        if needs is not None and not state.get(needs):
            return order[index - 1][0]
    return target


def _not_past(target: str, next_step: str) -> str:
    """The step the router sends the message to, never later than the step of work that was about
    to run when the message came: that step still has what came before it to do, an earlier
    request of the user among it. The later step reads the message when the run reaches it."""
    next_step = "interviewer" if next_step == "persona_agent" else next_step
    names = [name for name, _needs in _WORK_ORDER]
    if next_step in names and target in names and names.index(next_step) < names.index(target):
        return next_step
    return target


def _project_overview(state: REState, sink: ArtifactSink) -> str:
    """What the project holds now, one line for each stage of the work, for the router to read."""
    plan = sink.read_artifact(state["project_id"], "elicitation_plan")
    plan_line = "none yet"
    if plan is not None:
        content = cast("dict[str, Any]", plan["content"])
        plan_line = (
            f"written, {len(content.get('topics', []))} topics, "
            f"{len(content.get('stakeholder_types', []))} stakeholder types"
        )
    counts = [
        ("personas", len(state.get("personas", []))),
        ("interviews held", len(state.get("interview_transcripts", []))),
        ("analyzed requirements", len(state.get("analyzed_requirements", []))),
        (
            "open ambiguities and conflicts",
            len(state.get("ambiguities", [])) + len(state.get("conflicts", [])),
        ),
        ("specification requirements", len(state.get("requirement_specification", []))),
        ("backlog items", len(state.get("product_backlog", []))),
    ]
    lines = [f"- interview plan: {plan_line}"]
    lines += [f"- {name}: {count if count else 'none yet'}" for name, count in counts]
    interviewees = live_items(sink, sink.read_artifact(state["project_id"], "persona_catalog"))
    lines += [
        f"- interviewee {item['key']}: {item['content'].get('name', '')}"
        for item in interviewees
        if item["kind"] == "persona"
    ]
    lines.append(f"- the run was last at: {state.get('current_stage') or 'the start'}")
    return "\n".join(lines)


@safe_node
def intent_router_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
    runnable_config = config or {}
    pending = [dict(entry) for entry in _configurable(runnable_config).get("pending_messages", [])]
    # What the user answered when the router asked about a message: the message with the answers,
    # which stands in for the pending ones this once.
    clarified = str(
        state.get("review_briefs", {}).get("ask_message", {}).get("answered_message", "")
    )
    if not pending and not clarified:
        msg = (
            "intent_router reached with no pending message; the executor "
            "must start a run with the message that begins it"
        )
        raise ValueError(msg)
    messages = clarified or "\n".join(
        f"{index}. {entry['content']}" for index, entry in enumerate(pending, start=1)
    )
    spec_record = sink.read_artifact(state["project_id"], "requirement_specification")
    spec_items = live_items(sink, spec_record)
    backlog_record = sink.read_artifact(state["project_id"], "product_backlog")
    backlog_items = live_items(sink, backlog_record)
    typed = state.get("review_briefs", {}).get("ask_message", {}).get("said") if clarified else None
    said = [str(text) for text in typed or [entry["content"] for entry in pending]]
    listed_lines_spec = (
        "\n".join(f"{entry['key']} {entry['content'].get('statement', '')}" for entry in spec_items)
        or "(none yet)"
    )
    listed_lines_backlog = (
        "\n".join(f"{entry['key']} {entry['content'].get('title', '')}" for entry in backlog_items)
        or "(none yet)"
    )

    directive: IntentDirectiveOutput = _invoke(
        "intent_router",
        runnable_config,
        IntentDirectiveOutput,
        {
            "output_language": _language(cfg),
            "messages": messages,
            "history": "\n".join(_configurable(runnable_config).get("message_history", []))
            or "(none)",
            "project": _project_overview(state, sink),
            "specification": listed_lines_spec,
            "backlog": listed_lines_backlog,
        },
    )
    next_step = _configurable(runnable_config).get("next_step")
    target = _not_past(
        _reachable_target(directive.target_node, state), next_step() if next_step else ""
    )
    if target != directive.target_node:
        logger.warning("router target moved back", wanted=directive.target_node, to=target)
    # The planner asks its own questions about the idea: the router asks for the other steps.
    if (
        directive.questions
        and not clarified
        and target != "planner"
        and _pauses_at("ask_message", cfg.review_checkpoints)
    ):
        # The message is too unclear to act on: the checkpoint asks, and the router comes back.
        _tell_user(sink, directive)
        briefs = {
            **state.get("review_briefs", {}),
            "ask_message": {
                "questions": [q.model_dump(mode="json") for q in directive.questions],
                "message": messages,
                "said": said,
            },
        }
        return {
            "review_briefs": briefs,
            "current_stage": "intent_routing",
            "routed_target": "ask_message",
        }
    directive_id = _directive_sink(runnable_config).create_directive(
        _run_id(runnable_config),
        "intent",
        target_node=target,
        iteration=int(state["iteration_count"]),
        instruction=directive.instruction,
        items=[
            {"item_id": str(entry["item_id"]), "role": "about"}
            for entry in [*spec_items, *backlog_items]
            if entry["key"] in set(directive.about)
        ],
        said=said,
        ask=[
            key
            for key in dict.fromkeys(directive.ask_again)
            if target == "interviewer" and key in {str(ref["key"]) for ref in state["personas"]}
        ],
    )
    _tell_user(_sink(runnable_config), directive)
    update: dict[str, Any] = {
        # What was asked about this message is settled: the next message starts clean.
        "review_briefs": {**state.get("review_briefs", {}), "ask_message": {}},
        "current_stage": "intent_routing",
        "routed_target": target,
        "repairing": "",
        "repair_fresh": False,
    }
    # The message that opens a project is the idea itself. Its directive is kept with the run, but
    # it is not an instruction to rework a document: the steps after the plan would read it as one.
    # A message that comes later in that run is a request like any other.
    if not (state.get("first_run", False) and not state.get("routed_target")):
        update["rework_directives"] = [directive_id]
    return update
