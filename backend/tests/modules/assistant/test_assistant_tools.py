"""The reads of the assistant, one by one: what each one says about a small seeded project."""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from tempfile import gettempdir
from typing import TYPE_CHECKING
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.accounts.infrastructure.tables import UserRow
from khoailanggraph.modules.artifacts.domain.content.registry import all_kinds, schema_dict
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.modules.assistant.adapters import AssistantSettings
from khoailanggraph.modules.assistant.infrastructure.tools import ToolContext, run_tool
from khoailanggraph.modules.assistant.infrastructure.tools.guide import task_pages
from khoailanggraph.modules.assistant.infrastructure.tools.vocabulary import normal, vocabulary
from khoailanggraph.modules.documents.infrastructure.tables import UploadedDocumentRow
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.projects.infrastructure.tables import ProjectRow
from khoailanggraph.modules.runs.infrastructure.tables import InterruptRow, RunRow, RunStepRow
from khoailanggraph.modules.usage import CostEntry, CostSource, UsageTotals
from khoailanggraph.modules.usage.adapters import cost_ledger
from khoailanggraph.modules.workflow import RunConfig, RunParameters, StepStatus
from khoailanggraph.modules.workflow.definition.catalogs import guide_page
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.time.system_clock import utcnow
from support.api_helpers import REGISTER
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.modules.projects import ProjectSnapshot

TEST_DB = Path(gettempdir()) / "khoailang-white-box-tools.db"


@pytest.fixture
async def app() -> AsyncIterator[FastAPI]:
    TEST_DB.unlink(missing_ok=True)
    settings = make_settings(
        database_url=f"sqlite+aiosqlite:///{TEST_DB}",
    )
    try:
        async with open_app(settings) as application:
            yield application
    finally:
        TEST_DB.unlink(missing_ok=True)


@pytest.fixture
async def seeded(
    app: FastAPI,
) -> AsyncIterator[tuple[AsyncSession, ProjectSnapshot, UserRow]]:
    """A project of a user with a specification, one open issue and a finished run."""
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as client:
        await client.post("/auth/register", json=REGISTER)
        await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
        project_id = (await client.post("/projects", json={"name": "Mentors"})).json()["id"]
        thread_id = (await client.post(f"/projects/{project_id}/threads")).json()["id"]

    factory: async_sessionmaker[AsyncSession] = container_of(app).session_factory()
    async with factory() as session:
        project = await projects_facade(session).project_of_any_owner(ProjectId(UUID(project_id)))
        assert project is not None
        assert project is not None
        user = await session.get(UserRow, project.owner_id)
        assert user is not None
        spec = ArtifactRow(
            project_id=project.id,
            kind="requirement_specification",
            title="Requirement specification",
            version=3,
            review_status="draft",
            content_json=b"{}",
        )
        issues = ArtifactRow(
            project_id=project.id,
            kind="validation_report",
            title="Validation report, iteration 2",
            version=2,
            review_status="draft",
            content_json=json.dumps({"iteration": 2, "status": "fail"}).encode("utf-8"),
        )
        session.add_all([spec, issues])
        await session.flush()
        session.add_all(
            [
                ArtifactItemRow(
                    artifact_id=spec.id,
                    project_id=project.id,
                    kind="spec_requirement",
                    key="REQ-003",
                    content_json=json.dumps(
                        {
                            "title": "Show when a rating was last reviewed",
                            "statement": "Each rating shows the review round it came from.",
                            "priority": "must",
                        }
                    ).encode("utf-8"),
                    version=4,
                    review_status="draft",
                ),
                ArtifactItemRow(
                    artifact_id=spec.id,
                    project_id=project.id,
                    kind="spec_requirement",
                    key="REQ-004",
                    content_json=json.dumps({"title": "Answer within two seconds"}).encode("utf-8"),
                    version=1,
                    review_status="draft",
                ),
                ArtifactItemRow(
                    artifact_id=issues.id,
                    project_id=project.id,
                    kind="validation_issue",
                    key="VLI-001",
                    content_json=json.dumps(
                        {
                            "title": "REQ-004 is not measurable",
                            "severity": "high",
                            "status": "open",
                        }
                    ).encode("utf-8"),
                    version=1,
                    review_status="draft",
                ),
                ArtifactItemRow(
                    artifact_id=issues.id,
                    project_id=project.id,
                    kind="validation_issue",
                    key="VLI-002",
                    content_json=json.dumps(
                        {"title": "Fixed already", "severity": "low", "status": "fixed"}
                    ).encode("utf-8"),
                    version=1,
                    review_status="draft",
                ),
            ]
        )
        session.add(
            RunRow(
                thread_id=UUID(thread_id),
                project_id=project.id,
                number=2,
                started_by=user.id,
                workflow_name="requirements_engineering",
                workflow_version=2,
                status="failed",
                current_stage="writing_specification",
                step_count=9,
                error_code="provider_error",
                error_message="The provider timed out on the engineer step.",
                error_stage="writing_specification",
                run_config_json=b"{}",
            )
        )
        await session.commit()
        yield session, project, user


def _context(
    session: AsyncSession,
    project: ProjectSnapshot,
    user: UserRow,
    run_config: RunConfig | None = None,
) -> ToolContext:
    return ToolContext(
        session,
        project,
        user.id,
        default_budget_usd=None,
        run_config=run_config or RunConfig(models={}, review_checkpoints=[]),
        limits=AssistantSettings(),
    )


async def _tool(
    session: AsyncSession,
    project: ProjectSnapshot,
    user: UserRow,
    name: str,
    key: str | None = None,
) -> str:
    return await run_tool(name, _context(session, project, user), {"key": key})


async def test_read_item_names_the_fields_of_one_item(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "read_item", "REQ-003")

    assert "REQ-003 (spec_requirement), id " in text
    assert "version 4, draft" in text
    assert "Show when a rating was last reviewed" in text
    assert "priority: must" in text


async def test_read_item_gives_a_long_item_whole_and_names_what_it_leaves_out(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    row = await session.scalar(select(ArtifactItemRow).where(ArtifactItemRow.key == "REQ-004"))
    assert row is not None
    row.content_json = json.dumps(
        {
            "title": "A profile",
            "habits": "h" * 900,
            "priorities": "p" * 900,
            "background": "b" * 3000,
            "goals": "g" * 3000,
            "fears": "f" * 3000,
        }
    ).encode("utf-8")
    await session.commit()

    text = await _tool(session, project, user, "read_item", "REQ-004")

    assert "p" * 900 in text, "a field that fits is not cut"
    assert "b" * 1500 + "..." in text, "a field that is cut says so"
    assert "(not shown, too long: fears)" in text, "a field that is left out is named"


async def test_read_item_says_so_when_the_key_is_missing(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "read_item", "REQ-999")

    assert "no item with the key REQ-999" in text


async def test_read_document_lists_the_items_of_the_newest_document(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "read_document", "requirement_specification")

    assert "Requirement specification (requirement_specification), id " in text
    assert "version 3, draft" in text
    assert "REQ-003" in text
    assert "Answer within two seconds" in text


async def test_read_document_without_a_kind_names_the_kinds(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "read_document")

    assert "requirement_specification" in text
    assert "validation_report" in text


async def test_open_issues_reads_the_open_findings_only(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "open_issues")

    assert "iteration 2): fail" in text
    assert "VLI-001" in text
    assert "VLI-002" not in text, "a fixed finding is not open"
    assert "high" in text


async def test_latest_run_explains_the_failure(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "latest_run")

    assert "run 2: failed" in text
    assert "provider_error" in text
    assert "timed out" in text


async def test_step_info_reads_the_definition(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "step_info", "analyst")

    assert "analyst" in text
    assert "agent role" in text


async def test_step_info_without_a_step_lists_them(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "step_info")

    assert "planner" in text
    assert "backlog_manager" in text


async def test_budget_left_says_what_the_month_cost(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "budget_left")

    assert "US dollars this month" in text


async def test_trace_item_reads_the_chain_it_belongs_to(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "trace_item", "REQ-003")

    assert "REQ-003 has no trace link" in text, "a link only exists when a step wrote one"


async def test_an_unknown_tool_reads_nothing(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "delete_everything", "REQ-003")

    assert text == "There is no tool called delete_everything."


async def test_the_reads_note_what_they_looked_at(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    context = _context(session, project, user)

    await run_tool("read_item", context, {"key": "REQ-003"})
    await run_tool("read_item", context, {"key": "REQ-003"})
    await run_tool("read_document", context, {"key": "requirement_specification"})
    await run_tool("open_issues", context, {"key": None})
    await run_tool("budget_left", context, {"key": None})

    assert [ref["key"] for ref in context.reads.items.values()] == ["REQ-003", "VLI-001"], (
        "each item once, in the order it was read, and only an open finding"
    )
    assert [ref["kind"] for ref in context.reads.artifacts.values()] == [
        "requirement_specification"
    ]


async def test_a_reply_refers_to_no_more_records_than_the_limit(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    context = _context(session, project, user)
    limits = context.limits.model_copy(update={"assistant_max_references": 1})
    context = replace(context, limits=limits)

    await run_tool("read_item", context, {"key": "REQ-003"})
    await run_tool("open_issues", context, {"key": None})

    assert [ref["key"] for ref in context.reads.items.values()] == ["REQ-003"]


async def test_list_documents_gives_the_id_that_a_command_opens_each_one_by(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    context = _context(session, project, user)

    text = await run_tool("list_documents", context, {"key": None})

    assert "| requirement_specification | Requirement specification | version 3" in text
    assert text.splitlines()[1].startswith("- id "), "each line starts with the id"
    assert len(context.reads.artifacts) >= 1, "what was listed is noted as read"


async def test_project_overview_counts_what_the_project_holds_by_kind(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "project_overview")

    assert "documents: " in text
    assert "- spec_requirement: " in text
    assert "language of the documents: " in text


async def test_search_items_finds_an_item_by_its_words_and_notes_it(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    context = _context(session, project, user)

    found = await run_tool("search_items", context, {"query": "review round"})
    missing = await run_tool("search_items", context, {"query": "zebra"})
    blank = await run_tool("search_items", context, {"query": "  "})

    assert found == (
        "- REQ-003 (spec_requirement): Show when a rating was last reviewed"
        " | statement: Each rating shows the review round it came from."
    )
    assert [ref["key"] for ref in context.reads.items.values()] == ["REQ-003"]
    assert missing.startswith("No item of this project holds every word of 'zebra'")
    assert "Drop a word" in missing
    assert blank.startswith("No text was given")


async def test_search_items_reads_only_the_kinds_it_is_given(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    context = _context(session, project, user)

    every_kind = await run_tool("search_items", context, {"query": "REQ-004"})
    issues = await run_tool(
        "search_items", context, {"query": "REQ-004", "kinds": ["validation_issue"]}
    )
    unknown = await run_tool("search_items", context, {"query": "x", "kinds": ["nothing"]})

    assert [line.split(" (")[0] for line in every_kind.splitlines()] == ["- REQ-004", "- VLI-001"]
    assert issues.startswith("- VLI-001 (validation_issue)")
    assert "REQ-004 (" not in issues
    assert unknown.startswith("No item kind is called nothing.")


async def test_search_items_finds_an_old_item_among_many_and_says_how_many_more_match(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    limits = AssistantSettings()
    spec = await session.scalar(
        select(ArtifactRow).where(ArtifactRow.kind == "requirement_specification")
    )
    assert spec is not None
    session.add_all(
        ArtifactItemRow(
            artifact_id=spec.id,
            project_id=project.id,
            kind="spec_requirement",
            key=f"REQ-{number:03d}",
            content_json=json.dumps({"title": f"Mentor rule {number}"}).encode("utf-8"),
            version=1,
            review_status="draft",
        )
        for number in range(100, 100 + limits.assistant_read_max_rows + 5)
    )
    await session.commit()
    context = _context(session, project, user)

    rules = await run_tool("search_items", context, {"query": "mentor rule"})
    oldest = await run_tool("search_items", context, {"query": "review round"})

    *shown, more = rules.splitlines()
    rule_count = limits.assistant_read_max_rows + 5
    assert more.startswith(f"{rule_count - len(shown)} more items hold these words.")
    assert len(rules) <= limits.assistant_read_max_chars
    assert oldest.startswith("- REQ-003 (spec_requirement)")


async def test_run_settings_names_the_effective_limit_of_each_setting(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    chosen = RunConfig(
        models={},
        review_checkpoints=["requirement_engineer", "checkpoint_spec"],
        max_steps=12,
        parameters=RunParameters(max_turns=4),
    )

    text = await run_tool("run_settings", _context(session, project, user, chosen), {})

    assert "- max steps in one run: 12" in text
    assert "- cost limit in one run: none" in text
    assert "- max turns: 4" in text
    assert text.endswith("- reviews that stop the run: Review the specification")


async def _specification(session: AsyncSession) -> ArtifactRow:
    row = await session.scalar(
        select(ArtifactRow).where(ArtifactRow.kind == "requirement_specification")
    )
    assert row is not None
    return row


async def test_read_document_gives_what_the_document_says_in_its_own_fields(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    spec = await _specification(session)
    spec.content_json = json.dumps(
        {"scope": "Rating mentors", "definitions": [{"term": "Round", "meaning": "One review"}]}
    ).encode("utf-8")
    await session.commit()

    by_kind = await _tool(session, project, user, "read_document", "requirement_specification")
    by_id = await _tool(session, project, user, "read_document", str(spec.id))

    assert "- scope: Rating mentors" in by_kind
    assert "One review" in by_kind
    assert by_id == by_kind, "an id reads the same document as its kind"


async def test_read_document_does_not_read_a_document_of_another_project(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    other = ProjectRow(owner_id=user.id, name="Other", output_language="en")
    session.add(other)
    await session.flush()
    foreign = ArtifactRow(
        project_id=other.id,
        kind="elicitation_plan",
        title="A plan of the other project",
        version=1,
        review_status="draft",
        content_json=b"{}",
    )
    session.add(foreign)
    await session.commit()

    text = await _tool(session, project, user, "read_document", str(foreign.id))

    assert text == f"This project has no {foreign.id} document yet."


@pytest.mark.parametrize("title_length", [10, 200])
async def test_read_document_reaches_every_item_of_a_long_document_by_the_key_it_gives(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow], title_length: int
) -> None:
    session, project, user = seeded
    spec = await _specification(session)
    keys = {f"REQ-{number:03}" for number in range(100, 190)}
    session.add_all(
        ArtifactItemRow(
            artifact_id=spec.id,
            project_id=project.id,
            kind="spec_requirement",
            key=key,
            content_json=json.dumps({"title": "t" * title_length}).encode("utf-8"),
            version=1,
            review_status="draft",
        )
        for key in keys
    )
    await session.commit()

    key = "requirement_specification"
    listed: list[str] = []
    for _ in range(len(keys)):
        text = await _tool(session, project, user, "read_document", key)
        listed.extend(re.findall(r"REQ-\d{3}", text))
        following = re.search(r"more items: read `(.+)`", text)
        if following is None:
            break
        key = following[1]

    assert len(listed) == len(set(listed)), "no item is listed twice"
    assert set(listed) == keys | {"REQ-003", "REQ-004"}, "no item is left out"


async def test_latest_run_gives_its_cost_and_the_review_that_waits(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    run = await session.scalar(select(RunRow))
    assert run is not None
    step = RunStepRow(
        run_id=run.id,
        sequence=1,
        node="engineer",
        stage="writing_specification",
        status=StepStatus.SUCCEEDED,
        started_at=utcnow(),
    )
    session.add(step)
    await session.flush()
    await cost_ledger(session).record(
        CostEntry(
            user_id=user.id,
            project_id=project.id,
            source=CostSource.RUN_STEP,
            source_id=step.id,
            agent_role=None,
            model_id=None,
            usage=UsageTotals(cost_usd=1.234),
            occurred_at=utcnow(),
        )
    )
    question = {
        "key": "focus",
        "type": "single_select",
        "prompt": "Who comes first?",
        "choices": [{"key": "a", "label": "Mentors"}, {"key": "b", "label": "Students"}],
    }
    session.add_all(
        [
            InterruptRow(
                run_id=run.id, node="checkpoint_spec", prompt="Answered before", status="resolved"
            ),
            InterruptRow(
                run_id=run.id,
                node="checkpoint_personas",
                prompt="Are the interviewees right?",
                options_json=json.dumps([{"key": "approve", "label": "Approve"}]).encode("utf-8"),
                questions_json=json.dumps([question]).encode("utf-8"),
            ),
        ]
    )
    await session.commit()

    text = await _tool(session, project, user, "latest_run")

    assert "cost 1.23 US dollars" in text
    assert "a review waits for the user (checkpoint_personas): Are the interviewees right?" in text
    assert "options: Approve" in text
    assert "- question: Who comes first? (choices: Mentors, Students)" in text
    assert "Answered before" not in text, "a review that was answered does not wait"


async def test_coverage_gaps_names_the_requirements_that_lack_a_link(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "coverage_gaps")

    assert "Requirements without a user story: 2" in text
    assert "Requirements without a source: 2" in text
    assert "- REQ-004 (spec_requirement): Answer within two seconds" in text
    assert "Links to check: 0" in text


async def test_list_documents_lists_the_files_that_the_user_uploaded(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    before = await _tool(session, project, user, "list_documents")
    session.add(
        UploadedDocumentRow(
            project_id=project.id, title="Survey of mentors", filename="survey.md", format="md"
        )
    )
    await session.commit()

    after = await _tool(session, project, user, "list_documents")

    assert "no uploaded file" in before
    assert "- Survey of mentors | survey.md | md | version 1" in after


async def test_look_up_term_gives_the_meaning_of_the_project_before_that_of_the_app(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded
    spec = await _specification(session)
    spec.content_json = json.dumps(
        {
            "definitions": [
                {"term": "Persona", "definition": "A mentor or a student of the faculty."},
                {"term": "Round", "definition": "One review of a rating."},
            ]
        }
    ).encode("utf-8")
    await session.commit()

    both = await _tool(session, project, user, "look_up_term", "persona")
    only_project = await _tool(session, project, user, "look_up_term", "round")

    assert both.startswith("This project defines persona: A mentor or a student of the faculty.")
    assert "In the app:\n- Persona: A fictional character" in both
    assert only_project == "This project defines round: One review of a rating."


@pytest.mark.parametrize(
    ("name", "meaning"),
    [
        ("traceability", "Traceability: The ability to follow a requirement"),
        (
            "non-functional requirement",
            "Non-functional requirement: A requirement that says",
        ),
        ("User-Stories", "User story (Item type of User story): A short statement"),
        ("spec_requirement", "Requirement: A requirement as written in the specification."),
        ("fit criterion", "Fit criterion (Requirement): Measurable threshold."),
        ("status of conflict", "Values: Not decided - The two sides still disagree."),
        ("Not required", "Not required (Status of Disagreement): "),
        ("Compromise", "Both sides give up part of what they want."),
        ("superseded", "Replaced (Review status): A newer item took its place"),
        ("waiting for you", "Waiting for you (Run status): The run stopped at a review"),
        ("planner", "Planner (the agents): "),
    ],
)
async def test_look_up_term_knows_the_concepts_the_fields_the_values_and_the_agents_of_the_app(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow], name: str, meaning: str
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "look_up_term", name)

    assert meaning in text


async def test_look_up_term_says_when_nobody_defines_the_word_and_names_similar_ones(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    unknown = await _tool(session, project, user, "look_up_term", "zebra")
    misspelled = await _tool(session, project, user, "look_up_term", "tracebility")

    assert unknown == "Neither the project nor the app defines zebra."
    assert "similar name: traceability" in misspelled


async def test_read_guide_gives_every_page_whole(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow],
) -> None:
    session, project, user = seeded

    for name in task_pages():
        text = await _tool(session, project, user, "read_guide", name)
        assert text == guide_page(name).strip(), f"{name} is too long for one read"


@pytest.mark.parametrize("name", [None, "concepts", "../secrets"])
async def test_read_guide_lists_the_pages_when_the_key_names_none(
    seeded: tuple[AsyncSession, ProjectSnapshot, UserRow], name: str | None
) -> None:
    session, project, user = seeded

    text = await _tool(session, project, user, "read_guide", name)

    assert text.startswith("The guide has these pages: ")
    assert "export (Export the documents)" in text


def test_every_field_and_every_status_of_the_app_has_a_meaning() -> None:
    words = vocabulary()

    fields = {field for kind in all_kinds() for field in schema_dict(kind)["properties"]}
    statuses = {*ReviewStatus, *RunStatus}
    assert {name for name in (*fields, *statuses) if normal(name) not in words} == set()
    assert all(word.meaning.strip() for entries in words.values() for word in entries)
