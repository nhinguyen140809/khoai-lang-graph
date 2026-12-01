"""The workflow state of the requirements engineering graph (the state_schema of version 2).

The state keeps *references*, not copies: every artifact and item appears at
the version the step used, as an ArtifactRef or ItemRef; the content lives in
the artifact store, and a version is never rewritten, so any saved checkpoint
stays readable. Pending messages are NOT part of the state (runtime.md: the
executor hands them to the intent router through the config). The runtime
channels the executor and the conditional edges share beyond the 26 schema
fields: `first_run` (the entry routing §2.1), the analyst's and the
validator's verdicts of the latest pass, the resolved checkpoint outcomes and
the run's routed target, so the edges stay pure functions of the state.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, NotRequired, TypedDict


class ItemRef(TypedDict):
    item_id: str
    kind: str
    key: str
    version: int


class ArtifactRef(TypedDict):
    artifact_id: str
    kind: str
    title: str
    version: int


class RunError(TypedDict):
    code: str
    message: str
    stage: str


class CheckpointOutcome(TypedDict):
    """Which option (and feedback) a checkpoint resolved with, in this run."""

    node: str
    option: str
    feedback: str
    # True when the checkpoint was not in `review_checkpoints` and took its default option.
    automatic: bool
    # True when the user gave an answer the step that asked has to act on.
    changed: NotRequired[bool]
    # The issues of the analysis whose questions the user left to the interviewees.
    to_interviews: NotRequired[list[str]]
    # The open points that the user said something about.
    points: NotRequired[list[str]]
    # After the last check: the step that fixes what the user answered, empty when nothing.
    revise: NotRequired[str]
    # The lines of the answers that keep something as it is, so that no step has to act on them.
    no_change: NotRequired[list[str]]
    # The lines of the answers that ask a change no open point is about, in the user's own words.
    own: NotRequired[list[str]]
    # Each thing the user typed at this checkpoint, whole: the feedback and the written answers.
    typed: NotRequired[list[str]]


class REState(TypedDict):
    """The 26 schema fields of `state_schema`, plus the runtime channels."""

    # — run inputs, set before the graph runs and never rewritten —
    project_id: str
    initial_intent: str
    run_config: dict[str, object]
    first_run: bool

    # — artifact references, at the version the run produced them —
    elicitation_plan: ArtifactRef | None
    research_corpus: ArtifactRef | None
    observations: list[ItemRef]
    personas: list[ItemRef]
    interview_transcripts: list[ArtifactRef]
    raw_requirements: list[ItemRef]
    analyzed_requirements: list[ItemRef]
    latent_needs: list[ItemRef]
    assumptions: list[ItemRef]
    ambiguities: list[ItemRef]
    conflicts: list[ItemRef]
    requirement_specification: list[ItemRef]
    product_backlog: list[ItemRef]
    validation_report: ArtifactRef | None

    # — human review and rework, as ids the features layer records —
    human_feedback: Annotated[list[str], operator.add]
    rework_directives: Annotated[list[str], operator.add]
    checkpoint_outcomes: Annotated[list[CheckpointOutcome], operator.add]

    # — routing channels the conditional edges read (single-run scope) —
    # The verdict of the latest analyst pass; a still-failed rework needs more
    # interviews ("needs_interviews") and reworks them through the control node.
    response_analyst_status: str
    # The verdict of the latest validator pass: pass | fail.
    response_validator_status: str
    # The document a check sent back to be repaired, "specification" or "backlog", empty
    # otherwise; and whether the pass that repairs it has not run yet.
    repairing: str
    repair_fresh: bool
    # Where the intent router routed this round (§2.1's five targets).
    routed_target: str

    # — runtime channels of the executor, not part of the workflow state it shows —
    # The node that a walk begins at (a resume or a retry) instead of the entry rule.
    start_at: str
    # The review a checkpoint hands to the executor when it pauses the run.
    interrupt_payload: dict[str, object] | None
    # What the node before each checkpoint wrote for its review, by the id of the checkpoint.
    review_briefs: dict[str, dict[str, Any]]
    # What each requirement said before a rework of a failed validation wrote it again, by key,
    # until the next validation pass has compared the two.
    earlier_wording: dict[str, dict[str, Any]]
    # What was done about each request of the user that a pass of the engineer answered, by its id.
    handled_requests: dict[str, dict[str, str]]
    # What the user decided in the earlier runs of the project, one line each, oldest first.
    earlier_decisions: list[str]
    # How many interviewees and documents the user confirmed for the project, empty until asked.
    # The keys of the interviewees asked a question since the last analysis, so that a request
    # to interview someone again is held to the questions that were asked.
    asked_again: list[str]
    # The keys of the interview messages the latest analysis read, so that the next one is told
    # which are new.
    read_messages: list[str]
    # For each issue of the analysis that an answer of the user settles, by key: the question
    # with the answer.
    settled_issues: dict[str, str]
    # For each issue of the analysis the user answered in their own words, by key: the line of
    # that answer. It is not asked again, and it closes once a step carried the answer out.
    typed_points: dict[str, str]
    # The items of the analysis that the user had taken out, by key, each with its title.
    taken_out: dict[str, str]
    # The issues of the check that the user left as they are, by key, each with its title and the
    # items it is about: no repair that runs by itself takes them.
    left_points: dict[str, dict[str, Any]]
    # The issues of the check that the user said are none, kept the same way.
    dismissed_points: dict[str, dict[str, Any]]
    # For an open issue of the check, by key: the answers the user can pick from, when it waits
    # for a decision of theirs, each with its words (`text`), whether picking it changes the
    # documents or accepts them (`effect`), and what the user has to type (`needs`).
    point_choices: dict[str, list[Any]]
    # For an open issue of the check, by key: what has to be true for it to be closed, as the
    # check that found it said, held to by the later ones.
    pass_conditions: dict[str, str]
    # For an open issue of the check, by key: how many times the user asked for it to be changed.
    answered_points: dict[str, int]
    # For an issue the user answered with a value they typed, by key: the numbers of the value
    # and those each flagged item held then, so that the code knows when it is written.
    awaited_values: dict[str, dict[str, Any]]
    # For an open issue of the check, by key: what each item it flags said when it was last
    # described, as a fingerprint of its words.
    described_as: dict[str, dict[str, str]]
    # The open issues whose items changed since and that the last pass did not describe again,
    # by key, with those items.
    stale_points: dict[str, list[str]]
    # The items of the specification, its frame included, and of the backlog as the last check
    # read them, each as a fingerprint: empty before the first check. What differs from it is what
    # the next check verifies.
    checked_spec: dict[str, str]
    checked_backlog: dict[str, str]
    # The user asked for the whole specification to be checked again, and whether they were
    # offered that since the last check.
    full_recheck: bool
    recheck_offered: bool
    # The open issues of the last report that block nothing, by key.
    remarks: list[str]
    # The remarks among them that no repair takes by itself: found after the full review, or
    # accepted by the user.
    quiet_points: list[str]
    # For an open issue of the check, by key: how many repairs aimed at it have left it open.
    fix_rounds: dict[str, int]
    # The open issues that the repair now under way is aimed at.
    targeted_points: list[str]
    # The issues the user approved the specification with, kept as the left ones are.
    accepted_points: dict[str, dict[str, Any]]
    # For an open issue that stands for requests of the user, by key: the ids of those requests.
    request_points: dict[str, list[str]]
    # The ids of the requests of the user that a check has verified.
    checked_requests: list[str]
    # After the interviewees changed and interviews had been held: the keys of the ones the next
    # round asks, so that those who stay are not asked the same again. A key of no one ("-") when
    # the round has nobody new to ask. Empty on any other round.
    interview_only: list[str]
    research_scale: dict[str, int]
    # Whether the user set those numbers in the run settings, which then stand unasked.
    scale_in_settings: bool

    # — run bookkeeping —
    active_persona_index: int
    interview_turn: int
    interviewer_stop: bool
    iteration_count: int
    current_stage: str
    status: str
    error: RunError | None


def make_initial_state(
    project_id: str,
    initial_intent: str,
    run_config: dict[str, object],
    *,
    first_run: bool,
) -> REState:
    """The state a first graph invocation receives; every key is present."""
    return REState(
        project_id=project_id,
        initial_intent=initial_intent,
        run_config=run_config,
        first_run=first_run,
        elicitation_plan=None,
        research_corpus=None,
        observations=[],
        personas=[],
        interview_transcripts=[],
        raw_requirements=[],
        analyzed_requirements=[],
        latent_needs=[],
        assumptions=[],
        ambiguities=[],
        conflicts=[],
        requirement_specification=[],
        product_backlog=[],
        validation_report=None,
        human_feedback=[],
        rework_directives=[],
        checkpoint_outcomes=[],
        response_analyst_status="",
        response_validator_status="",
        repairing="",
        repair_fresh=False,
        routed_target="",
        start_at="",
        interrupt_payload=None,
        review_briefs={},
        earlier_wording={},
        handled_requests={},
        earlier_decisions=[],
        asked_again=[],
        read_messages=[],
        settled_issues={},
        typed_points={},
        taken_out={},
        left_points={},
        dismissed_points={},
        point_choices={},
        pass_conditions={},
        answered_points={},
        awaited_values={},
        described_as={},
        stale_points={},
        checked_spec={},
        checked_backlog={},
        full_recheck=False,
        recheck_offered=False,
        remarks=[],
        quiet_points=[],
        fix_rounds={},
        targeted_points=[],
        accepted_points={},
        request_points={},
        checked_requests=[],
        interview_only=[],
        research_scale={},
        scale_in_settings=False,
        active_persona_index=0,
        interview_turn=0,
        interviewer_stop=False,
        iteration_count=0,
        current_stage="intent_routing",
        status="running",
        error=None,
    )
