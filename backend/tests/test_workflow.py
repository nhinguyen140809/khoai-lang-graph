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

import re
from typing import TYPE_CHECKING, Any, ClassVar, cast
from unittest.mock import patch

import pytest
from pydantic import BaseModel

import khoailanggraph.llm.factory as llm_factory
from khoailanggraph.agents.requirements_engineering import nodes, review, routing
from khoailanggraph.agents.requirements_engineering.outputs import (
    EvidencedBy,
    MessageLink,
    NewSource,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from langchain_core.runnables import RunnableConfig

    from khoailanggraph.agents.requirements_engineering.ports import ArtifactSink, ItemRecord

from khoailanggraph.agents import prompts as prompt_loader
from khoailanggraph.agents.requirements_engineering import definition as wf
from khoailanggraph.agents.requirements_engineering.definition import agent_roles
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.nodes import PROMPTS_PACKAGE
from khoailanggraph.agents.requirements_engineering.outputs import (
    InterviewerTurnOutput,
    ResolutionDraft,
)
from khoailanggraph.agents.requirements_engineering.ports import RunLimitError, StaleItemError
from khoailanggraph.agents.requirements_engineering.state import REState, make_initial_state
from khoailanggraph.agents.requirements_engineering.views import transcript_lines
from khoailanggraph.domain import rules as domain_rules
from khoailanggraph.domain.errors import IntegrityError
from khoailanggraph.llm import reset_model_cache
from support.fake_data import (
    DEMO_INTENT,
    DemoData,
    _corpus,
    _interviewer_turn,
    _personas,
    _plain,
)
from support.fake_llm import FakeChatModel
from support.fake_search import demo_research_search
from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink

ROLES = sorted(agent_roles())


def fake_config(sink: ArtifactSink, directives: InMemoryDirectiveSink) -> RunnableConfig:
    return {
        "configurable": {
            "run_id": "run-1",
            "artifact_sink": sink,
            "directive_sink": directives,
            "models": {role: "fake:demo" for role in ROLES},
            "research_search": demo_research_search,
            "project_documents": lambda _project_id: [],
            "pending_messages": [{"id": "m0", "content": DEMO_INTENT}],
        }
    }


def run_state(max_turns: int = 6) -> REState:
    return make_initial_state(
        "project-1",
        DEMO_INTENT,
        {
            "models": {role: "fake:demo" for role in ROLES},
            "review_checkpoints": [],
            "output_language": "en",
            "max_steps": 200,
            "max_cost_usd": None,
            "parameters": {
                "target_sources_num": 3,
                "target_personas_num": 3,
                "max_personas": 3,
                "max_turns": max_turns,
                "max_iterations": 2,
            },
        },
        first_run=True,
    )


@pytest.fixture(autouse=True)
def fresh_models() -> Generator[None]:
    reset_model_cache()
    yield
    reset_model_cache()


def test_full_workflow_succeeds_and_passes_domain_rules() -> None:
    sink = InMemoryArtifactSink()
    directives = InMemoryDirectiveSink()
    graph = build_re_graph()

    final = graph.invoke(run_state(), config=fake_config(sink, directives))

    # The run closed itself cleanly after two validation passes.
    assert final["status"] == "succeeded", final.get("error")
    assert final["error"] is None
    assert final["iteration_count"] == 2

    # Every stage wrote its artifact exactly as v1 defines the kinds.
    plan = sink.read_artifact("project-1", "elicitation_plan")
    catalog = sink.read_artifact("project-1", "persona_catalog")
    analysis = sink.read_artifact("project-1", "requirements_analysis")
    spec = sink.read_artifact("project-1", "requirement_specification")
    backlog = sink.read_artifact("project-1", "product_backlog")
    assert plan
    assert catalog
    assert analysis
    assert spec
    assert backlog

    # — the research stage: corpus, observations, evidence chains —
    corpus = sink.read_artifact("project-1", "research_corpus")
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
    assert [report["title"] for report in reports] == [
        "Specification check",
        "Specification check",
        "Verification report, iteration 1",
        "Verification report, iteration 2",
    ]

    # Every stored content is valid against its canonical schema + rules.
    value_lists = wf.value_lists()
    plan_values = {
        "elicitation_plan.topics": sink.plan_values("project-1", "topics"),
        "elicitation_plan.stakeholder_types": sink.plan_values("project-1", "stakeholder_types"),
    }
    for artifact in sink.artifacts:
        violations = domain_rules.validate_content(
            artifact["kind"], artifact["content"], value_lists=value_lists
        )
        assert violations == [], (artifact["kind"], violations)
    for entry in sink.items:
        violations = domain_rules.validate_content(
            entry["kind"],
            entry["content"],
            value_lists=value_lists,
            plan_values=plan_values,
        )
        assert violations == [], (entry["key"], violations)

    # The checkpoints took their default option: everything reviewed approved.
    assert analysis["review_status"] in {"approved"}
    assert spec["review_status"] == "approved"
    outcomes = final["checkpoint_outcomes"]
    assert {outcome["node"] for outcome in outcomes} == {
        "ask_personas",
        "checkpoint_personas",
        "ask_analysis",
        "checkpoint_analysis",
        "ask_spec",
        "checkpoint_spec",
    }
    assert all(outcome["option"] in {"", "approve", "accept", "ok"} for outcome in outcomes)

    # Directives: the rework round a checkpoint reject triggered was `rework`;
    # the auto-approve pass records none (§2.4), so this set is data-driven.
    kinds = {row["kind"] for row in directives.rows}
    assert kinds <= {"rework", "intent"}


def test_get_graph_topology_matches_definition() -> None:
    graph = build_re_graph()
    drawn = graph.get_graph()

    node_ids = (
        set(drawn["nodes"])
        if isinstance(drawn, dict)
        else {getattr(node, "id", node) for node in drawn.nodes}
    )
    assert len(node_ids) == 24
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
    # The definition's rows, error drains aside (backend-only, routing.py).
    definition_pairs = {(str(row["source"]), str(row["target"])) for row in wf.edges()}
    # Backend-only edges: every error drains to the end, and a walk that continues a run may
    # begin at any node (`start_at`).
    application_edges = {
        pair
        for pair in edges
        if not (pair[1] == "__end__" and pair not in definition_pairs)
        and not (pair[0] == "__start__" and pair not in definition_pairs)
    }
    assert application_edges == definition_pairs


@pytest.mark.parametrize(
    "case",
    sorted((role, int(entry["prompt_version"])) for role, entry in agent_roles().items()),
)
def test_every_prompt_loads_and_validates(case: tuple[str, int]) -> None:
    role, version = case
    prompt = prompt_loader.load_cached(PROMPTS_PACKAGE, role, version)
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


def test_research_gates_keep_the_truth_and_report_the_lie() -> None:
    """Every honesty gate refuses what the agent invented, and the run goes on with the rest.

    An invented document is never stored, and a retyped evidence quote is replaced by the words of
    the observation it cites. Neither stops the run: the step reports what it left out, so the
    reader sees it, and the documents that follow are built on what was real.
    """

    class InventedUrlsData(DemoData):
        @staticmethod
        def CorpusBuilderOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            answer = _corpus(system, user, call_number)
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
            answer = _personas(system, user, call_number)
            first = cast("list[dict[str, object]]", answer["personas"])[0]
            evidence = cast("list[dict[str, object]]", first["evidence"])[0]
            evidence["quote"] = str(evidence["quote"]) + " drifted"
            return answer

    cases = [
        (InventedUrlsData, "corpus_builder", "no search returned"),
        (AlteredEvidenceData, "persona_generator", "was retyped"),
    ]
    for dataset_class, role, needle in cases:
        sink = InMemoryArtifactSink()
        with patch.object(llm_factory, "make_demo_data", lambda _name, cls=dataset_class: cls()):
            reset_model_cache()
            final = build_re_graph().invoke(
                run_state(), config=fake_config(sink, InMemoryDirectiveSink())
            )
        reset_model_cache()
        assert final["status"] == "succeeded", (dataset_class.__name__, final.get("error"))
        notes = [note for note in sink.notes if note.get("agent_role") == role]
        assert any(needle in str(note["text"]) for note in notes), (dataset_class.__name__, notes)
        urls = [str(i["content"].get("url")) for i in sink.items if i["kind"] == "source_document"]
        assert "https://invented.test/doc" not in urls
        mined = {
            str(i["key"]): str(i["content"]["evidence"])
            for i in sink.items
            if i["kind"] == "stakeholder_observation"
        }
        for persona in (i for i in sink.items if i["kind"] == "persona"):
            for entry in persona["content"].get("evidence", []):
                assert entry["quote"] == mined[entry["observation"]], "evidence is the mined words"


def test_the_interviewer_is_told_that_the_limit_is_not_reached() -> None:
    """In words, not by an empty tag, which a real model read as a reached limit."""
    seen: list[str] = []

    class _Listens(DemoData):
        @staticmethod
        def InterviewerTurnOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            seen.append(user)
            return DemoData.InterviewerTurnOutput(system, user, call_number)

    with patch.object(llm_factory, "make_demo_data", lambda _name: _Listens()):
        reset_model_cache()
        build_re_graph().invoke(
            run_state(), config=fake_config(InMemoryArtifactSink(), InMemoryDirectiveSink())
        )
    reset_model_cache()

    assert "<limit_reached>\nno\n</limit_reached>" in seen[0]
    assert all("<limit_reached>\n\n" not in user for user in seen)


class _KeepsNothing(DemoData):
    @staticmethod
    def CorpusBuilderOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
        return {**_corpus(system, user, call_number), "sources": [], "report": "Nothing fits."}


def test_a_research_that_keeps_nothing_stops_there_and_says_why() -> None:
    """A real run read the pages the curation had turned down, and failed two steps later."""
    sink = InMemoryArtifactSink()
    with patch.object(llm_factory, "make_demo_data", lambda _name: _KeepsNothing()):
        reset_model_cache()
        final = build_re_graph().invoke(
            run_state(), config=fake_config(sink, InMemoryDirectiveSink())
        )
    reset_model_cache()

    assert final["status"] == "failed"
    assert "corpus_builder" in str(final["error"])
    assert "Nothing fits." in str(final["error"])
    assert not [item for item in sink.items if item["kind"] == "source_document"]


def test_a_research_that_keeps_nothing_searches_once_more() -> None:
    """A real run searched only where it found nothing to keep, and stopped there."""
    chosen_from: list[str] = []

    def search(*args: Any) -> list[dict[str, Any]]:
        found = demo_research_search(*args)
        if chosen_from:
            return found
        return [{**found[0], "url": "https://elsewhere.test/1"}]

    class _KeepsTheSecond(DemoData):
        @staticmethod
        def CorpusBuilderOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            chosen_from.append(user)
            if len(chosen_from) == 1:
                return _KeepsNothing.CorpusBuilderOutput(system, user, call_number)
            return _corpus(system, user, 1)

    sink = InMemoryArtifactSink()
    base = fake_config(sink, InMemoryDirectiveSink())
    config: RunnableConfig = {"configurable": {**base["configurable"], "research_search": search}}
    with patch.object(llm_factory, "make_demo_data", lambda _name: _KeepsTheSecond()):
        reset_model_cache()
        final = build_re_graph().invoke(run_state(), config=config)
    reset_model_cache()

    assert len(chosen_from) == 2
    assert "elsewhere.test" not in chosen_from[1], "a page that was judged is not judged again"
    assert final["status"] != "failed", final.get("error")
    assert [item for item in sink.items if item["kind"] == "source_document"]


def test_the_documents_of_the_user_are_read_when_the_research_keeps_nothing() -> None:
    sink = InMemoryArtifactSink()
    upload = {
        "title": "Mentoring inbox notes",
        "url": "upload://mentoring-inbox.md",
        "publisher": "upload",
        "year": "",
        "text": "Staff answer the same ten questions every term.",
    }
    base = fake_config(sink, InMemoryDirectiveSink())
    config: RunnableConfig = {
        "configurable": {**base["configurable"], "project_documents": lambda _id: [upload]}
    }
    with patch.object(llm_factory, "make_demo_data", lambda _name: _KeepsNothing()):
        reset_model_cache()
        build_re_graph().invoke(run_state(), config=config)
    reset_model_cache()

    urls = [i["content"]["url"] for i in sink.items if i["kind"] == "source_document"]
    assert urls == ["upload://mentoring-inbox.md"]


def test_an_upload_the_curation_left_out_is_still_read() -> None:
    web = NewSource(
        ref="SRC-001",
        title="A page",
        url="https://example.org/page",
        publisher="web",
        source_type="other",
        excerpt="words",
        relevance_reason="on the topic",
    )
    upload = {"title": "Notes", "url": "upload://notes.md", "text": "Staff answer by email."}

    sources = nodes._with_every_upload([web], [upload])

    assert [source.url for source in sources] == ["upload://notes.md", web.url]
    assert sources[0].text == "Staff answer by email."
    assert nodes._with_every_upload(sources, [upload]) == sources


def test_uploaded_documents_lead_the_corpus_and_ground_the_persona() -> None:
    """The upload half of the research corpus (docs/API.md §5): member
    documents render as `upload://` hits the curator keeps first, mining
    quotes their text verbatim, and the persona agent answers on the record
    the upload produced — origin `upload` stamped on the SRC item."""
    sink = InMemoryArtifactSink()
    directives = InMemoryDirectiveSink()
    upload_text = (
        "Parents report that 70% of mentoring questions repeat weekly. "
        "Staff answer the same ten questions every term."
    )

    def project_documents(project_id: str) -> list[dict[str, object]]:
        return [
            {
                "title": "Mentoring inbox notes",
                "url": "upload://mentoring-inbox.md",
                "publisher": "upload",
                "year": "",
                "text": upload_text,
            }
        ]

    base = fake_config(sink, directives)
    config: RunnableConfig = {
        "configurable": {
            **base["configurable"],
            "project_documents": project_documents,
            "pending_messages": [{"id": "m0", "content": DEMO_INTENT}],
        }
    }
    graph = build_re_graph()
    final = graph.invoke(run_state(), config=config)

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
    for kind in (
        "requirements_analysis",
        "requirement_specification",
        "product_backlog",
    ):
        assert sink.read_artifact("project-1", kind) is not None, kind
    assert [entry for entry in sink.items if entry["kind"] == "spec_requirement"]
    assert sink.read_artifact("project-1", "research_corpus") is not None
    reports = [a for a in sink.artifacts if a["kind"] == "validation_report"]
    assert [report["title"] for report in reports] == [
        "Specification check",
        "Verification report, iteration 1",
    ]
    assert reports[-1]["content"]["status"] == "pass"


def test_invoke_retries_a_degenerate_generation() -> None:
    """A bad structured output (the streamed repetition loop of the real
    gateway) retries fresh instead of failing the run (nodes._invoke)."""

    class Probe(BaseModel):
        answer: str

    class FlakyModel:
        calls = 0

        def with_structured_output(self, _schema: type) -> FlakyModel:
            return self

        def invoke(self, _messages: object, config: object = None) -> Probe:
            FlakyModel.calls += 1
            if FlakyModel.calls == 1:
                msg = "Invalid JSON: EOF while parsing an object"
                raise ValueError(msg)
            return Probe(answer="clean")

    with patch.object(nodes, "get_chat_model", lambda _role, _cfg: FlakyModel()):
        result = nodes._invoke(
            "planner",
            {"configurable": {}},
            Probe,
            {
                "output_language": "English",
                "intent": "test",
                "directive": "",
                "current_plan": "(none yet)",
                "task": "plan",
            },
        )
    assert result.answer == "clean"
    assert FlakyModel.calls == 2


def _finished_run(max_turns: int = 6) -> InMemoryArtifactSink:
    sink = InMemoryArtifactSink()
    final = build_re_graph().invoke(
        run_state(max_turns), config=fake_config(sink, InMemoryDirectiveSink())
    )
    assert final["status"] == "succeeded", final.get("error")
    return sink


def _item(sink: InMemoryArtifactSink, item_id: str) -> dict[str, object]:
    return next(entry for entry in sink.items if entry["item_id"] == item_id)


def test_the_evidence_of_a_requirement_quotes_its_message_word_for_word() -> None:
    sink = _finished_run()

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
    sink = _finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    message = next(entry for entry in sink.items if entry["kind"] == "interview_message")

    with pytest.raises(IntegrityError):
        sink.add_link(
            source_id=str(raw["item_id"]),
            target_id=str(message["item_id"]),
            link_type="derived_from",
            target_quote="words that nobody said",
        )


def test_an_interviewer_that_stops_before_asking_still_asks_the_opening_question() -> None:
    class SilentOpeningData(DemoData):
        @staticmethod
        def InterviewerTurnOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            if " interviewer:" in user:
                return _interviewer_turn(system, user, call_number)
            return {
                "question": "",
                "stop": True,
                "summary": "Nothing was asked.",
                "report": "I stopped before asking anything.",
                "top_findings": ["Nothing was asked."],
                "covered_by_last_answer": [],
            }

    sink = InMemoryArtifactSink()
    with patch.object(llm_factory, "make_demo_data", lambda _name: SilentOpeningData()):
        reset_model_cache()
        final = build_re_graph().invoke(
            run_state(), config=fake_config(sink, InMemoryDirectiveSink())
        )
    reset_model_cache()

    assert final["status"] == "succeeded", final.get("error")
    transcripts = [a for a in sink.artifacts if a["kind"] == "interview_transcript"]
    assert transcripts
    for transcript in transcripts:
        assert sink.read_items(str(transcript["artifact_id"])), transcript["title"]


def test_every_interviewed_persona_is_marked_as_interviewed() -> None:
    sink = _finished_run()

    statuses = [
        item["content"]["interview_status"] for item in sink.items if item["kind"] == "persona"
    ]

    assert statuses
    assert set(statuses) == {"completed"}


def test_evidence_that_names_a_question_is_linked_to_its_answer() -> None:
    sink = _finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    question, answer = [e for e in sink.items if e["kind"] == "interview_message"][-2:]
    known: nodes.Known = {
        str(entry["key"]): {
            "item_id": str(entry["item_id"]),
            "kind": "interview_message",
            "key": str(entry["key"]),
            "version": 1,
        }
        for entry in (question, answer)
    }
    words = str(cast("dict[str, Any]", answer["content"])["content"])
    before = len(sink.links)

    nodes._evidence_links(
        sink,
        str(raw["item_id"]),
        known,
        [
            EvidencedBy(message=str(question["key"]), target_quote=words),
            EvidencedBy(message=str(answer["key"]), target_quote=words),
        ],
    )

    added = sink.links[before:]
    assert [(link["target_id"], link["quote"]) for link in added] == [(answer["item_id"], words)]


def test_a_quote_that_is_not_in_the_item_keeps_the_link_without_it() -> None:
    """A quote that is not the words of the item it quotes is dropped and reported; the link stays,
    because it is the trace and the quote only narrows it. An analyzed requirement that quotes the
    interview instead of the raw requirement it is derived from is the case seen on real runs."""
    sink = _finished_run()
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
        str(other["key"]): {
            "item_id": str(other["item_id"]),
            "kind": "interview_message",
            "key": str(other["key"]),
            "version": 1,
        }
    }
    before = len(sink.links)
    notes_before = len(sink.notes)

    nodes._link_each(
        sink,
        str(raw["item_id"]),
        "evidenced_by",
        known,
        [MessageLink(message=str(other["key"]), target_quote="words that nobody said")],
    )

    assert len(sink.links) == before + 1, "the link is kept"
    assert sink.links[-1]["target_id"] == str(other["item_id"])
    assert sink.links[-1]["quote"] is None, "the quote that does not hold is not kept"
    assert "without its target quote" in str(sink.notes[notes_before:][-1]["text"])


def test_an_item_that_names_itself_as_replaced_stays() -> None:
    sink = _finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    before = len(sink.links)

    nodes._supersede_each(sink, {str(raw["key"]): raw}, str(raw["item_id"]), [str(raw["key"])])

    assert len(sink.links) == before


def test_a_link_to_an_unknown_key_is_left_out_and_reported() -> None:
    sink = _finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    before = len(sink.links)

    nodes._link_each(sink, str(raw["item_id"]), "evidenced_by", {}, ["PER-999#1"])

    assert len(sink.links) == before
    assert "no item has that key" in str(sink.notes[-1]["text"])


def test_a_link_of_an_item_to_itself_is_left_out() -> None:
    sink = _finished_run()
    raw = next(entry for entry in sink.items if entry["kind"] == "raw_requirement")
    before = len(sink.links)

    nodes._add_link(
        sink,
        source_id=str(raw["item_id"]),
        target_id=str(raw["item_id"]),
        link_type="derived_from",
    )

    assert len(sink.links) == before


def test_every_agent_step_reports_to_the_user_except_the_persona_answers() -> None:
    sink = _finished_run()

    roles = [report["agent_role"] for report in sink.reports]

    assert roles[:3] == ["intent_router", "planner", "corpus_builder"]
    assert roles.count("stakeholder_miner") == 1, "one report for the whole mining step"
    assert {"persona_generator", "analyst", "requirement_engineer", "backlog_manager"} <= set(roles)
    assert "validator" in roles
    assert roles.count("interviewer") == len(_transcripts(sink)), (
        "one report for each interview, when the interviewer stops"
    )
    assert "persona_agent" not in roles
    assert all(report["content"].strip() for report in sink.reports)
    mined = next(r for r in sink.reports if r["agent_role"] == "stakeholder_miner")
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
        return _plain(system, user, call_number)


def _state_asking_before_the_plan() -> REState:
    state = run_state()
    state["run_config"]["review_checkpoints"] = ["checkpoint_plan"]
    return state


def test_the_planner_asks_first_and_the_questions_never_become_a_part_of_the_plan() -> None:
    """The first round of a project, with the plan checkpoint on, ends with the questions: they
    wait in the brief of the checkpoint that asks them, and no plan is written yet."""
    sink = InMemoryArtifactSink()

    with patch.object(llm_factory, "make_demo_data", lambda _name: _AskingPlannerData()):
        reset_model_cache()
        update = nodes.planner_node(
            _state_asking_before_the_plan(), fake_config(sink, InMemoryDirectiveSink())
        )
    reset_model_cache()

    (question,) = update["review_briefs"]["checkpoint_plan"]["questions"]
    assert question["key"] == "login"
    assert "elicitation_plan" not in update, "no plan before the answers"
    assert sink.read_artifact("project-1", "elicitation_plan") is None
    assert routing.route_after_planner({**run_state(), **update}) == "checkpoint_plan"  # type: ignore[typeddict-item]


def test_after_the_answers_the_planner_writes_the_plan_from_them_and_asks_nothing_more() -> None:
    _AskingPlannerData.seen_by_the_plan.clear()
    state = _state_asking_before_the_plan()
    state["initial_intent"] += "\n\nClarifications from the user:\n- How do students sign in?: own"
    state["checkpoint_outcomes"] = [
        {"node": "checkpoint_plan", "option": "", "feedback": "", "automatic": False}
    ]
    state["review_briefs"] = {
        "checkpoint_plan": {"questions": [{"key": "login", "kind": "free_text", "prompt": "?"}]}
    }
    sink = InMemoryArtifactSink()

    with patch.object(llm_factory, "make_demo_data", lambda _name: _AskingPlannerData()):
        reset_model_cache()
        update = nodes.planner_node(state, fake_config(sink, InMemoryDirectiveSink()))
    reset_model_cache()

    assert "elicitation_plan" in update
    assert update["review_briefs"]["checkpoint_plan"] == {"questions": []}
    assert "How do students sign in?: own" in _AskingPlannerData.seen_by_the_plan[0]
    plan = sink.read_artifact("project-1", "elicitation_plan")
    assert plan is not None
    assert "questions" not in plan["content"], "the questions are asked, not documented"
    assert routing.route_after_planner({**state, **update}) == "corpus_builder"  # type: ignore[typeddict-item]


def test_a_plan_that_has_no_question_clears_the_brief_of_the_round_before() -> None:
    """A planning round that asks nothing must not leave the questions of the round before
    waiting in the brief, or a later plan would re-ask what the user already settled."""
    state = run_state()
    state["review_briefs"] = {
        "checkpoint_plan": {
            "questions": [{"key": "stale", "kind": "free_text", "prompt": "An old question?"}]
        }
    }

    update = nodes.planner_node(state, fake_config(InMemoryArtifactSink(), InMemoryDirectiveSink()))

    assert update["review_briefs"]["checkpoint_plan"] == {"questions": []}


def test_a_report_refers_to_what_its_step_wrote() -> None:
    sink = _finished_run()

    by_role = {report["agent_role"]: report for report in sink.reports}

    planner = by_role["planner"]
    assert len(planner["artifact_ids"]) == 1
    assert planner["item_ids"] == []
    analyst = by_role["analyst"]
    written = {str(_item(sink, item_id)["kind"]) for item_id in analyst["item_ids"]}
    assert {"raw_requirement", "analyzed_requirement"} <= written
    backlog = by_role["backlog_manager"]
    assert {str(_item(sink, item_id)["kind"]) for item_id in backlog["item_ids"]} == {
        "backlog_item"
    }


def _transcripts(sink: InMemoryArtifactSink) -> list[dict[str, object]]:
    return [entry for entry in sink.artifacts if entry["kind"] == "interview_transcript"]


def test_a_transcript_gets_a_sentence_about_what_the_persona_said() -> None:
    sink = _finished_run()

    transcripts = _transcripts(sink)

    assert len(transcripts) == 3
    for transcript in transcripts:
        content = transcript["content"]
        assert content["status"] == "completed"  # type: ignore[index]
        assert content["stop_reason"] == "interviewer_stopped"  # type: ignore[index]
        assert 0 < len(str(transcript["summary"])) <= 160


def test_an_interview_that_reaches_the_turn_limit_is_closed_and_summed_up_too() -> None:
    sink = _finished_run(max_turns=3)

    transcripts = _transcripts(sink)

    assert len(transcripts) == 3
    for transcript in transcripts:
        content = transcript["content"]
        assert content["status"] == "completed"  # type: ignore[index]
        assert content["stop_reason"] == "max_turns"  # type: ignore[index]
        assert content["turn_count"] == 3  # type: ignore[index]
        assert transcript["summary"]


def test_a_rework_directive_refers_to_its_issues_and_the_personas_to_interview_again() -> None:
    sink = _finished_run()
    analysis = sink.read_artifact("project-1", "requirements_analysis")
    assert analysis is not None
    conflicts = [
        dict(entry)
        for entry in sink.read_items(analysis["artifact_id"])
        if entry["kind"] == "conflict"
    ]
    assert conflicts, "the scripted analysis records a conflict between personas"

    items = nodes._rework_items(sink, run_state(), conflicts)

    about = [item for item in items if item["role"] == "about"]
    addressed = [item for item in items if item["role"] == "addressed_to"]
    assert {item["item_id"] for item in about} == {str(c["item_id"]) for c in conflicts}
    assert addressed, "the personas on each side of the conflict are interviewed again"
    persona_kinds = {_item(sink, item["item_id"])["kind"] for item in addressed}
    assert persona_kinds == {"persona"}
    assert len({item["item_id"] for item in addressed}) == len(addressed)


def _messages(sink: InMemoryArtifactSink, speaker_is_interviewer: bool) -> list[dict[str, object]]:
    return [
        entry["content"]
        for entry in sink.items
        if entry["kind"] == "interview_message"
        and (entry["content"]["speaker"] == "interviewer") == speaker_is_interviewer
    ]


def test_the_interviewer_tells_what_kind_of_question_it_asks_and_what_it_digs_into() -> None:
    sink = _finished_run()

    questions = _messages(sink, speaker_is_interviewer=True)

    kinds = [str(question["message_kind"]) for question in questions]
    assert kinds[:3] == ["opening", "follow_up", "new_topic"]
    follow_up = next(question for question in questions if question["message_kind"] == "follow_up")
    assert str(follow_up["follows_up_on"]).startswith("PER-001#")
    assert all(question["covers"] == [] for question in questions)


def test_the_interviewer_judges_what_each_answer_gave_and_the_persona_never_sees_it() -> None:
    sink = _finished_run()

    answers = _messages(sink, speaker_is_interviewer=False)

    assert all(answer["message_kind"] == "answer" for answer in answers)
    assert any(answer["covers"] for answer in answers), "an answer was judged to give data"
    first = next(entry for entry in sink.items if entry["kind"] == "interview_message")
    lines = transcript_lines("PER-001", [cast("Any", first)])
    assert all("covers" not in line for line in lines)


def test_a_closed_transcript_says_what_was_covered_and_what_stood_out() -> None:
    sink = _finished_run()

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
            return _interviewer_turn(system, user, call_number)

    state = run_state()
    with patch.object(llm_factory, "make_demo_data", lambda _name: RecordingData()):
        reset_model_cache()
        build_re_graph().invoke(
            state, config=fake_config(InMemoryArtifactSink(), InMemoryDirectiveSink())
        )
    reset_model_cache()

    budget = nodes._run_config(state).parameters.max_turns
    assert seen
    assert all(f"<max_turns>\n{budget}\n</max_turns>" in user for user in seen)
    assert "<limit_reached>\nno\n" in seen[0]


def test_the_interviewer_is_given_what_is_still_to_collect() -> None:
    items = ["how often", "what it costs"]
    message: Any = {"content": {"speaker": "PER-001", "covers": ["how often"]}, "key": "PER-001#2"}
    messages = [message]

    lines = nodes.coverage_lines(items, messages)

    assert lines == "- [x] how often\n- [ ] what it costs"
    assert nodes.coverage_lines([], messages).startswith("(the plan lists no data")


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


def _router_config(message: str) -> RunnableConfig:
    config = fake_config(InMemoryArtifactSink(), InMemoryDirectiveSink())
    config["configurable"]["pending_messages"] = [{"id": "m1", "content": message}]
    return config


def _router_state(*, asks_on: bool) -> REState:
    """A project that holds every document, so that any step can read what it needs."""
    state = run_state()
    state["first_run"] = False
    state["run_config"]["review_checkpoints"] = ["ask_message"] if asks_on else []
    ref = [{"item_id": "i1", "key": "K-1", "version": 1}]
    for name in (
        "personas",
        "interview_transcripts",
        "analyzed_requirements",
        "requirement_specification",
    ):
        state[name] = ref  # type: ignore[typeddict-item]
    return state


def test_the_router_asks_when_the_message_is_too_unclear_and_comes_back_with_the_answers() -> None:
    with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
        reset_model_cache()
        update = nodes.intent_router_node(
            _router_state(asks_on=True), _router_config("Change the limit")
        )
    reset_model_cache()

    brief = update["review_briefs"]["ask_message"]
    assert [question["key"] for question in brief["questions"]] == ["limit"]
    assert brief["message"].endswith("Change the limit")
    assert update["routed_target"] == "ask_message"
    assert "rework_directives" not in update, "no directive before the message is understood"
    assert routing.route_after_intent_router({**run_state(), **update}) == "ask_message"  # type: ignore[typeddict-item]
    assert routing.next_after_checkpoint("ask_message", run_state()) == "intent_router"


def test_the_router_reads_the_message_with_the_answers_and_does_not_ask_twice() -> None:
    state = _router_state(asks_on=True)
    state["review_briefs"] = {
        "ask_message": {
            "questions": [],
            "message": "1. Change the limit",
            "answered_message": (
                "1. Change the limit\n\nClarifications from the user:\n- Which: length"
            ),
        }
    }

    with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
        reset_model_cache()
        config = fake_config(InMemoryArtifactSink(), InMemoryDirectiveSink())
        update = nodes.intent_router_node(state, config)
    reset_model_cache()

    assert update["routed_target"] == "requirement_engineer"
    assert update["review_briefs"]["ask_message"] == {}, "the next message starts clean"
    assert update["rework_directives"]


def test_the_directive_of_the_first_message_is_not_a_rework_instruction() -> None:
    state = run_state()
    state["first_run"] = True

    update = nodes.intent_router_node(state, _router_config(DEMO_INTENT))

    assert update["routed_target"] == "planner"
    assert "rework_directives" not in update, "the steps after the plan would read it as rework"


def test_a_router_whose_ask_is_off_acts_on_its_best_guess() -> None:
    with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
        reset_model_cache()
        update = nodes.intent_router_node(_router_state(asks_on=False), _router_config("Change it"))
    reset_model_cache()

    assert update["routed_target"] == "requirement_engineer"


def test_a_later_planning_round_reads_what_the_user_asked_to_change_and_the_plan_that_exists() -> (
    None
):
    seen: list[str] = []

    class RecordingPlannerData(DemoData):
        @staticmethod
        def PlannerOutput(system: str, user: str, call_number: int) -> dict[str, object]:  # noqa: N802 - schema name
            seen.append(user)
            return _plain(system, user, call_number)

    sink = InMemoryArtifactSink()
    directives = InMemoryDirectiveSink()
    config = fake_config(sink, directives)

    with patch.object(llm_factory, "make_demo_data", lambda _name: RecordingPlannerData()):
        reset_model_cache()
        nodes.planner_node(run_state(), config)
        later = run_state()
        later["first_run"] = False
        later["rework_directives"] = [
            directives.create_directive(
                "run-1",
                "intent",
                target_node="planner",
                iteration=0,
                instruction="Include the faculty among the stakeholders.",
                items=[],
            )
        ]
        nodes.planner_node(later, config)
    reset_model_cache()

    assert "(none yet)" in seen[0]
    assert "Include the faculty among the stakeholders." in seen[1]
    assert "(none yet)" not in seen[1], "the plan that exists is given to the planner"
    assert '"objectives"' in seen[1]


def test_a_step_that_has_nothing_to_read_sends_the_message_to_the_step_that_makes_it() -> None:
    """The router chooses the step; the server only moves the choice back to the earliest step
    whose input is missing, so that a new project, which holds nothing, always starts at the
    planner, and the router needs no rule about first messages."""

    def routed(
        state: REState, *, asks_on: bool = True
    ) -> tuple[dict[str, Any], InMemoryDirectiveSink]:
        state["run_config"]["review_checkpoints"] = ["ask_message"] if asks_on else []
        directives = InMemoryDirectiveSink()
        config = fake_config(InMemoryArtifactSink(), directives)
        with patch.object(llm_factory, "make_demo_data", lambda _name: _UnclearMessageData()):
            reset_model_cache()
            update = nodes.intent_router_node(state, config)
        reset_model_cache()
        return update, directives

    # The model wants the requirement engineer, and a new project holds no document at all.
    update, directives = routed(run_state())
    assert update["routed_target"] == "planner"
    assert [row["target_node"] for row in directives.rows] == ["planner"]
    assert not update["review_briefs"]["ask_message"], "the planner asks its own questions"
    assert routing.route_start(run_state()) == "intent_router"

    # Interviews are held but nothing was analyzed: the analyst comes first.
    held = run_state()
    for name in ("personas", "interview_transcripts"):
        held[name] = [{"item_id": "i1", "key": "K-1", "version": 1}]  # type: ignore[typeddict-item]
    update, _ = routed(held, asks_on=False)
    assert update["routed_target"] == "analyst"


def test_the_router_reads_what_the_project_holds_one_line_for_each_stage_of_the_work() -> None:
    sink = InMemoryArtifactSink()
    fresh = nodes._project_overview(run_state(), sink)

    assert "interview plan: none yet" in fresh
    assert "personas: none yet" in fresh

    state = _router_state(asks_on=False)
    state["current_stage"] = "analysis_review"
    overview = nodes._project_overview(state, sink)

    assert "personas: 1" in overview
    assert "specification requirements: 1" in overview
    assert "the run was last at: analysis_review" in overview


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
            "kind": "interview_message",
            "key": "MSG-002",
            "version": self.reads,
            "review_status": "draft",
            "content": {"speaker": "Minh", "text": "I book on my phone."},
            "links": [],
        }

    def update_item_content(
        self,
        item_id: str,
        content: dict[str, Any],
        *,
        reason: str,
        by_user: bool,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        self.writes += 1
        if self.writes <= self.stale_writes:
            raise StaleItemError("MSG-002 is at version 9, not 2")
        return {"item_id": item_id, "key": "MSG-002", "version": 10}


def _answer_messages() -> list[ItemRecord]:
    return [
        {
            "item_id": "a1",
            "kind": "interview_message",
            "key": "MSG-002",
            "version": 1,
            "review_status": "draft",
            "content": {"speaker": "Minh", "text": "I book on my phone."},
            "links": [],
        }
    ]


def test_a_write_that_loses_a_race_is_tried_again_on_a_fresh_read() -> None:
    sink = _AnswerThatKeepsMoving(stale_writes=1)

    nodes._record_what_the_last_answer_gave(
        cast("ArtifactSink", sink),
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
        nodes._record_what_the_last_answer_gave(
            cast("ArtifactSink", sink),
            _answer_messages(),
            InterviewerTurnOutput(
                question="What else?",
                question_kind="follow_up",
                covered_by_last_answer=["phone"],
            ),
        )

    assert raised.value.code == "item_conflict"
    assert (sink.reads, sink.writes) == (nodes.ITEM_WRITE_ATTEMPTS, nodes.ITEM_WRITE_ATTEMPTS)


def _spec_item(key: str, *, kind: str, criteria: list[str], fit: str | None) -> ItemRecord:
    return {
        "item_id": f"item-{key}",
        "kind": "spec_requirement",
        "key": key,
        "version": 1,
        "review_status": "approved",
        "content": {
            "title": f"{key} title",
            "type": kind,
            "acceptance_criteria": criteria,
            "fit_criterion": fit,
        },
        "links": [],
    }


def test_a_requirement_that_says_nothing_a_tester_can_check_is_an_issue() -> None:
    bare = _spec_item("REQ-004", kind="non_functional", criteria=[], fit=None)
    sound = _spec_item(
        "REQ-006", kind="non_functional", criteria=["Loads in 2 s"], fit="2 s at P95"
    )

    issues = nodes.untestable_issues([bare, sound])

    assert len(issues) == 1
    assert issues[0].ref == "check001"
    assert "REQ-004" in issues[0].description
    assert "no acceptance criterion" in issues[0].description
    assert "no fit criterion" in issues[0].description


def test_a_functional_requirement_only_needs_one_criterion() -> None:
    functional = _spec_item("REQ-001", kind="functional", criteria=["Returns the mentor"], fit=None)

    assert nodes.untestable_issues([functional]) == []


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
        by_user: bool,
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
        "content": {
            "title": "How long a session lasts",
            "status": "open",
            "resolution": None,
        },
        "links": [],
    }
    sink = _RecordingSink(question)

    nodes._close_resolved(
        cast("ArtifactSink", sink),
        [cast("ItemRecord", question)],
        [ResolutionDraft(ambiguity="AMB-001", resolution="A session lasts 30 minutes.")],
    )

    assert len(sink.closed) == 1
    item_id, content = sink.closed[0]
    assert item_id == "amb"
    assert content["status"] == "resolved"
    assert content["resolution"] == "A session lasts 30 minutes."
    assert content["title"] == "How long a session lasts"  # the rest of the item is kept


def test_a_question_that_is_not_open_is_left_alone() -> None:
    settled = {
        "item_id": "amb",
        "kind": "ambiguity_issue",
        "key": "AMB-002",
        "version": 1,
        "review_status": "approved",
        "content": {
            "title": "Who verifies a mentor",
            "status": "resolved",
            "resolution": "An admin.",
        },
        "links": [],
    }
    sink = _RecordingSink(settled)

    nodes._close_resolved(
        cast("ArtifactSink", sink),
        [cast("ItemRecord", settled)],
        [ResolutionDraft(ambiguity="AMB-002", resolution="An administrator.")],
    )

    assert sink.closed == []


class _ItemSink:
    """The two writes a draft makes, recorded, and nothing else."""

    def __init__(self) -> None:
        self.added: list[tuple[str, str, dict[str, Any], str | None]] = []
        self.updated: list[tuple[str, dict[str, Any], int | None, str]] = []

    def add_item(  # noqa: PLR0913 - the signature of the sink it stands in for
        self,
        artifact_id: str,
        kind: str,
        content: dict[str, Any],
        *,
        ref: str | None = None,
        subject_id: str | None = None,
        parent_id: str | None = None,
    ) -> dict[str, Any]:
        self.added.append((artifact_id, kind, content, ref))
        return {"item_id": "new", "kind": kind, "key": "REQ-999", "version": 1}

    def update_item_content(
        self,
        item_id: str,
        content: dict[str, Any],
        *,
        reason: str,
        by_user: bool,
        expected_version: int | None = None,
    ) -> dict[str, Any]:
        self.updated.append((item_id, content, expected_version, reason))
        return {"item_id": item_id, "kind": "spec_requirement", "key": "REQ-001", "version": 5}


def test_a_draft_that_names_an_existing_item_changes_it_instead_of_copying_it() -> None:
    existing = {"item_id": "i-1", "kind": "spec_requirement", "key": "REQ-001", "version": 4}
    sink = _ItemSink()

    item = nodes.write_or_update(
        cast("ArtifactSink", sink),
        "art-1",
        "spec_requirement",
        {"title": "Search mentors"},
        ref="REQ-001",
        current={"REQ-001": existing},
    )

    assert sink.added == []
    assert sink.updated == [("i-1", {"title": "Search mentors"}, 4, "rework")]
    assert item["item_id"] == "i-1"


def test_a_draft_with_a_ref_of_its_own_is_a_new_item() -> None:
    existing = {"item_id": "i-1", "kind": "spec_requirement", "key": "REQ-001", "version": 4}
    sink = _ItemSink()

    item = nodes.write_or_update(
        cast("ArtifactSink", sink),
        "art-1",
        "spec_requirement",
        {"title": "Keep questions private"},
        ref="REQ-007",
        current={"REQ-001": existing},
    )

    assert sink.updated == []
    assert sink.added == [
        ("art-1", "spec_requirement", {"title": "Keep questions private"}, "REQ-007")
    ]
    assert item["key"] == "REQ-999"


def _existing(key: str, title: str) -> dict[str, Any]:
    return {
        "item_id": f"i-{key}",
        "kind": "spec_requirement",
        "key": key,
        "version": 3,
        "content": {"title": title},
    }


def test_a_draft_with_the_title_of_an_item_changes_that_item() -> None:
    """A rework that writes the same requirement again under its own ref copies nothing."""
    sink = _ItemSink()

    item = nodes.write_or_update(
        cast("ArtifactSink", sink),
        "art-1",
        "spec_requirement",
        {"title": " search   mentors "},
        ref="REQ-1",
        current={"REQ-001": _existing("REQ-001", "Search mentors")},
    )

    assert sink.added == []
    assert sink.updated == [("i-REQ-001", {"title": " search   mentors "}, 3, "rework")]
    assert item["item_id"] == "i-REQ-001"


def test_a_draft_that_replaces_the_item_with_its_title_is_a_new_item() -> None:
    """Saying it replaces an item keeps the history: the old row is superseded, not overwritten."""
    sink = _ItemSink()

    item = nodes.write_or_update(
        cast("ArtifactSink", sink),
        "art-1",
        "spec_requirement",
        {"title": "Search speed"},
        ref="REQ-6",
        current={"REQ-004": _existing("REQ-004", "Search speed")},
        supersedes=["REQ-004"],
    )

    assert sink.updated == []
    assert sink.added == [("art-1", "spec_requirement", {"title": "Search speed"}, "REQ-6")]
    assert item["key"] == "REQ-999"


class _ReportSink:
    """The report the validator wrote, as the rework reads it back."""

    def __init__(self, items: list[dict[str, Any]]) -> None:
        self.items = items

    def read_items(self, artifact_id: str) -> list[dict[str, Any]]:
        return self.items


def _issue(key: str, status: str, title: str) -> dict[str, Any]:
    return {
        "item_id": f"i-{key}",
        "kind": "validation_issue",
        "key": key,
        "version": 1,
        "review_status": "open",
        "content": {
            "status": status,
            "category": "specification",
            "title": title,
            "description": "Write the criterion a tester can run.",
        },
        "links": [],
    }


def test_the_rework_is_told_what_the_last_validation_found() -> None:
    sink = _ReportSink(
        [
            _issue("VAL-001", "open", "REQ-004 cannot be tested"),
            _issue("VAL-002", "resolved", "Done"),
        ]
    )

    text = nodes.validation_directive(
        cast("ArtifactSink", sink),
        {"validation_report": {"artifact_id": "report-1"}},
    )

    assert "REQ-004 cannot be tested" in text
    assert "specification" in text
    assert "Done" not in text


def test_a_pass_without_a_validation_report_is_told_nothing() -> None:
    sink = _ReportSink([])

    assert nodes.validation_directive(cast("ArtifactSink", sink), {"validation_report": None}) == ""


def test_a_source_keeps_the_whole_page_although_the_curation_reads_a_preview() -> None:
    """The curation step reads the first part of every hit, so that many pages fit one prompt; the
    source it keeps holds the whole text of the page, taken from the hit and not from what the
    model copied, so that the miner can quote any sentence of it."""
    sink = InMemoryArtifactSink()
    long_text = "Parents report that 70% of mentoring questions repeat weekly. " + (
        "Staff answer the same ten questions every term, and students wait days. " * 60
    )
    assert len(long_text) > nodes.CURATION_PREVIEW_CHARS

    def project_documents(project_id: str) -> list[dict[str, object]]:
        return [
            {
                "title": "Mentoring inbox notes",
                "url": "upload://mentoring-inbox.md",
                "publisher": "upload",
                "year": "",
                "text": long_text,
            }
        ]

    base = fake_config(sink, InMemoryDirectiveSink())
    config: RunnableConfig = {
        "configurable": {
            **base["configurable"],
            "project_documents": project_documents,
            "pending_messages": [{"id": "m0", "content": DEMO_INTENT}],
        }
    }
    build_re_graph().invoke(run_state(), config=config)

    upload = next(
        entry
        for entry in sink.items
        if entry["kind"] == "source_document"
        and entry["content"]["url"] == "upload://mentoring-inbox.md"
    )
    assert upload["content"]["text"] == long_text


def test_an_interviewer_that_stops_after_one_answer_is_asked_on() -> None:
    """A stop before the shortest interview, while the plan still lacks data, is refused once with
    what is missing; the interview goes on (seen on real runs: one question, then a stop)."""
    from support.fake_data import _interviewer_turn  # noqa: PLC0415

    told: list[str] = []

    class HastyInterviewerData(DemoData):
        @staticmethod
        def InterviewerTurnOutput(system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            answers = re.findall(r"^(\S+#\d+) persona:", user, flags=re.MULTILINE)
            if "Do not stop yet" in user:
                told.append(user)
                return _interviewer_turn(system, user, call_number)
            if len(answers) == 1:
                return {
                    "question": "",
                    "stop": True,
                    "summary": "A student.",
                    "report": "Done.",
                    "covered_by_last_answer": [],
                    "top_findings": ["x"],
                    "follow_ups": [],
                }
            return _interviewer_turn(system, user, call_number)

    sink = InMemoryArtifactSink()
    with patch.object(llm_factory, "make_demo_data", lambda _name: HastyInterviewerData()):
        reset_model_cache()
        final = build_re_graph().invoke(
            run_state(), config=fake_config(sink, InMemoryDirectiveSink())
        )
    reset_model_cache()

    assert final["status"] == "succeeded", final.get("error")
    assert told, "the early stop was refused with what the plan lacks"
    answers = [
        item
        for item in sink.items
        if item["kind"] == "interview_message" and item["content"]["speaker"] != "interviewer"
    ]
    assert len(answers) > 1


def test_a_message_about_the_interviewees_goes_to_the_persona_generator() -> None:
    held = run_state()
    observation = {"item_id": "o1", "kind": "stakeholder_observation", "key": "OBS-1", "version": 1}
    held["observations"] = [observation]  # type: ignore[list-item]
    assert nodes._reachable_target("persona_generator", held) == "persona_generator"
    assert nodes._reachable_target("persona_generator", run_state()) == "planner"
    routed = cast("REState", {**held, "routed_target": "persona_generator", "status": "running"})
    assert routing.route_after_intent_router(routed) == "persona_generator"


def test_an_item_that_names_itself_is_not_linked_to_itself() -> None:
    """A rework draft that keeps the key of the requirement it says it replaces is written as a
    new version of it; neither `supersedes` nor another link may then point back at itself (seen
    on a real run as `no self link`, which stopped it)."""
    sink = _finished_run()
    spec = next(entry for entry in sink.items if entry["kind"] == "spec_requirement")
    me = {
        str(spec["key"]): {
            "item_id": str(spec["item_id"]),
            "kind": "spec_requirement",
            "key": str(spec["key"]),
            "version": 1,
        }
    }
    before = len(sink.links)

    nodes._supersede_each(sink, me, str(spec["item_id"]), [str(spec["key"])])
    nodes._link_each(sink, str(spec["item_id"]), "depends_on", me, [str(spec["key"])])

    assert len(sink.links) == before
    assert _item(sink, str(spec["item_id"]))["review_status"] != "superseded"


def test_a_long_interview_is_shown_under_the_keys_it_is_stored_with() -> None:
    """Twelve messages render in their order, each under its own key: a model that cites the line
    `PER-001#7` names the seventh message (seen on a real run: the text order put `#10` before
    `#2`, the lines were renumbered from one, and every cited quote missed its message)."""
    items = [
        cast(
            "Any",
            {
                "key": f"PER-001#{number}",
                "content": {
                    "speaker": "interviewer" if number % 2 else "PER-001",
                    "content": f"message {number}",
                },
            },
        )
        for number in range(12, 0, -1)
    ]

    lines = transcript_lines("PER-001", items)
    tail = transcript_lines("PER-001", items[:4])

    assert lines[6] == "PER-001#7 interviewer: message 7"
    assert lines[9] == "PER-001#10 persona: message 10"
    assert tail[0] == "PER-001#9 interviewer: message 9", "a tail keeps the keys of its messages"


def test_the_corpus_is_chosen_from_documents_that_hold_a_text() -> None:
    sink = InMemoryArtifactSink()
    full = [{"url": f"https://f.test/{n}", "text": "y" * 600} for n in range(3)]
    thin = [{"url": f"https://t.test/{n}", "text": "a snippet"} for n in range(4)]

    kept = nodes._readable_first(sink, [*thin, *full], wanted=3)
    too_few = nodes._readable_first(sink, [*thin, *full[:1]], wanted=3)

    assert kept == full
    assert "held only a snippet" in str(sink.notes[-1]["text"])
    assert len(too_few) == 5, "a thin search still gives a corpus"


def test_the_loops_leave_the_steps_that_the_rest_of_the_run_needs() -> None:
    """A run that cannot finish another round within its step limit ends the round it is in, so it
    ends with a verdict instead of failing at the limit (seen on a real run: `step_limit_exceeded`
    on the way to the second validation)."""

    def config_with(left: int) -> dict[str, Any]:
        return {"configurable": {"steps_left": lambda: left}}

    state = run_state()
    state["personas"] = [{"item_id": f"p{n}", "key": f"PER-{n}", "version": 1} for n in range(4)]  # type: ignore[typeddict-item]
    state["active_persona_index"] = 0

    for needed in (nodes.SPEC_REPAIR_STEPS, nodes.BACKLOG_REPAIR_STEPS):
        assert nodes._room_for(config_with(needed), needed)
        assert not nodes._room_for(config_with(needed - 1), needed)
        assert nodes._room_for({}, needed), "a run outside the API has no step limit to keep"
    # Three personas are still to come: each keeps a turn, and the analysis and one round follow.
    needed = nodes.AFTER_INTERVIEW_STEPS + 2 * 3 + 2
    assert not nodes._interview_budget_spent(state, config_with(needed))
    assert nodes._interview_budget_spent(state, config_with(needed - 1))


def test_a_rework_after_validation_is_told_what_blocks_first_and_the_remarks_after() -> None:
    """Run Q11: a remark of low severity was only counted, the rework left it, and the next
    validation judged it high with no round left. The remarks are listed, after what blocks."""
    sink = InMemoryArtifactSink()
    report = sink.create_artifact(
        "p1",
        "validation_report",
        title="Validation report",
        content={"iteration": 1, "status": "fail", "checks": []},
    )
    for severity, title in (("low", "Remark one"), ("high", "Blocker"), ("low", "Remark two")):
        sink.add_item(
            report["artifact_id"],
            "validation_issue",
            {
                "title": title,
                "category": "specification",
                "severity": severity,
                "description": f"{title} described.",
                "suggestion": "Fix it.",
                "status": "open",
            },
            ref=title,
        )

    directive = nodes.validation_directive(sink, {"validation_report": report})

    assert directive.index("Blocker") < directive.index("Remarks of low severity")
    assert directive.index("Remarks of low severity") < directive.index("Remark one")
    assert "Remark two" in directive


def test_an_agent_that_asks_is_told_what_was_decided_at_other_points(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A real run asked again how deposits are taken, answered when the plan was reviewed: the
    analyst read the decisions of its own review only."""
    said = "- How are deposits taken? The app only records them"
    state = run_state()
    state["checkpoint_outcomes"] = [
        {
            "node": "checkpoint_plan",
            "option": "",
            "feedback": f"Plan it again.\n\n{review.ANSWERS_HEADING}\n{said}",
            "automatic": False,
        }
    ]
    directives_read: dict[str, list[str]] = {}
    invoke = nodes._invoke

    def spy(*args: Any, **kwargs: Any) -> Any:
        role, variables = args[0], args[3]
        directives_read.setdefault(role, []).append(str(variables.get("directive", "")))
        return invoke(*args, **kwargs)

    monkeypatch.setattr(nodes, "_invoke", spy)

    build_re_graph().invoke(
        state, config=fake_config(InMemoryArtifactSink(), InMemoryDirectiveSink())
    )

    for role in ("persona_generator", "analyst", "requirement_engineer"):
        assert directives_read[role], role
        assert all(directive.count(said) == 1 for directive in directives_read[role]), role
        assert not any("Plan it again." in directive for directive in directives_read[role]), role
