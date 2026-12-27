"""Phase C gate: the full workflow runs on the fake model.

With `review_checkpoints = []` the gateway checkpoints auto-take their
default options (§2.4), so the run must walk every stage end-to-end and close
itself: elicitation plan → research corpus → mined observations → grounded
personas → interviews → analysis → specification → backlog → validation, the
validator failing once on a backlog-category issue and passing after the
engineer and backlog reworks (the demo dataset). Every artifact, item and
link the run wrote must hold against the domain rules with the version-2
definition.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any, ClassVar, cast
from unittest.mock import patch

import pytest

import khoailanggraph.modules.model_access.infrastructure.factory as llm_factory
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.elicitation import (
    interview_coverage,
    rework_elicitation,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls import links
from khoailanggraph.modules.workflow.requirements_graph.nodes import (
    analyst,
    intent_router,
    interviewer,
    planner,
    specification_frame,
    validator,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    EvidencedBy,
    MessageLink,
    NewSource,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow import (
        EntryReader,
        ItemRecord,
        REState,
        REStateUpdate,
        RunContext,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_changes import (
        StepChanges,
    )
    from khoailanggraph.shared.search.contract import SearchHit

from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
from khoailanggraph.modules.artifacts.domain.errors import IntegrityError, StaleItemError
from khoailanggraph.modules.artifacts.domain.rules import content_rules
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.workflow import (
    DirectiveSource,
    ItemRef,
    ResearchSources,
    RunConfig,
    RunLimitError,
    ThreadMessages,
    latest_definition,
    upload_hit,
)
from khoailanggraph.modules.workflow import node_ids as graph_node_ids
from khoailanggraph.modules.workflow.prompts import prompt_registry as prompt_loader
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    transcript_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.kinds import (
    ANALYZED_REQUIREMENT,
    ELICITATION_PLAN,
    EVIDENCED_BY,
    PERSONA_CATALOG,
    PRODUCT_BACKLOG,
    REQUIREMENT_SPECIFICATION,
    REQUIREMENTS_ANALYSIS,
    RESEARCH_CORPUS,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.analyst_loop import analysis_drafts
from khoailanggraph.modules.workflow.requirements_graph.nodes.backlog_manager_loop import (
    backlog_drafts,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.requirement_engineer_loop import (
    specification_drafts,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.interview_outputs import (
    InterviewerTurnOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    ResolutionDraft,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_sources import (
    origin_of,
    with_every_upload,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
from khoailanggraph.modules.workflow.requirements_graph.tools.tool_registry import BUILDERS
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import drafts_by_tool
from khoailanggraph.shared.files.prompt_files import load_tool_description
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType
from khoailanggraph.shared.types.model_id import ModelId
from support.change_sets import (
    ambiguity_content,
    message_content,
    spec_requirement_content,
)
from support.compiled_graphs import compiled_requirements_graph
from support.fake_data import (
    DEMO_INTENT,
    DemoData,
    corpus_answer,
    interviewer_turn_answer,
    personas_answer,
    plan_answer,
)
from support.fake_llm import FakeChatModel
from support.in_memory_sinks import InMemoryDirectiveSink, InMemoryStepResults
from support.named_ids import RUN_PROJECT_ID, project_id_of
from support.run_context import SCRIPTED_MODELS, fake_run_context
from support.scripted_run import finished_run, run_state

LATEST_VERSION = latest_definition().version


def test_full_workflow_succeeds_and_passes_domain_rules() -> None:  # noqa: PLR0915, PLR0914 - older than the rule
    sink = InMemoryStepResults()
    directives = InMemoryDirectiveSink()
    graph = compiled_requirements_graph()

    final = graph.invoke(run_state(), context=fake_run_context(sink, directives))

    # The run closed itself cleanly after two validation passes.
    assert final["status"] == "succeeded", final.get("error")
    assert final["error"] is None
    assert final["iteration_count"] == 2

    # Every stage wrote its artifact exactly as v1 defines the kinds.
    plan = sink.entries.read_artifact(RUN_PROJECT_ID, ELICITATION_PLAN)
    catalog = sink.entries.read_artifact(RUN_PROJECT_ID, PERSONA_CATALOG)
    analysis = sink.entries.read_artifact(RUN_PROJECT_ID, REQUIREMENTS_ANALYSIS)
    spec = sink.entries.read_artifact(RUN_PROJECT_ID, REQUIREMENT_SPECIFICATION)
    backlog = sink.entries.read_artifact(RUN_PROJECT_ID, PRODUCT_BACKLOG)
    assert plan
    assert catalog
    assert analysis
    assert spec
    assert backlog

    # — the research stage: corpus, observations, evidence chains —
    corpus = sink.entries.read_artifact(RUN_PROJECT_ID, RESEARCH_CORPUS)
    assert corpus
    sources = [entry for entry in sink.items if entry["kind"] == "source_document"]
    assert len(sources) == 3
    assert {entry["key"] for entry in sources} == {"SRC-001", "SRC-002", "SRC-003"}
    observations = [entry for entry in sink.items if entry["kind"] == "stakeholder_observation"]
    assert len(observations) == 6
    assert {entry["key"] for entry in observations} == {f"OBS-00{i}" for i in range(1, 7)}
    # Every observation quotes its source text word for word, and links to it.
    source_by_key = {entry["key"]: entry for entry in sources}
    for entry in observations:
        source = source_by_key[entry["content"]["source"]]
        assert entry["content"]["evidence"] in str(source["content"]["text"])
    obs_evidence_sources = {
        link["source_key"]
        for link in sink.links
        if link["link_type"] == "evidenced_by" and link["source_key"].startswith("OBS")
    }
    assert obs_evidence_sources == {f"OBS-00{i}" for i in range(1, 7)}

    # Three personas grounded in the observations, each with exact evidence.
    personas = [entry for entry in sink.items if entry["kind"] == "persona"]
    assert len(personas) == 3
    obs_by_key = {entry["key"]: entry for entry in observations}
    grounded_rows = [row for row in sink.links if row["link_type"] == "grounded_in"]
    assert {row["source_key"] for row in grounded_rows} == {"PER-001", "PER-002", "PER-003"}
    assert len(grounded_rows) == 6, "two grounded_in links per persona"
    for persona in personas:
        content = persona["content"]
        assert content["evaluative_dimension"]
        assert content["grounded_in"], "every persona is grounded in observations"
        assert content["scores"], "every persona is scored"
        assert all(score["group"] for score in content["scores"]), "each trait has a group"
        assert all(key in obs_by_key for key in content["grounded_in"])
        for entry in content["evidence"]:
            assert entry["quote"] == str(obs_by_key[entry["observation"]]["content"]["evidence"])
            assert entry["source"] == str(obs_by_key[entry["observation"]]["content"]["source"])
    catalog_groups = list(cast("list[dict[str, Any]]", catalog["content"]["stakeholder_groups"]))
    assert len(catalog_groups) == 3
    assert all(group["observations"] for group in catalog_groups), (
        "every consolidated group cites its observations"
    )

    transcripts = [
        artifact for artifact in sink.artifacts if artifact["kind"] == "interview_transcript"
    ]
    assert len(transcripts) == 3
    messages = [entry for entry in sink.items if entry["kind"] == "interview_message"]
    assert len(messages) == 18  # 3 questions asked per persona (demo stops at 3)
    assert all(entry["key"].startswith("PER-00") for entry in messages)

    # The analysis items and their links resolve.
    analyzed = [entry for entry in sink.items if entry["kind"] == "analyzed_requirement"]
    assert len(analyzed) == 6
    raw = [entry for entry in sink.items if entry["kind"] == "raw_requirement"]
    assert len(raw) == 9
    assert all(
        link["link_type"] == "stated_by" for link in sink.links if link["link_type"] == "stated_by"
    )
    derived_rows = [row for row in sink.links if row["link_type"] == "derived_from"]
    assert derived_rows, "the analysis must trace analyzed → raw"

    # Spec + backlog: rework superseded the old non-functional requirement and
    # the backlog grew a story that inherits the measurable criteria (§2.3).
    specs = [
        entry
        for entry in sink.items
        if entry["kind"] == "spec_requirement" and entry["review_status"] != "superseded"
    ]
    superseded_specs = [
        entry
        for entry in sink.items
        if entry["kind"] == "spec_requirement" and entry["review_status"] == "superseded"
    ]
    assert len(specs) == 5
    assert len(superseded_specs) == 1
    stories = [entry for entry in sink.items if entry["kind"] == "backlog_item"]
    assert len(stories) == 5
    assert any(row["link_type"] == "supersedes" for row in sink.links), (
        "the rework must supersede the old requirement"
    )

    # Two validation reports: per validator execution (per_project: many).
    reports = [artifact for artifact in sink.artifacts if artifact["kind"] == "validation_report"]
    assert len(reports) == 2

    # Every stored content is valid against its canonical schema + rules.
    value_lists = wf.latest_definition().documents.value_lists()
    plan_values = sink.changes.entries.offered_values(
        project_id_of("project-1"),
        ["elicitation_plan.topics", "elicitation_plan.stakeholder_types"],
    )
    for artifact in sink.artifacts:
        violations = content_rules.validate_content(
            artifact["kind"], artifact["content"], value_lists=value_lists
        )
        assert violations == [], (artifact["kind"], violations)
    for entry in sink.items:
        violations = content_rules.validate_content(
            entry["kind"],
            entry["content"],
            value_lists=value_lists,
            plan_values=plan_values,
        )
        assert violations == [], (entry["key"], violations)

    # The checkpoints took their default option: everything reviewed approved.
    assert analysis["review_status"] in {"approved"}  # noqa: FURB171 - older than the rule
    assert spec["review_status"] == "approved"
    outcomes = final["checkpoint_outcomes"]
    # The agents that ask before they write do not ask when their checkpoint is off, so the run
    # never walks `checkpoint_plan`, `ask_personas` or `ask_spec`.
    assert {outcome["node"] for outcome in outcomes} == {
        "checkpoint_personas",
        "ask_analysis",
        "checkpoint_analysis",
        "checkpoint_spec",
    }
    assert all(outcome["option"] in {"", "approve", "accept", "ok"} for outcome in outcomes)

    # Directives: the rework round a checkpoint reject triggered was `rework`;
    # the auto-approve pass records none (§2.4), so this set is data-driven.
    kinds = {row["kind"] for row in directives.rows}
    assert kinds <= {"rework", "intent"}


def test_a_validator_that_never_passes_ends_the_run_at_the_limit_of_its_edge() -> None:
    sink = InMemoryStepResults()
    directives = InMemoryDirectiveSink()
    models = dict.fromkeys(SCRIPTED_MODELS, ModelId("fake:always-fail-validation"))

    final = compiled_requirements_graph().invoke(
        run_state(), context=fake_run_context(sink, directives, models)
    )

    assert final["status"] != "failed", final.get("error")
    # It checked as often as `max_iterations` says, and sent the work back once: after the last
    # check nothing is left that would read a directive.
    assert final["trail"].count("validator") == 2
    assert final["trail"][-1] == "validator"
    assert [row["target_node"] for row in directives.rows].count("requirement_engineer") == 1


def test_get_graph_topology_matches_definition() -> None:
    graph = compiled_requirements_graph()
    drawn = graph.get_graph()

    node_ids = (
        set(drawn["nodes"])
        if isinstance(drawn, dict)
        else {getattr(node, "id", node) for node in drawn.nodes}
    )
    assert len(node_ids) == 23, "the nodes of the definition, the safe point and the two ends"
    assert "planner" in node_ids
    assert "corpus_builder" in node_ids
    assert "stakeholder_miner" in node_ids
    assert "validator" in node_ids
    assert "intent_router" in node_ids
    assert "checkpoint_plan" in node_ids

    edge_pairs = (
        drawn["edges"]
        if isinstance(drawn, dict)
        else [(edge.source, edge.target) for edge in drawn.edges]
    )
    edges = {tuple(pair) for pair in edge_pairs}
    # The definition's rows, error drains aside.
    definition_pairs = {
        (str(row["source"]), str(row["target"])) for row in wf.latest_definition().graph.edges()
    }
    # Every node goes to the safe point, which goes on along the edges of the node it follows,
    # turns to the intent router for a message, or ends the run.
    safe_point = graph_node_ids.SAFE_POINT
    sources = {source for source, _target in definition_pairs if source != "__start__"}
    after_safe_point = {target for source, target in edges if source == safe_point}
    assert {(source, safe_point) for source in sources} <= edges
    assert {target for source, target in definition_pairs if source != "__start__"} | {
        "intent_router",
        "__end__",
    } == after_safe_point
    assert {pair for pair in edges if pair[0] == "__start__"} == {
        pair for pair in definition_pairs if pair[0] == "__start__"
    }


@pytest.mark.parametrize(
    "case",
    sorted(
        (role, int(entry["prompt_version"]))
        for role, entry in latest_definition().roles.agent_roles().items()
    ),
)
def test_every_prompt_loads_and_validates(case: tuple[str, int]) -> None:
    role, version = case
    prompt = prompt_loader.load_cached(GRAPH_PACKAGE, role, version)
    assert prompt.role == role
    assert prompt.version == version
    text = prompt.system + prompt.user
    assert "# System" not in text
    assert "# User" not in text


def test_fake_model_returns_instead_of_providers() -> None:
    # bind_tools wiring: the fake model answers the bound schema with a tool
    # call the StructuredResponse parser turns back into the model instance.
    fake = FakeChatModel(demo=DemoData())
    bound = fake.bind_tools([InterviewerTurnOutput])
    answer = bound.with_structured_output(InterviewerTurnOutput)
    result = answer.invoke(
        [("system", "x"), ("human", "PERSONA: Minh\nROLE: Student\nTRANSCRIPT SO FAR:\n(none)")]
    )
    assert isinstance(result, InterviewerTurnOutput)
    assert result.stop is False
    assert result.question


def test_research_gates_fail_the_run_at_the_lying_node() -> None:
    """Every honesty gate fires at the node that lied (the V5 contract).

    The research chain is plain edges, so a failing node's successors would
    run anyway and their own surface error would overwrite the root cause's;
    the `stop_prior_failure` guard keeps the kept error on the first failing
    node. Each variant of the demo dataset lies in one place and the run must
    fail on exactly that node's gate message.
    """

    class InventedUrlsData(DemoData):
        @staticmethod
        def CorpusBuilderOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            answer = corpus_answer(system, user, call_number)
            sources = cast("list[dict[str, object]]", answer["sources"])
            fake = dict(sources[0])
            fake.update(
                {"ref": "S9", "title": "Fabricated study", "url": "https://invented.test/doc"}
            )
            sources.append(fake)
            return answer

    class AlteredEvidenceData(DemoData):
        @staticmethod
        def GeneratorOutputV2(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            answer = personas_answer(system, user, call_number)
            first = cast("list[dict[str, object]]", answer["personas"])[0]
            evidence = cast("list[dict[str, object]]", first["evidence"])[0]
            evidence["quote"] = str(evidence["quote"]) + " drifted"
            return answer

    cases = [
        # A drifted quote is salvaged from the document and an empty selection falls back to the
        # top search hits, so neither fails a run any more.
        (InventedUrlsData, "corpus_builder_node: ", "selected invented documents"),
        (AlteredEvidenceData, "persona_generator_node: ", "altered the evidence quote of OBS-001"),
    ]
    for dataset_class, node_prefix, needle in cases:
        with patch.object(llm_factory, "make_demo_data", lambda _name, cls=dataset_class: cls()):
            graph = compiled_requirements_graph()
            final = graph.invoke(
                run_state(),
                context=fake_run_context(InMemoryStepResults(), InMemoryDirectiveSink()),
            )
        assert final["status"] == "failed", (dataset_class.__name__, final)
        message = str(final["error"]["message"])
        assert message.startswith(node_prefix), message
        assert needle in message, message


def test_an_upload_the_curation_left_out_is_still_read() -> None:
    web = NewSource(
        ref="SRC-001",
        title="A page",
        url="https://example.org/page",
        publisher="web",
        source_type=ListedKey("other"),
        excerpt="words",
        relevance_reason="on the topic",
    )
    upload = {"title": "Notes", "url": "upload://notes.md", "text": "Staff answer by email."}

    sources = with_every_upload([web], [upload])

    assert [source.url for source in sources] == ["upload://notes.md", web.url]
    assert sources[0].text == "Staff answer by email."
    assert with_every_upload(sources, [upload]) == sources


def test_an_uploaded_document_as_a_hit_is_told_apart_from_a_page_by_its_address() -> None:
    hit = upload_hit("Survey", "survey.md", "Students ask for mentors.")

    assert origin_of(hit["url"]) == "upload"
    assert origin_of("https://example.com/survey") == "web"
    assert with_every_upload([], [hit])[0].publisher == hit["publisher"]


def test_uploaded_documents_lead_the_corpus_and_ground_the_persona() -> None:  # noqa: PLR0914 - older than the rule
    """The upload half of the research corpus (docs/API.md §5): member
    documents render as `upload://` hits the curator keeps first, mining
    quotes their text verbatim, and the persona agent answers on the record
    the upload produced — origin `upload` stamped on the SRC item."""
    sink = InMemoryStepResults()
    directives = InMemoryDirectiveSink()
    upload_text = (
        "Parents report that 70% of mentoring\nquestions repeat weekly. "
        "Staff answer the same ten questions every term."
    )

    def uploaded_documents(project_id: str) -> list[SearchHit]:
        return [
            {
                "title": "Mentoring inbox notes",
                "url": "upload://mentoring-inbox.md",
                "publisher": "upload",
                "year": "",
                "text": upload_text,
            }
        ]

    context = fake_run_context(sink, directives)
    context = context.with_elements(
        replace(context.element(ResearchSources), uploaded_documents=uploaded_documents)
    )
    graph = compiled_requirements_graph()
    final = graph.invoke(run_state(), context=context)

    sources = [entry for entry in sink.items if entry["kind"] == "source_document"]
    by_url = {entry["content"]["url"]: entry for entry in sources}
    upload = by_url["upload://mentoring-inbox.md"]
    assert upload["content"]["origin"] == "upload"
    assert upload["content"]["text"] == upload_text
    assert by_url["https://en.wikipedia.org/wiki/Mentorship"]["content"]["origin"] == "web"

    observations = [entry for entry in sink.items if entry["kind"] == "stakeholder_observation"]
    uploaded_obs = next(
        entry for entry in observations if entry["content"]["source"] == upload["key"]
    )
    expected_quote = "Parents report that 70% of mentoring questions repeat weekly."
    assert uploaded_obs["content"]["evidence"] == expected_quote

    personas = [entry for entry in sink.items if entry["kind"] == "persona"]
    assert len(personas) == 1
    persona = personas[0]
    assert persona["content"]["grounded_in"] == [uploaded_obs["key"]]
    assert persona["content"]["evidence"] == [
        {
            "observation": uploaded_obs["key"],
            "source": upload["key"],
            "quote": expected_quote,
        }
    ]
    assert persona["content"]["stakeholder_type"] == "Student"

    grounded = [row for row in sink.links if row["link_type"] == "grounded_in"]
    assert {row["source_key"] for row in grounded} == {persona["key"]}

    # The whole run settles green on the one-persona fixtures: analysis,
    # specification, backlog and a passing validation all in the store.
    assert final["status"] == "succeeded", (final.get("error"), final.get("current_stage"))
    for kind in (REQUIREMENTS_ANALYSIS, REQUIREMENT_SPECIFICATION, PRODUCT_BACKLOG):
        assert sink.entries.read_artifact(RUN_PROJECT_ID, kind) is not None, kind
    assert [entry for entry in sink.items if entry["kind"] == "spec_requirement"]
    assert sink.entries.read_artifact(RUN_PROJECT_ID, RESEARCH_CORPUS) is not None
    reports = [a for a in sink.artifacts if a["kind"] == "validation_report"]
    assert len(reports) == 1
    assert reports[0]["content"]["status"] == "pass"


def _item(sink: InMemoryStepResults, item_id: str) -> dict[str, object]:
    return next(entry for entry in sink.items if entry["item_id"] == item_id)


def test_the_evidence_of_a_requirement_quotes_its_message_word_for_word() -> None:
    sink = finished_run()

    evidence = [
        link
        for link in sink.links
        if link["link_type"] == "evidenced_by"
        and _item(sink, link["source_id"])["kind"] == "raw_requirement"
    ]

    assert evidence
    for link in evidence:
        message = _item(sink, link["target_id"])["content"]
        assert link["quote"], f"{link['source_key']} quotes nothing"
        assert link["quote"] in str(message["content"])  # type: ignore[index]
        assert link["source_quote"] is None


def test_a_quote_that_is_not_in_the_message_makes_the_sink_refuse_the_link() -> None:
    sink = finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    message = next(entry for entry in sink.items if entry["kind"] == "interview_message")

    with pytest.raises(IntegrityError):
        sink.step().changes.add_link(
            source_id=str(raw["item_id"]),
            target_id=str(message["item_id"]),
            link_type=LinkType("derived_from"),
            target_quote="words that nobody said",
        )


def test_an_interviewer_that_stops_before_asking_still_asks_the_opening_question() -> None:
    class SilentOpeningData(DemoData):
        @staticmethod
        def InterviewerTurnOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            if " interviewer:" in user:
                return interviewer_turn_answer(system, user, call_number)
            return {
                "question": "",
                "stop": True,
                "summary": "Nothing was asked.",
                "report": "I stopped before asking anything.",
                "top_findings": ["Nothing was asked."],
                "covered_by_last_answer": [],
            }

    sink = InMemoryStepResults()
    with patch.object(llm_factory, "make_demo_data", lambda _name: SilentOpeningData()):
        final = compiled_requirements_graph().invoke(
            run_state(), context=fake_run_context(sink, InMemoryDirectiveSink())
        )

    assert final["status"] == "succeeded", final.get("error")
    transcripts = [a for a in sink.artifacts if a["kind"] == "interview_transcript"]
    assert transcripts
    for transcript in transcripts:
        assert sink.entries.read_items(str(transcript["artifact_id"])), transcript["title"]


def test_the_state_keeps_a_transcript_as_a_reference_without_its_content() -> None:
    sink = InMemoryStepResults()
    written = [
        transcript
        for chunk in compiled_requirements_graph().stream(
            run_state(),
            context=fake_run_context(sink, InMemoryDirectiveSink()),
            stream_mode="updates",
        )
        for update in chunk.values()
        if update
        for transcript in update.get("interview_transcripts", [])
    ]

    assert written
    assert all(
        set(transcript) == {"artifact_id", "kind", "title", "version"} for transcript in written
    )


def test_every_interviewed_persona_is_marked_as_interviewed() -> None:
    sink = finished_run()

    statuses = [
        item["content"]["interview_status"] for item in sink.items if item["kind"] == "persona"
    ]

    assert statuses
    assert set(statuses) == {"completed"}


def test_evidence_that_names_a_question_is_linked_to_its_answer() -> None:
    sink = finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    question, answer = [e for e in sink.items if e["kind"] == "interview_message"][-2:]
    known: links.Known = {
        str(entry["key"]): {
            "item_id": str(entry["item_id"]),
            "kind": ItemKind("interview_message"),
            "key": str(entry["key"]),
            "version": 1,
        }
        for entry in (question, answer)
    }
    words = str(cast("dict[str, Any]", answer["content"])["content"])
    before = len(sink.links)

    analyst._evidence_links(  # noqa: SLF001 - older than the rule
        sink.step(),
        str(raw["item_id"]),
        known,
        [
            EvidencedBy(message=str(question["key"]), target_quote=words),
            EvidencedBy(message=str(answer["key"]), target_quote=words),
        ],
    )

    added = sink.links[before:]
    assert [(link["target_id"], link["quote"]) for link in added] == [(answer["item_id"], words)]


def test_a_quote_that_does_not_hold_keeps_the_link_without_it() -> None:
    """A quote that does not hold is dropped; the link stays, because it is the trace."""
    sink = finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    messages = [entry for entry in sink.items if entry["kind"] == "interview_message"]
    other = next(
        entry
        for entry in messages
        if all(
            link["target_id"] != entry["item_id"]
            for link in sink.links
            if link["source_id"] == raw["item_id"]
        )
    )
    known = {
        str(other["key"]): ItemRef(
            item_id=str(other["item_id"]),
            kind=ItemKind("interview_message"),
            key=str(other["key"]),
            version=1,
        )
    }
    before = len(sink.links)

    links.link_each(
        sink.step(),
        str(raw["item_id"]),
        EVIDENCED_BY,
        known,
        [MessageLink(message=str(other["key"]), target_quote="words that nobody said")],
    )

    assert len(sink.links) == before + 1
    assert sink.links[-1]["quote"] is None


def test_an_issue_is_linked_to_the_requirement_that_the_same_answer_adds() -> None:
    links = [link for link in finished_run().links if link["link_type"] == "concerns"]

    sources = {str(link["source_key"]).split("-", maxsplit=1)[0] for link in links}
    assert sources == {"ASM", "AMB", "CONF"}


def test_a_link_to_an_unknown_key_is_left_out() -> None:
    sink = finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    before = len(sink.links)

    links.link_each(
        sink.step(), str(raw["item_id"]), EVIDENCED_BY, {}, [MessageLink(message="MSG-999")]
    )

    assert len(sink.links) == before


def test_a_link_of_an_item_to_itself_is_left_out() -> None:
    sink = finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    before = len(sink.links)

    links.add_link(
        sink.step(),
        source_id=str(raw["item_id"]),
        target_id=str(raw["item_id"]),
        link_type=kinds.DERIVED_FROM,
    )

    assert len(sink.links) == before


def test_every_agent_step_reports_to_the_user_except_the_persona_answers() -> None:
    sink = finished_run()

    roles = [report["agent_role"] for report in sink.reports_by_role]

    assert roles[:3] == ["intent_router", "planner", "corpus_builder"]
    assert roles.count("stakeholder_miner") == 1, "one report for the whole mining step"
    assert {"persona_generator", "analyst", "requirement_engineer", "backlog_manager"} <= set(roles)
    assert "validator" in roles
    assert roles.count("interviewer") == len(_transcripts(sink)), (
        "one report for each interview, when the interviewer stops"
    )
    assert "persona_agent" not in roles
    assert all(report["content"].strip() for report in sink.reports_by_role)
    mined = next(r for r in sink.reports_by_role if r["agent_role"] == "stakeholder_miner")
    assert mined["content"].count("\n- **") == 2, "one bullet for each document, under its title"


class _AskingPlannerData(DemoData):
    """A planner that has one question for the user before it plans."""

    seen_by_the_plan: ClassVar[list[str]] = []

    PlannerQuestionsOutput = staticmethod(
        lambda system, user, call_number: {
            "questions": [
                {
                    "key": "login",
                    "kind": "single_select",
                    "prompt": "How do students sign in?",
                    "choices": [
                        {"key": "campus", "label": "With their campus account"},
                        {"key": "own", "label": "With an account of this app"},
                    ],
                    "default_choice_keys": ["campus"],
                }
            ],
        }
    )

    @staticmethod
    def PlannerOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
        _AskingPlannerData.seen_by_the_plan.append(user)
        return plan_answer(system, user, call_number)


def _state_asking_before_the_plan() -> REState:
    state = run_state()
    state["run_config"]["review_checkpoints"] = ["checkpoint_plan"]
    return state


def test_the_planner_asks_first_and_the_questions_never_become_a_part_of_the_plan() -> None:
    """The first round of a project, with the plan checkpoint on, ends with the questions: they
    wait in the brief of the checkpoint that asks them, and no plan is written yet."""
    sink = InMemoryStepResults()

    with patch.object(llm_factory, "make_demo_data", lambda _name: _AskingPlannerData()):
        update: REStateUpdate = planner.planner_node(
            _state_asking_before_the_plan(), fake_run_context(sink, InMemoryDirectiveSink())
        )

    (question,) = update["review_briefs"][node_ids.CHECKPOINT_PLAN]["questions"]
    assert question["key"] == "login"
    assert "elicitation_plan" not in update, "no plan before the answers"
    assert sink.entries.read_artifact(RUN_PROJECT_ID, ELICITATION_PLAN) is None
    assert (
        next_node(node_ids.PLANNER, {**run_state(), **update}, latest_definition().version)
        == "checkpoint_plan"
    )


def test_after_the_answers_the_planner_writes_the_plan_from_them_and_asks_nothing_more() -> None:
    _AskingPlannerData.seen_by_the_plan.clear()
    state = _state_asking_before_the_plan()
    state["initial_intent"] += "\n\nClarifications from the user:\n- How do students sign in?: own"
    state["checkpoint_outcomes"] = [
        {"node": node_ids.CHECKPOINT_PLAN, "option": "", "feedback": "", "automatic": False}
    ]
    state["review_briefs"] = {
        node_ids.CHECKPOINT_PLAN: {
            "questions": [{"key": "login", "kind": "free_text", "prompt": "?"}]
        }
    }
    sink = InMemoryStepResults()

    with patch.object(llm_factory, "make_demo_data", lambda _name: _AskingPlannerData()):
        update: REStateUpdate = planner.planner_node(
            state, fake_run_context(sink, InMemoryDirectiveSink())
        )

    assert "elicitation_plan" in update
    assert update["review_briefs"][node_ids.CHECKPOINT_PLAN] == {"questions": []}
    assert "How do students sign in?: own" in _AskingPlannerData.seen_by_the_plan[0]
    plan = sink.entries.read_artifact(RUN_PROJECT_ID, ELICITATION_PLAN)
    assert plan is not None
    assert "questions" not in plan["content"], "the questions are asked, not documented"
    assert (
        next_node(node_ids.PLANNER, {**state, **update}, latest_definition().version)
        == "corpus_builder"
    )


def test_a_plan_that_has_no_question_clears_the_brief_of_the_round_before() -> None:
    """A planning round that asks nothing must not leave the questions of the round before
    waiting in the brief, or a later plan would re-ask what the user already settled."""
    state = run_state()
    state["review_briefs"] = {
        node_ids.CHECKPOINT_PLAN: {
            "questions": [{"key": "stale", "kind": "free_text", "prompt": "An old question?"}]
        }
    }

    update: REStateUpdate = planner.planner_node(
        state, fake_run_context(InMemoryStepResults(), InMemoryDirectiveSink())
    )

    assert update["review_briefs"][node_ids.CHECKPOINT_PLAN] == {"questions": []}


def _transcripts(sink: InMemoryStepResults) -> list[dict[str, object]]:
    return [entry for entry in sink.artifacts if entry["kind"] == "interview_transcript"]


def test_a_transcript_gets_a_sentence_about_what_the_persona_said() -> None:
    sink = finished_run()

    transcripts = _transcripts(sink)

    assert len(transcripts) == 3
    for transcript in transcripts:
        content = transcript["content"]
        assert content["status"] == "completed"  # type: ignore[index]
        assert content["stop_reason"] == "interviewer_stopped"  # type: ignore[index]
        assert 0 < len(str(transcript["summary"])) <= 160


def test_an_interview_that_reaches_the_turn_limit_is_closed_and_summed_up_too() -> None:
    sink = finished_run(max_turns=3)

    transcripts = _transcripts(sink)

    assert len(transcripts) == 3
    for transcript in transcripts:
        content = transcript["content"]
        assert content["status"] == "completed"  # type: ignore[index]
        assert content["stop_reason"] == "max_turns"  # type: ignore[index]
        assert content["turn_count"] == 3  # type: ignore[index]
        assert transcript["summary"]


def test_a_rework_directive_refers_to_its_issues_and_the_personas_to_interview_again() -> None:
    sink = finished_run()
    analysis = sink.entries.read_artifact(RUN_PROJECT_ID, REQUIREMENTS_ANALYSIS)
    assert analysis is not None
    conflicts = [
        entry
        for entry in sink.entries.read_items(analysis["artifact_id"])
        if entry["kind"] == "conflict"
    ]
    assert conflicts, "the scripted analysis records a conflict between personas"

    items = rework_elicitation._rework_items(sink.step(), conflicts)  # noqa: SLF001 - older than the rule

    about = [item for item in items if item["role"] == "about"]
    addressed = [item for item in items if item["role"] == "addressed_to"]
    assert {item["item_id"] for item in about} == {str(c["item_id"]) for c in conflicts}
    assert addressed, "the personas on each side of the conflict are interviewed again"
    persona_kinds = {_item(sink, item["item_id"])["kind"] for item in addressed}
    assert persona_kinds == {"persona"}
    assert len({item["item_id"] for item in addressed}) == len(addressed)


def _messages(sink: InMemoryStepResults, speaker_is_interviewer: bool) -> list[dict[str, object]]:  # noqa: FBT001 - older than the rule
    return [
        entry["content"]
        for entry in sink.items
        if entry["kind"] == "interview_message"
        and (entry["content"]["speaker"] == "interviewer") == speaker_is_interviewer
    ]


def test_the_interviewer_tells_what_kind_of_question_it_asks_and_what_it_digs_into() -> None:
    sink = finished_run()

    questions = _messages(sink, speaker_is_interviewer=True)

    kinds = [str(question["message_kind"]) for question in questions]
    assert kinds[:3] == ["opening", "follow_up", "new_topic"]
    follow_up = next(question for question in questions if question["message_kind"] == "follow_up")
    assert str(follow_up["follows_up_on"]).startswith("PER-001#")
    assert all(question["covers"] == [] for question in questions)


def test_the_interviewer_judges_what_each_answer_gave_and_the_persona_never_sees_it() -> None:
    sink = finished_run()

    answers = _messages(sink, speaker_is_interviewer=False)

    assert all(answer["message_kind"] == "answer" for answer in answers)
    assert any(answer["covers"] for answer in answers), "an answer was judged to give data"
    first = next(entry for entry in sink.items if entry["kind"] == "interview_message")
    lines = transcript_lines("PER-001", [cast("Any", first)])
    assert all("covers" not in line for line in lines)


def test_a_closed_transcript_says_what_was_covered_and_what_stood_out() -> None:
    sink = finished_run()

    for transcript in _transcripts(sink):
        content = cast("dict[str, Any]", transcript["content"])
        assert content["top_findings"], "the interviewer wrote what stood out"
        assert content["follow_ups"]
        coverage = content["data_coverage"]
        assert coverage
        assert {entry["covered"] for entry in coverage} <= {True, False}
        assert any(entry["covered"] for entry in coverage)


def test_the_interviewer_is_told_how_many_turns_an_interview_may_have() -> None:
    seen: list[str] = []

    class RecordingData(DemoData):
        @staticmethod
        def InterviewerTurnOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            seen.append(user)
            return interviewer_turn_answer(system, user, call_number)

    state = run_state()
    with patch.object(llm_factory, "make_demo_data", lambda _name: RecordingData()):
        compiled_requirements_graph().invoke(
            state, context=fake_run_context(InMemoryStepResults(), InMemoryDirectiveSink())
        )

    budget = RunConfig.model_validate(state["run_config"]).parameters.max_turns
    assert seen
    assert all(f"<max_turns>\n{budget}\n</max_turns>" in user for user in seen)
    assert "<limit_reached>\nno\n" in seen[0]


def test_the_interviewer_is_given_what_is_still_to_collect() -> None:
    items = ["how often", "what it costs"]
    message: Any = {"content": {"speaker": "PER-001", "covers": ["how often"]}, "key": "PER-001#2"}
    messages = [message]

    lines = interview_coverage.coverage_lines(items, messages)

    assert lines == "- [x] how often\n- [ ] what it costs"
    assert interview_coverage.coverage_lines([], messages).startswith("(the plan lists no data")


class _UnclearMessageData(DemoData):
    """A router that cannot tell what the message wants changed, and asks."""

    IntentDirectiveOutput = staticmethod(
        lambda system, user, call_number: {
            "target_node": "requirement_engineer",
            "instruction": "Change the booking limit.",
            "about": [],
            "questions": [
                {
                    "key": "limit",
                    "kind": "single_select",
                    "prompt": "Which limit do you mean?",
                    "choices": [
                        {"key": "length", "label": "How long a room is booked"},
                        {"key": "ahead", "label": "How far ahead a room is booked"},
                    ],
                    "default_choice_keys": ["length"],
                }
            ],
        }
    )


def _router_context(message: str, project: InMemoryStepResults | None = None) -> RunContext:
    """A message to `project`, by default one that holds every document, so that any step can read
    what it needs."""
    return fake_run_context(project or finished_run(), InMemoryDirectiveSink()).with_elements(
        ThreadMessages(pending=[{"id": "m1", "content": message}])
    )


def _router_state(*, asks_on: bool) -> REState:
    state = run_state()
    state["first_run"] = False
    state["run_config"]["review_checkpoints"] = ["ask_message"] if asks_on else []
    return state


def test_the_router_asks_when_the_message_is_too_unclear_and_comes_back_with_the_answers() -> None:
    with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
        update: REStateUpdate = intent_router.intent_router_node(
            _router_state(asks_on=True), _router_context("Change the limit")
        )

    brief = update["review_briefs"][node_ids.ASK_MESSAGE]
    assert [question["key"] for question in brief["questions"]] == ["limit"]
    assert brief["message"].endswith("Change the limit")
    assert update["routed_target"] == "ask_message"
    assert "rework_directives" not in update, "no directive before the message is understood"
    assert (
        next_node(node_ids.INTENT_ROUTER, {**run_state(), **update}, latest_definition().version)
        == "ask_message"
    )
    assert next_node(node_ids.ASK_MESSAGE, run_state(), LATEST_VERSION) == "intent_router"


def test_the_router_reads_the_message_with_the_answers_and_does_not_ask_twice() -> None:
    state = _router_state(asks_on=True)
    state["review_briefs"] = {
        node_ids.ASK_MESSAGE: {
            "questions": [],
            "message": "1. Change the limit",
            "answered_message": (
                "1. Change the limit\n\nClarifications from the user:\n- Which: length"
            ),
        }
    }

    with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
        context = fake_run_context(finished_run(), InMemoryDirectiveSink())
        update: REStateUpdate = intent_router.intent_router_node(state, context)

    assert update["routed_target"] == "requirement_engineer"
    assert update["review_briefs"][node_ids.ASK_MESSAGE] == {}, "the next message starts clean"
    assert update["rework_directives"]


def test_the_directive_of_the_first_message_is_not_a_rework_instruction() -> None:
    state = run_state()
    state["first_run"] = True

    update = intent_router.intent_router_node(
        state, _router_context(DEMO_INTENT, InMemoryStepResults())
    )

    assert update["routed_target"] == "planner"
    assert "rework_directives" not in update, "the steps after the plan would read it as rework"


def test_a_router_whose_ask_is_off_acts_on_its_best_guess() -> None:
    with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
        update = intent_router.intent_router_node(
            _router_state(asks_on=False), _router_context("Change it")
        )

    assert update["routed_target"] == "requirement_engineer"


def test_a_later_planning_round_reads_what_the_user_asked_to_change_and_the_plan_that_exists() -> (
    None
):
    seen: list[str] = []

    class RecordingPlannerData(DemoData):
        @staticmethod
        def PlannerOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            seen.append(user)
            return plan_answer(system, user, call_number)

    sink = InMemoryStepResults()
    directives = InMemoryDirectiveSink()
    context = fake_run_context(sink, directives)

    with patch.object(llm_factory, "make_demo_data", lambda _name: RecordingPlannerData()):
        planner.planner_node(run_state(), context)
        later = run_state()
        later["first_run"] = False
        later["rework_directives"] = [
            directives.create_directive(
                "run-1",
                "intent",
                target_node=node_ids.PLANNER,
                source=DirectiveSource.MESSAGE,
                iteration=0,
                instruction="Include the faculty among the stakeholders.",
                items=[],
            )
        ]
        planner.planner_node(later, context)

    assert "(none yet)" in seen[0]
    assert "Include the faculty among the stakeholders." in seen[1]
    assert "(none yet)" not in seen[1], "the plan that exists is given to the planner"
    assert '"objectives"' in seen[1]


def test_a_step_that_has_nothing_to_read_sends_the_message_to_the_step_that_makes_it() -> None:
    """The router chooses the step; the server only moves the choice back to the earliest step
    whose input is missing, so that a new project, which holds nothing, always starts at the
    planner, and the router needs no rule about first messages."""

    def routed(
        state: REState, *, asks_on: bool = True, steps: InMemoryStepResults | None = None
    ) -> tuple[REStateUpdate, InMemoryDirectiveSink]:
        state["run_config"]["review_checkpoints"] = ["ask_message"] if asks_on else []
        directives = InMemoryDirectiveSink()
        context = fake_run_context(steps or InMemoryStepResults(), directives)
        with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
            update = intent_router.intent_router_node(state, context)
        return update, directives

    # The model wants the requirement engineer, and a new project holds no document at all.
    update, directives = routed(run_state())
    assert update["routed_target"] == "planner"
    assert [row["target_node"] for row in directives.rows] == ["planner"]
    assert not update["review_briefs"][node_ids.ASK_MESSAGE], "the planner asks its own questions"
    assert next_node(node_ids.START, run_state(), LATEST_VERSION) == "intent_router"

    # Interviews are held but nothing was analyzed: the analyst comes first.
    held = finished_run()
    for item in held.items:
        if item["kind"] == ANALYZED_REQUIREMENT:
            held.step().changes.drop_item(str(item["item_id"]))
    update, _ = routed(run_state(), asks_on=False, steps=held)
    assert update["routed_target"] == "analyst"


def _reader_of(fake: object) -> EntryReader:
    """A fake that reads like the entries of a step."""
    return cast("EntryReader", fake)


def _step_over(fake: object) -> StepContext:
    """A step whose reads and writes both go to a fake that records them."""
    return StepContext(
        _reader_of(fake),
        None,
        cast("StepChanges", fake),
        project_id=RUN_PROJECT_ID,
        run_config=RunConfig(models={}, review_checkpoints=[]),
    )


class _AnswerThatKeepsMoving:
    """An answer item another run of the project keeps writing, seen through the same two calls
    the interviewer makes."""

    def __init__(self, *, stale_writes: int) -> None:
        self.stale_writes = stale_writes
        self.reads = 0
        self.writes = 0

    def read_item(self, item_id: str) -> dict[str, Any]:
        self.reads += 1
        return {
            "item_id": item_id,
            "kind": ItemKind("interview_message"),
            "key": "MSG-002",
            "version": self.reads,
            "review_status": ReviewStatus.DRAFT,
            "content": {**message_content("I book on my phone."), "speaker": "Minh"},
            "links": [],
        }

    def update_item_content(
        self,
        item_id: str,
        content: dict[str, Any],
        *,
        reason: str,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        self.writes += 1
        if self.writes <= self.stale_writes:
            raise StaleItemError("MSG-002", 9, 2)  # noqa: EM101 - the key of the item
        return {"item_id": item_id, "key": "MSG-002", "version": 10}


def _answer_messages() -> list[ItemRecord]:
    return [
        {
            "item_id": "a1",
            "kind": ItemKind("interview_message"),
            "key": "MSG-002",
            "version": 1,
            "review_status": ReviewStatus.DRAFT,
            "content": {**message_content("I book on my phone."), "speaker": "Minh"},
            "links": [],
        }
    ]


def test_a_write_that_loses_a_race_is_tried_again_on_a_fresh_read() -> None:
    sink = _AnswerThatKeepsMoving(stale_writes=1)

    interviewer._record_what_the_last_answer_gave(  # noqa: SLF001 - older than the rule
        _step_over(sink),
        _answer_messages(),
        InterviewerTurnOutput(
            question="What else?",
            question_kind="follow_up",
            covered_by_last_answer=["phone"],
        ),
    )

    assert (sink.reads, sink.writes) == (2, 2)


def test_an_answer_that_keeps_moving_fails_the_run_with_item_conflict() -> None:
    sink = _AnswerThatKeepsMoving(stale_writes=99)

    with pytest.raises(RunLimitError) as raised:
        interviewer._record_what_the_last_answer_gave(  # noqa: SLF001 - older than the rule
            _step_over(sink),
            _answer_messages(),
            InterviewerTurnOutput(
                question="What else?",
                question_kind="follow_up",
                covered_by_last_answer=["phone"],
            ),
        )

    assert raised.value.code == "item_conflict"
    assert (sink.reads, sink.writes) == (
        interviewer.ITEM_WRITE_ATTEMPTS,
        interviewer.ITEM_WRITE_ATTEMPTS,
    )


def _spec_item(key: str, *, kind: str, criteria: list[str], fit: str | None) -> ItemRecord:
    return {
        "item_id": f"item-{key}",
        "kind": ItemKind("spec_requirement"),
        "key": key,
        "version": 1,
        "review_status": ReviewStatus.APPROVED,
        "content": spec_requirement_content(f"{key} title", criteria, kind, fit),
        "links": [],
    }


def test_a_requirement_that_says_nothing_a_tester_can_check_is_an_issue() -> None:
    bare = _spec_item("REQ-004", kind="non_functional", criteria=[], fit=None)
    sound = _spec_item(
        "REQ-006", kind="non_functional", criteria=["Loads in 2 s"], fit="2 s at P95"
    )

    issues = validator.untestable_issues([bare, sound])

    assert len(issues) == 1
    assert issues[0].ref == "check001"
    assert "REQ-004" in issues[0].description
    assert "no acceptance criterion" in issues[0].description
    assert "no fit criterion" in issues[0].description


def test_a_functional_requirement_only_needs_one_criterion() -> None:
    functional = _spec_item("REQ-001", kind="functional", criteria=["Returns the mentor"], fit=None)

    assert validator.untestable_issues([functional]) == []


class _RecordingSink:
    """The two calls the engineer makes while closing a question, and nothing else."""

    def __init__(self, item: dict[str, Any]) -> None:
        self.item = item
        self.closed: list[tuple[str, dict[str, Any]]] = []

    def read_artifact(self, project_id: str, kind: str) -> dict[str, Any] | None:
        return None

    def read_items(self, artifact_id: str) -> list[Any]:
        return []

    def update_item_content(
        self,
        item_id: str,
        content: dict[str, Any],
        *,
        reason: str,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        self.closed.append((item_id, content))
        return {"item_id": item_id, "key": self.item["key"], "version": 2}


def test_the_requirement_that_answers_an_open_question_closes_it() -> None:
    question = {
        "item_id": "amb",
        "kind": "ambiguity_issue",
        "key": "AMB-001",
        "version": 3,
        "review_status": "approved",
        "content": ambiguity_content("How long a session lasts"),
        "links": [],
    }
    sink = _RecordingSink(question)

    specification_frame.close_resolved(
        _step_over(sink),
        [cast("ItemRecord", question)],
        [ResolutionDraft(ambiguity="AMB-001", resolution="A session lasts 30 minutes.")],
    )

    assert len(sink.closed) == 1
    item_id, content = sink.closed[0]
    assert item_id == "amb"
    assert content == {"status": "resolved", "resolution": "A session lasts 30 minutes."}


def test_a_question_that_is_not_open_is_left_alone() -> None:
    settled = {
        "item_id": "amb",
        "kind": "ambiguity_issue",
        "key": "AMB-002",
        "version": 1,
        "review_status": "approved",
        "content": {
            **ambiguity_content("Who verifies a mentor", "resolved"),
            "resolution": "An admin.",
        },
        "links": [],
    }
    sink = _RecordingSink(settled)

    specification_frame.close_resolved(
        _step_over(sink),
        [cast("ItemRecord", settled)],
        [ResolutionDraft(ambiguity="AMB-002", resolution="An administrator.")],
    )

    assert sink.closed == []


def test_every_tool_that_a_role_names_is_built_with_its_description() -> None:
    definitions = [wf.definition_at(version) for version in range(1, LATEST_VERSION + 1)]
    named = {
        tool.name
        for definition in definitions
        if definition is not None
        for role in definition.roles.role_names()
        for tool in definition.roles.execution_of(role).tools
    }

    add_tools = drafts_by_tool((*analysis_drafts(()), *specification_drafts(), *backlog_drafts()))
    for name in named:
        assert name in BUILDERS or name in add_tools
        assert load_tool_description(GRAPH_PACKAGE, name)
