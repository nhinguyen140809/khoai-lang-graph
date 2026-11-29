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
import json
import re
import time
from collections.abc import Callable, Collection, Mapping, Sequence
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
    hand,
    ledger,
    orchestrator,
    review,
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
    AnalystOutput,
    BacklogOutput,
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
    ResolutionDraft,
    ValidationIssueDraft,
    ValidatorOutput,
    generator_output_for,
    interviewer_output_for,
)
from khoailanggraph.agents.requirements_engineering.ports import (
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
    """The state update that keeps what a node wrote for the review after it."""
    brief = getattr(output, "review", None)
    if brief is None:
        return {}
    briefs = {**state.get("review_briefs", {}), checkpoint: brief.model_dump(mode="json")}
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
        if spec.get("asks_before") == checkpoint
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
            str(item["key"]): json.dumps([item["content"], item["links"]], sort_keys=True)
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


def _answered(  # noqa: PLR0913, PLR0917 - the store, the run, the answers and what the pass did
    sink: ArtifactSink,
    state: Mapping[str, Any],
    answers: Sequence[Any],
    asked: Sequence[ledger.Request],
    outcome: tuple[set[str], set[str]],
    frame_changed: bool,
) -> dict[str, Any]:
    """The state update of a step that answered requests of the user, empty when none waited."""
    if not asked:
        return {}
    settled = _answer_the_requests(sink, answers, asked, outcome, frame_changed)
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
    latest = list(dict.fromkeys(reversed(lines)))[::-1]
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


def validation_directive(sink: ArtifactSink, state: Mapping[str, Any]) -> str:
    """What the last validation pass found wrong, as the instruction of a rework.

    A rework that follows a failed validation has no human feedback and no directive row behind it.
    Without this the model is asked to write the document again with no word about what failed, and
    writing all of it again is what it then does.
    """
    ref = state.get("validation_report")
    if not ref:
        return ""
    issues = [
        item
        for item in sink.read_items(str(ref["artifact_id"]))
        if str(item["content"].get("status")) == "open"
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


def _a_rework_of_the_validation(state: Mapping[str, Any], issues: Sequence[ItemRecord]) -> bool:
    """Whether this pass of the engineer is the rework that a failed validation sent back: there
    are issues, and the review of the specification that came before them let it go on. A review
    that asked for changes, or a message of the user, is not held to the issues."""
    if not issues:
        return False
    for outcome in reversed(state["checkpoint_outcomes"]):
        if outcome["node"] == "checkpoint_spec":
            return str(outcome["option"]) == "ok" and not outcome.get("feedback")
    return False


def _hold_the_rework(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    draft: Any,
    current: Mapping[str, Any],
    asked: Collection[str] = (),
) -> bool:
    """The rules of the rework that a failed validation sent back; nothing on another pass.
    Whether this pass is one."""
    issues = _issues_of_the_rework(sink, state)
    if not _a_rework_of_the_validation(state, issues):
        return False
    _check_the_answers(sink, draft, issues)
    _hold_to_the_flagged(sink, draft, issues, current, asked)
    return True


def _spec_review(state: REState, draft: Any, rework: bool) -> dict[str, Any]:
    """The review of the specification that the engineer wrote, marked when it is that of a
    rework the validation sent back, which has room for more questions."""
    update = _review_for(state, "checkpoint_spec", draft)
    if rework and update:
        update["review_briefs"]["checkpoint_spec"]["validation_rework"] = True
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


def _must_find(known: Known, value: str) -> ItemRefDict:
    target = known.get(value)
    if target is None:
        msg = f"no known item for the reference {value}"
        raise ValueError(msg)
    return target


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
        sink.add_link(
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


def _evidence_links(
    sink: ArtifactSink,
    source_id: str,
    known: Known,
    evidence: list[Any],
) -> None:
    """One `evidenced_by` link per message, with the words of the message that it quotes."""
    seen: set[str] = set()
    for entry in evidence:
        if entry.message in seen:
            continue
        seen.add(entry.message)
        _link_each(sink, source_id, "evidenced_by", known, [entry.as_link()])


def _supersede_each(
    sink: ArtifactSink,
    current: Known,
    source_id: str,
    supersedes: list[str],
) -> None:
    """Link a new item to what it replaces and mark the old ones superseded.

    A key that is not in the artifact is left alone: it is a requirement that was already replaced
    (and so no longer read) or one the model named from nowhere, and neither is worth failing a run
    that is otherwise writing what it was asked for.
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
        sink.add_link(source_id=source_id, target_id=replaced["item_id"], link_type="supersedes")
        sink.mark_item_superseded(replaced["item_id"])


def _directive_for(
    state: REState,
    config: Mapping[str, Any] | None,
    checkpoint: str,
) -> str:
    """The instruction of a stage that is sent to work again, empty on a first pass, oldest
    first: what every message of the user in this run asked, as the intent router restated it, the
    newest directive when it is a rework, and what the user wrote at the latest review of
    `checkpoint`.

    Every message stays in: a second one that arrives before the first is worked on does not take
    its place, and a later rework does not undo it. Only the latest review is read; an older one
    used to be read in the place of what the user asked after it."""
    said: list[str] = []
    directives = state["rework_directives"]
    for index, directive_id in enumerate(directives):
        directive = _directive_sink(config).read_directive(directive_id)
        if directive is None:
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
        _tell_user(sink, asked)
        if asked.questions:
            return {
                "review_briefs": _plan_brief(state, asked.questions),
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
        title="Elicitation plan",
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
        "directive": _directive_for(state, config, "checkpoint_plan"),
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
    return "checkpoint_plan" in cfg.review_checkpoints and not answered


def _plan_brief(state: REState, questions: Sequence[BaseModel]) -> dict[str, Any]:
    """The review briefs with the questions that the plan checkpoint asks, replacing any left by
    an earlier round."""
    return {
        **state.get("review_briefs", {}),
        "checkpoint_plan": {"questions": [q.model_dump(mode="json") for q in questions]},
    }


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


def _search_for_corpus(
    state: REState,
    config: RunnableConfig | None,
    search: Callable[..., list[dict[str, Any]]],
    plan_json: str,
    target: int,
) -> list[dict[str, Any]]:
    """The pages that the corpus builder finds by searching on its own, for the plan."""
    model = get_chat_model("corpus_builder", config or {}).bind_tools([corpus_search.SearchWeb])
    sink = _sink(config or {})
    return corpus_search.run_search_loop(
        lambda messages: _chat_turn("corpus_builder", config, model, messages),
        search,
        corpus_search.task_messages(str(state["initial_intent"]), plan_json, target),
        on_search=lambda note: sink.add_notes([note]),
    )


# How much of each hit the curation step reads: enough to judge whether stakeholders speak in it.
CURATION_PREVIEW_CHARS = 1200

# The shortest text a document must hold for the miner to find voices in it: a search snippet of a
# page the search could not read is one sentence, and three such were a whole corpus on real runs.
READABLE_DOCUMENT_CHARS = 400


def _readable_first(
    sink: ArtifactSink, found: list[dict[str, Any]], wanted: int
) -> list[dict[str, Any]]:
    """The hits the curation may choose from: those with a text to mine, when there are enough of
    them for the corpus; otherwise every hit, so that a thin search still gives a corpus."""
    readable = [hit for hit in found if len(str(hit.get("text", ""))) >= READABLE_DOCUMENT_CHARS]
    if len(readable) < max(1, wanted) or len(readable) == len(found):
        return found
    _report_dropped(
        sink,
        f"{len(found) - len(readable)} search result(s) held only a snippet (the site did not let "
        "the search read the page) and were left out of the choice of documents.",
        kept=len(readable),
    )
    return readable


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
    plan_record, topics, stakeholder_types = _plan_terms(sink, state)

    search = research_search_of(config or {})
    documents_tool = _configurable(config).get("project_documents")
    uploaded = documents_tool(str(state["project_id"])) if documents_tool is not None else []
    plan_json = (
        json.dumps(plan_record["content"], ensure_ascii=False)
        if plan_record is not None
        else "(no plan; cover the intent's obvious stakeholder types)"
    )
    found = _search_for_corpus(
        state, config, search, plan_json, int(cfg.parameters.target_sources_num)
    )
    if not found:
        # The agent searched for nothing (a model that never calls the tool): fall back to the
        # queries that the plan itself suggests, so that a run still has documents to choose from.
        found = search(research_queries(topics, stakeholder_types, state["initial_intent"]))
    found = _readable_first(sink, found, int(cfg.parameters.target_sources_num) - len(uploaded))
    hits = [*uploaded, *found]
    known_urls = {str(hit.get("url", "")) for hit in hits}
    # The text of each page as the search read it. The curation step reads a preview of every hit,
    # so that eighty pages fit one prompt; the source keeps the whole text, taken from the hit and
    # never from what the model copied, so the miner reads the document and not a retyped piece.
    page_text = {str(hit.get("url", "")): str(hit.get("text", "") or "") for hit in hits}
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
            "plan": plan_json,
            "target_sources_num": str(cfg.parameters.target_sources_num),
            "search_results": hits_lines,
        },
    )
    outside = [source.url for source in draft.sources if source.url not in known_urls]
    if outside:
        # A document that no search returned and no member uploaded is never kept: it is dropped
        # and reported, and the real ones the model chose stay (the fallback below takes over when
        # none is left).
        draft.sources = [source for source in draft.sources if source.url in known_urls]
        _report_dropped(
            sink,
            f"{len(outside)} document(s) that no search returned were left out of the corpus.",
            urls=outside,
        )

    if not draft.sources and hits:
        # The model kept nothing although the search answered (seen on thin
        # results). Keep the top hits instead of failing: they are real search
        # results, and the transcript/corpus still trace to real URLs.
        wanted = max(1, int(cfg.parameters.target_sources_num))
        fallback = []
        for index, hit in enumerate(hits[:wanted], 1):
            text = str(hit.get("text", "") or "")
            fallback.append(
                NewSource(
                    ref=f"SRC-{index:03d}",
                    title=str(hit.get("title", "") or f"Source {index}"),
                    url=str(hit.get("url", "")),
                    publisher=str(hit.get("publisher", "") or "web"),
                    source_type="other",
                    year=str(hit.get("year", "") or ""),
                    excerpt=text[:400],
                    text=text,
                    relevance_reason="Kept automatically: top search result for the plan topics.",
                    origin="web",
                )
            )
        draft.sources = fallback
        logger.warning(
            "corpus builder kept nothing; top search hits kept instead",
            kept=len(fallback),
            hits=len(hits),
        )
    if not draft.sources:
        msg = (
            "research found no source document to mine: the web search returned "
            f"{len(hits)} usable result(s). Upload documents to the project or set "
            "TAVILY_API_KEY, then run again"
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
        sink.add_link(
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
            sink.add_link(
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


def _write_catalog(
    sink: ArtifactSink, project_id: str, catalog_content: dict[str, object], summary: str
) -> ArtifactRef:
    """The persona catalog with the new interviewees: created on a first pass. On a later one the
    new set replaces the old, whose personas are superseded, so their interviews stay readable but
    are not continued."""
    existing = sink.read_artifact(project_id, "persona_catalog")
    if existing is None:
        catalog = sink.create_artifact(
            project_id,
            "persona_catalog",
            title="Persona catalog",
            content=catalog_content,
            summary=summary,
        )
    else:
        catalog = sink.update_artifact_content(str(existing["artifact_id"]), catalog_content)
        sink.set_artifact_summary(str(existing["artifact_id"]), summary)
        for old in live_items(sink, existing):
            # An interviewee the user wrote or edited stays.
            if old["kind"] == "persona" and not old.get("by_user"):
                sink.mark_item_superseded(str(old["item_id"]))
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


def _ask_once_a_round(draft: Any, state: REState, ask_node: str) -> None:
    """The engineer asks once each time it is sent to work, not once in the run.

    A rework after a failed validation or a review can meet a decision that no one has asked yet (a
    limit that no source gave, a source of data that the validator found missing). Taking the
    question away then left the engineer's "asked at the review" in the document with no question
    behind it, and the next validation counted it as an open decision. The step that comes back
    from the `ask` checkpoint asks nothing, so the walk back from it is taken once each time, and
    a question the user has answered is not asked again: its answer is in the directive."""
    review_brief = getattr(draft, "review", None)
    if review_brief is None:
        return
    outcomes = state["checkpoint_outcomes"]
    if outcomes and outcomes[-1]["node"] == ask_node:
        review_brief.questions = []
        return
    answered = "\n".join(
        outcome["feedback"]
        for outcome in outcomes
        if outcome["node"] == ask_node and not outcome.get("automatic")
    )
    review_brief.questions = [
        question
        for question in review_brief.questions
        if f"- {getattr(question, 'prompt', question)} " not in answered
    ]


# The most interviewees one run makes, also when the user asks for more than the run parameters.
MAX_PERSONAS = 10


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
    return _instruction(
        _decided_earlier(state),
        _decisions_of(state, "checkpoint_personas"),
        routed,
        _own_work(sink, record),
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
            "target_personas_num": str(cfg.parameters.target_personas_num),
            "directive": _instruction(directive, ledger.listing(asked_of_the_user)),
        },
    )
    _ask_once(draft, directive)
    if len(draft.personas) > MAX_PERSONAS:
        _report_dropped(
            sink,
            f"{len(draft.personas) - MAX_PERSONAS} interviewee(s) beyond the most a run interviews "
            f"({MAX_PERSONAS}) were left out.",
        )
        draft.personas = draft.personas[:MAX_PERSONAS]

    if plan_record is not None:
        plan_content = cast("dict[str, list[str]]", plan_record["content"])
        allowed = plan_content.get("stakeholder_types", [])
        draft.uncovered_stakeholder_types = _plan_types_only(
            draft.uncovered_stakeholder_types, allowed
        )
    else:
        allowed = []
    _check_groups(draft, known_observations)

    catalog_content: dict[str, object] = {
        "selection_rationale": draft.selection_rationale,
        "stakeholder_groups": [
            group.model_dump(mode="json", exclude={"ref"}) for group in draft.stakeholder_groups
        ],
        "uncovered_stakeholder_types": draft.uncovered_stakeholder_types,
    }
    summary = f"{len(draft.personas)} personas, grounded in {len(observation_records)} observations"
    catalog = _write_catalog(sink, str(state["project_id"]), catalog_content, summary)
    personas = _keep_the_interviewees_of_the_user(sink, str(state["project_id"]), draft)
    written: dict[str, Any] = {}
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
        content = persona_draft.model_dump(mode="json", exclude={"ref"})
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
        for key in persona_draft.grounded_in:
            sink.add_link(
                source_id=item["item_id"],
                target_id=known_observations[key]["item_id"],
                link_type="grounded_in",
            )
    _tell_user(sink, draft)
    if not personas:
        msg = "every persona cited unknown observations; nothing grounded to write"
        raise ValueError(msg)
    now = sink.read_artifact(state["project_id"], "persona_catalog")
    return {
        **_answered(
            sink,
            state,
            draft.requests,
            asked_of_the_user,
            _changes(earlier_items, live_items(sink, now), written),
            earlier_frame != catalog_content,
        ),
        "personas": personas,
        "interview_transcripts": [],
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
    return dict(created), []


def _set_summary(sink: ArtifactSink, artifact_id: str, summary: str | None) -> None:
    """The overview of an artifact that a pass updated, when the agent wrote a new one."""
    if summary:
        sink.set_artifact_summary(artifact_id, summary)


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
            "limit_reached": "yes" if limit_reached else "",
            "directive": _instruction(
                _decisions_of(state, "checkpoint_personas"),
                _decisions_of(state, "checkpoint_analysis"),
                _directive_for(state, config, "checkpoint_analysis"),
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
        for entry in sink.read_items(analysis["artifact_id"])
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

    while True:
        if orchestrator.exceeded_max_turns(
            state, turns_per_persona=cfg.parameters.max_turns
        ) or _interview_budget_spent(state, runnable_config):
            persona = orchestrator.active_persona(state, sink)
            transcript, messages = _transcript_of(state, sink, persona)
            last = _ask_interviewer(state, runnable_config, persona, messages, limit_reached=True)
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
            missing = (
                ""
                if _interview_budget_spent(state, runnable_config)
                else _too_early_to_stop(state, sink, messages, turn, cfg.parameters.max_turns)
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
                stop = bool(turn.stop)
                logger.info(
                    "early interview stop refused",
                    persona=str(persona["key"]),
                    turn=turn_no,
                    stopped_again=stop,
                )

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
            "current_stage": "interviewing",
        }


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
    AR derived_from is normalized SEPARATELY after RAW items are in `known`."""
    for latent in analysis.latent_needs:
        latent.involves = _keep_valid(latent.involves, known, _PERSONA)
    for ar in analysis.analyzed_requirements:
        ar.involves = _keep_valid(ar.involves, known, _PERSONA)
    for assumption in analysis.assumptions:
        assumption.concerns = _keep_valid(assumption.concerns, known, _REQ_LEVEL)
    for ambiguity in analysis.ambiguity_issues:
        ambiguity.concerns = _keep_valid(ambiguity.concerns, known, _REQ_LEVEL)
    for conflict in analysis.conflicts:
        conflict.concerns = _keep_valid(conflict.concerns, known, _REQ_LEVEL)
        conflict.involves = _keep_valid(conflict.involves, known, _PERSONA)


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
    known = _known_of(sink, state)

    personas = [sink.read_item(entry["item_id"]) for entry in state["personas"]]
    transcript_rendered = (
        "\n".join(
            line
            for persona in personas
            for line in transcript_lines(
                persona["key"],
                sink.read_items(_transcript_of(state, sink, persona)[0]["artifact_id"]),
            )
        )
        or "(no interviews yet)"
    )
    plan_record = sink.read_artifact(state["project_id"], "elicitation_plan")
    topics = ""
    plan_topic_values: list[str] = []
    if plan_record is not None:
        plan_topics = cast("dict[str, list[str]]", plan_record["content"])["topics"]
        plan_topic_values = list(plan_topics)
        topics = "\n".join(plan_topics)

    analysis_record = sink.read_artifact(state["project_id"], "requirements_analysis")
    current_items = (
        sink.read_items(analysis_record["artifact_id"]) if analysis_record is not None else []
    )
    current_keys: dict[str, dict[str, Any]] = {
        str(entry["key"]): dict(entry) for entry in current_items
    }
    current_lines = prompt_views(current_items) if current_items else "(empty)"

    asked_of_the_user = _open_requests(state, runnable_config, ledger.ANALYST)
    earlier_record = sink.read_artifact(state["project_id"], "requirements_analysis")
    earlier_frame = None if earlier_record is None else dict(earlier_record["content"])
    earlier_items = live_items(sink, earlier_record)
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
                _decisions_of(state, "checkpoint_analysis"),
                _directive_for(state, runnable_config, "checkpoint_analysis"),
                _own_work(sink, analysis_record),
                ledger.listing(asked_of_the_user),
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

    _respect_the_analysis_of_the_user(
        sink, state, analysis, known, ledger.claimed(analysis.requests, asked_of_the_user)
    )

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

    for assumption in analysis.assumptions:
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
            mode="json", exclude={"ref", "supersedes", "concerns", "resolved_by"}
        )
        item = write("ambiguity_issue", ambiguity, content, "ambiguities")
        _link_each(sink, item["item_id"], "concerns", known, ambiguity.concerns)
        if ambiguity.resolved_by is not None:
            _link_each(sink, item["item_id"], "resolved_by", known, [ambiguity.resolved_by])
        _supersede_each(sink, current_keys, item["item_id"], ambiguity.supersedes)

    for conflict in analysis.conflicts:
        content = conflict.model_dump(
            mode="json", exclude={"ref", "supersedes", "concerns", "involves", "resolved_by"}
        )
        item = write("conflict", conflict, content, "conflicts")
        _link_each(sink, item["item_id"], "concerns", known, conflict.concerns)
        _link_each(sink, item["item_id"], "involves", known, conflict.involves)
        if conflict.resolved_by is not None:
            _link_each(sink, item["item_id"], "resolved_by", known, [conflict.resolved_by])
        _supersede_each(sink, current_keys, item["item_id"], conflict.supersedes)

    idea = str(state.get("initial_intent") or "")
    gaps = _needs_of_the_idea_without_requirement(sink.read_items(artifact_id), idea)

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
    _tell_user(sink, analysis)
    now = sink.read_artifact(state["project_id"], "requirements_analysis")
    return {
        **_answered(
            sink,
            state,
            analysis.requests,
            asked_of_the_user,
            _changes(earlier_items, live_items(sink, now), known),
            now is not None and earlier_frame != now["content"],
        ),
        **interviewees,
        **refs,
        "response_analyst_status": "needs_interviews" if needs_interviews else "ok",
        "current_stage": "analysis",
        **_review_for(state, "checkpoint_analysis", analysis),
    }


# The steps the run keeps for what follows the interviews: the analyst, its questions and review,
# and one round of the specification (see SPEC_ROUND_STEPS).
AFTER_INTERVIEW_STEPS = 10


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
    open_issues: list[dict[str, Any]] = []
    if analysis is not None:
        open_issues = [
            dict(entry)
            for entry in sink.read_items(analysis["artifact_id"])
            if str(entry["content"].get("status")) == "open"
        ]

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
    """
    promoted = _analyzed_requirements_behind(analysis_items)
    for spec_draft in draft.requirements:
        lawful: list[LinkRef] = []
        for ref in spec_draft.derived_from:
            key = _key_of(ref)
            kind = known.get(key, {}).get("kind")
            if kind == "analyzed_requirement":
                carried: list[LinkRef] = [ref]
            elif kind in {"latent_need", "assumption"} and promoted.get(key):
                carried = list(promoted[key])
            else:
                _report_dropped(
                    sink,
                    f"The requirement {spec_draft.ref} cites {key} as its source, which is not an "
                    "analyzed requirement and was not made into one, so the link was left out.",
                    requirement=str(spec_draft.ref),
                    key=key,
                )
                continue
            for source in carried:
                if all(_key_of(source) != _key_of(seen) for seen in lawful):
                    lawful.append(source)
        spec_draft.derived_from = lawful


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
                sink.add_link(
                    source_id=str(story["item_id"]), target_id=successor, link_type="derived_from"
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
) -> dict[str, Any]:
    """The item a draft stands for: the one it names in the artifact, or a new one.

    A ref that is the key of an item already there is a change to that item, and so is a draft
    that carries the title of one, unless it says it replaces that item: writing either as a new
    row is how one requirement ends up in the document twice, saying two things.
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
            ),
            None,
        )
    if not isinstance(entry, Mapping):
        return dict(sink.add_item(artifact_id, kind, content, ref=ref))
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


@safe_node
def requirement_engineer_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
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
    deleted = _deleted_by_user(sink, spec_record)
    current_lines = prompt_views(current_items) if current_items else "(empty)"

    # Only verified analysis flows back into the law the way analyst.v1 demands.
    verified_lines = prompt_views(analysis_items) if analysis_items else "(none)"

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
                    for entry in analysis_items
                    if entry["kind"] == "latent_need"
                    and entry["content"].get("disposition") == "open"
                ]
            )
            or "(none)",
            "assumptions": prompt_views(
                [entry for entry in analysis_items if entry["kind"] == "assumption"]
            )
            or "(none)",
            "conflicts": prompt_views(
                [
                    entry
                    for entry in analysis_items
                    if entry["kind"] == "conflict" and entry["content"].get("status") == "open"
                ]
            )
            or "(none)",
            "open_questions": prompt_views(
                [
                    entry
                    for entry in analysis_items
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
                _directive_for(state, runnable_config, "checkpoint_spec"),
                validation_directive(sink, state),
                _withdrawn_so_far(spec_record, spec_items),
                hand.listing(current_items, deleted),
                _their_words(state, runnable_config),
                ledger.listing(asked_of_the_user),
            ),
        },
    )

    _normalize_engineer_quality(draft)
    withdrawals = _judge_withdrawals(sink, state, runnable_config, draft, spec_items)
    draft.requirements = _respect_the_user(
        sink,
        draft.requirements,
        (current_items, deleted),
        asked=ledger.claimed(draft.requests, asked_of_the_user),
    )
    rework = _hold_the_rework(
        sink, state, draft, current_keys, ledger.claimed(draft.requests, asked_of_the_user)
    )
    _ask_once_a_round(draft, state, "ask_spec")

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
    for spec_draft, item in zip(draft.requirements, written, strict=True):
        _link_each(sink, str(item["item_id"]), "depends_on", depends_known, spec_draft.depends_on)
    _follow_replacements(sink, state, current_keys, draft.requirements, placeholder)
    _take_out(sink, state, withdrawals, current_keys, placeholder)

    _close_resolved(sink, analysis_items, draft.resolutions)
    _tell_user(sink, draft)
    settled = _answer_the_requests(
        sink,
        draft.requests,
        asked_of_the_user,
        _what_changed(draft.requirements, placeholder, current_keys, withdrawals),
        frame_changed,
    )
    return {
        "handled_requests": {**(state.get("handled_requests") or {}), **settled},
        "requirement_specification": written,
        "current_stage": "specification",
        "earlier_wording": _earlier_wording(sink, state, rework, current_items, said_before),
        **_spec_review(state, draft, rework),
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
    issues = _issues_of_the_rework(sink, state)
    flagged: set[str] = set()
    if _a_rework_of_the_validation(state, issues):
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
        sink.add_link(
            source_id=str(successor["item_id"]), target_id=entry.item_id, link_type="supersedes"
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


def _answer_the_requests(
    sink: ArtifactSink,
    answers: Sequence[Any],
    asked: Sequence[ledger.Request],
    outcome: tuple[set[str], set[str]],
    frame_changed: bool,
) -> dict[str, dict[str, str]]:
    """The requests of the user that this pass settled, told to the user one line each, with the
    ones it left open. `outcome` is what the pass changed and what stands after it."""
    changed, standing = outcome
    settled, said = ledger.judge(
        answers, asked, changed=changed, standing=standing, frame_changed=frame_changed
    )
    if said:
        sink.add_report(
            "\n".join(
                ["What you asked or decided, and what this pass did:"]
                + [f"- {line}" for line in said]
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


def _respect_the_analysis_of_the_user(
    sink: ArtifactSink,
    state: Mapping[str, Any],
    analysis: Any,
    known: Known,
    asked: Collection[str],
) -> None:
    """Hold every list of the analysis to what the user wrote, edited and deleted in it."""
    record = sink.read_artifact(state["project_id"], "requirements_analysis")
    work = (live_items(sink, record), _deleted_by_user(sink, record))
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


def _own_work(sink: ArtifactSink, record: ArtifactRecord | None) -> str:
    """What the user wrote, edited and deleted in a document, as the agent that writes it reads
    it."""
    return hand.listing(live_items(sink, record), _deleted_by_user(sink, record))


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


def _backlog_follow_up_directive(
    gaps: Sequence[ItemRecord], left: Mapping[str, Sequence[ItemRecord]]
) -> str:
    parts: list[str] = []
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
    issues = _issues_of_the_rework(sink, state)
    flagged: set[str] = set()
    if _a_rework_of_the_validation(state, issues):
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
            sink.add_link(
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
) -> list[dict[str, Any]]:
    """Write the items of one answer of the backlog manager, with their links, leaving what the
    user wrote, edited and deleted as it is."""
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
    for draft_item in drafts:
        content = draft_item.model_dump(
            mode="json",
            exclude={"ref", "supersedes", "derived_from", "depends_on"},
        )
        existing = current_keys.get(str(draft_item.ref))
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
        )
        known[str(draft_item.ref)] = item
        known[str(item["key"])] = item
        placeholder[draft_item.ref] = item
        written.append(item)
        _link_each(sink, str(item["item_id"]), "derived_from", known, draft_item.derived_from)
        _supersede_each(sink, current_keys, str(item["item_id"]), draft_item.supersedes)
    depends_known: Known = {**_refs_of(current_items), **placeholder}
    for draft_item, item in zip(drafts, written, strict=True):
        _link_each(sink, str(item["item_id"]), "depends_on", depends_known, draft_item.depends_on)
    return written


@safe_node
def backlog_manager_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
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
                _directive_for(state, runnable_config, "checkpoint_spec"),
                validation_directive(sink, state),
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
            title="Product backlog",
            content={
                "product_goal": draft.product_goal,
                "prioritization_notes": draft.prioritization_notes,
                "definition_of_done": list(draft.definition_of_done),
            },
            summary=draft.summary,
        )
        artifact_id = str(created["artifact_id"])

    claimed = ledger.claimed(draft.requests, asked_of_the_user)
    written = _write_backlog_items(sink, artifact_id, draft.items, current_items, known, claimed)
    _take_out_of_the_backlog(sink, state, runnable_config, draft, (current_items, standing_spec))

    def follow_up() -> None:
        """One more call, named by key, for what the first answer left undone: a requirement with
        no story, and in the rework of a failed validation an item an issue flags that is still
        as the validator read it. Either one fails the next validation."""
        backlog = live_items(sink, sink.read_artifact(state["project_id"], "product_backlog"))
        # A requirement that another replaced needs no story: the validator does not ask for
        # one either.
        standing = live_items(sink, spec_record)
        gaps = _requirements_without_story(standing, backlog)
        issues = _issues_of_the_rework(sink, state)
        if not _a_rework_of_the_validation(state, issues):
            issues = []
        # What the user wrote is not written again: the validation report says what it found.
        own = hand.own_items(backlog)
        left = {
            key: found
            for key, found in _left_as_found(issues, current_items, backlog).items()
            if key not in own
        }
        if not gaps and not left:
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
                    _backlog_follow_up_directive(gaps, left),
                    own_work,
                ),
            },
        )
        wanted = {str(entry["key"]) for entry in gaps}
        taken = {str(entry["key"]) for entry in backlog}
        # Only what was asked: the items to write again, and new stories for the gaps. What else
        # the first answer wrote stays as it is.
        added = [
            item
            for item in again.items
            if str(item.ref) in left
            or set(item.supersedes) & set(left)
            or (str(item.ref) not in taken and wanted & {_key_of(ref) for ref in item.derived_from})
        ]
        for item in added:
            item.supersedes = [key for key in item.supersedes if key in left]
        written.extend(_write_backlog_items(sink, artifact_id, added, backlog, known, claimed))
        now = live_items(sink, sink.read_artifact(state["project_id"], "product_backlog"))
        for entry in _requirements_without_story(standing, now):
            _report_dropped(
                sink,
                f"No story implements the requirement '{entry['content'].get('title')}', also "
                "after asking for it again.",
                ref=str(entry["key"]),
            )
        for key in _left_as_found(issues, current_items, now).keys() - own.keys():
            _report_dropped(
                sink,
                f"The backlog item {key} is still as the validation found it, also after asking "
                "for it again.",
                ref=key,
            )

    follow_up()

    _tell_user(sink, draft)
    now = sink.read_artifact(state["project_id"], "product_backlog")
    standing_now = live_items(sink, now)
    return {
        **_answered(
            sink,
            state,
            draft.requests,
            asked_of_the_user,
            _changes(current_items, standing_now, known),
            now is not None and earlier_frame != now["content"],
        ),
        "product_backlog": [
            entry for entry in written if entry["key"] in {item["key"] for item in standing_now}
        ],
        "current_stage": "backlog",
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


# The steps of one more round after a failed validation: the requirement engineer, its questions,
# the review of the specification, the backlog manager and the validator; the review of the
# specification may send the engineer back once more.
SPEC_ROUND_STEPS = 7


def _room_for_a_round(config: Mapping[str, Any]) -> bool:
    """Whether the run can still take a whole round of rework within its step limit."""
    steps_left = _configurable(config).get("steps_left")
    return steps_left is None or int(steps_left()) >= SPEC_ROUND_STEPS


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


def _final_status(
    draft: ValidatorOutput, issues: Sequence[ValidationIssueDraft], checks: list[dict[str, str]]
) -> str:
    """The verdict the report holds, from what was found rather than from the model's word alone.

    A pass needs no issue of high or medium severity and no check that failed; a remark of low
    severity does not block a pass unless the model judged the document failing over it."""
    blocking = any(issue.severity in {"high", "medium"} for issue in issues)
    failed_check = any(row["result"] == "failed" for row in checks)
    if blocking or failed_check or (draft.status == "fail" and issues):
        return "fail"
    return "pass"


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
        if validation_checks.is_code_title(title):
            if title in code_refs:
                carried_by[key] = code_refs[title]
            else:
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


@safe_node
def validator_node(
    state: REState,
    config: RunnableConfig | None = None,
) -> dict[str, Any]:
    cfg = _run_config(state)
    sink = _sink(config or {})
    runnable_config = config or {}

    spec_record = sink.read_artifact(state["project_id"], "requirement_specification")
    spec_items = live_items(sink, spec_record)
    backlog_items = live_items(sink, sink.read_artifact(state["project_id"], "product_backlog"))
    analysis_items: list[ItemRecord] = []
    analysis_record = sink.read_artifact(state["project_id"], "requirements_analysis")
    if analysis_record is not None:
        analysis_items = sink.read_items(analysis_record["artifact_id"])
    open_issues = [
        entry
        for entry in analysis_items
        if entry["kind"] in {"ambiguity_issue", "conflict"}
        and str(entry["content"].get("status")) == "open"
    ]
    previous = _previous_issues(sink, state)

    # The checks the code makes: the links of the trace, and the shapes that always fail a test.
    findings = validation_checks.trace_findings(
        spec_items,
        backlog_items,
        {str(entry["key"]) for entry in analysis_items if entry["kind"] == "analyzed_requirement"},
    )
    code_issues = [*_code_issue_drafts(findings), *untestable_issues(spec_items)]
    code_refs = {str(issue.title): str(issue.ref) for issue in code_issues}

    iteration = int(state["iteration_count"]) + 1
    draft: ValidatorOutput = _invoke(
        "validator",
        runnable_config,
        ValidatorOutput,
        {
            "output_language": _language(cfg),
            "idea": str(state.get("initial_intent") or ""),
            "decisions": _instruction(
                _user_decisions(state, runnable_config), _own_work_for_validation(sink, spec_record)
            )
            or "(none: the user answered no question and asked for nothing)",
            "checklist": validation_checks.checklist_lines(),
            "specification": _specification_for_validation(spec_record, spec_items),
            "replaced": _replaced_for_validation(
                sink, spec_record, state.get("earlier_wording") or {}
            ),
            "backlog": prompt_views(backlog_items) if backlog_items else "(none)",
            "open_issues": prompt_views(open_issues) if open_issues else "(empty)",
            "previous_issues": prompt_views(
                [
                    item
                    for item in previous
                    if not validation_checks.is_code_title(str(item["content"].get("title")))
                ]
            )
            or "(none: this is the first pass)",
            "iteration": str(iteration),
        },
    )

    model_results = {
        str(check.check).strip().upper(): (
            _normalized_check(check)["result"],
            str(check.note),
        )
        for check in draft.checks
    }
    checks = validation_checks.check_results(
        model_results, findings, len(untestable_issues(spec_items))
    )
    carried_issues, carried_by = _carry_previous(sink, previous, draft, code_refs)
    issues: list[ValidationIssueDraft] = [*draft.issues, *code_issues, *carried_issues]
    llm_status = _final_status(draft, issues, checks)

    final_status = _reviewed_status(
        llm_status, issues, code_issues, (len(spec_items), len(backlog_items), iteration)
    )

    known: Known = {
        entry["key"]: {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }
        for entry in spec_items + backlog_items
    }
    _normalize_categories(issues)
    report = sink.create_artifact(
        state["project_id"],
        "validation_report",
        title=f"Validation report, iteration {iteration}",
        content={"iteration": iteration, "status": final_status, "checks": checks},
        summary=f"{len(issues)} issue(s)",
    )
    written: dict[str, str] = {}
    for issue in issues:
        content = issue.model_dump(mode="json", exclude={"ref", "flags", "carries"})
        content["status"] = "open"  # the schema's readOnly lifecycle field (§2.3)
        item = dict(
            sink.add_item(report["artifact_id"], "validation_issue", content, ref=issue.ref)
        )
        written[str(issue.ref)] = str(item["item_id"])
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
    for old_key, new_ref in carried_by.items():
        if old_key in previous_ids and new_ref in written:
            sink.add_link(
                source_id=written[new_ref], target_id=previous_ids[old_key], link_type="supersedes"
            )

    updates: dict[str, Any] = {
        "validation_report": dict(report),
        "iteration_count": iteration,
    }
    if final_status == "pass":
        updates["status"] = "succeeded"
        updates["current_stage"] = "done"
    elif iteration >= cfg.parameters.max_iterations or not _room_for_a_round(runnable_config):
        # §2.1: the guard ends a still-failing run without failing it, and says so: the documents
        # are delivered with the issues of this report still open, which the reader must know. It
        # also ends it when the steps left cannot hold one more round, so that a long run ends
        # with this verdict instead of failing at its step limit on the way to the next one.
        updates["status"] = "succeeded"
        updates["current_stage"] = "done"
        sink.add_notes(
            [
                {
                    "kind": "finding",
                    "text": (
                        f"Delivered with open issues: the validation did not pass after "
                        f"{iteration} round(s), and {len(issues)} issue(s) of the last "
                        "report are still open."
                    ),
                }
            ]
        )
    else:
        updates["current_stage"] = "validation"
    _tell_user(sink, draft)
    goes_back = final_status == "fail" and updates.get("status") != "succeeded"
    unanswered = [] if goes_back else _open_requests(state, runnable_config)
    if unanswered:
        sink.add_report(
            "\n".join(["Not confirmed as done:"] + [f"- {entry.text}" for entry in unanswered])
        )
    return {
        **updates,
        "response_validator_status": final_status,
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
            elif not records:
                # A review of a document that does not exist has nothing to show: the run goes on
                # with the default, recorded as silent, instead of a pause on nothing.
                return _take_default(node_id, stage, options)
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
        and "ask_message" in cfg.review_checkpoints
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
    )
    _tell_user(_sink(runnable_config), directive)
    update: dict[str, Any] = {
        # What was asked about this message is settled: the next message starts clean.
        "review_briefs": {**state.get("review_briefs", {}), "ask_message": {}},
        "current_stage": "intent_routing",
        "routed_target": target,
    }
    # The message that opens a project is the idea itself. Its directive is kept with the run, but
    # it is not an instruction to rework a document: the steps after the plan would read it as one.
    # A message that comes later in that run is a request like any other.
    if not (state.get("first_run", False) and not state.get("routed_target")):
        update["rework_directives"] = [directive_id]
    return update
