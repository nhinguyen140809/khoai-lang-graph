"""Phase D.6 gate: items search, kinds/definition/models, PATCH items (§5)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import gettempdir
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.artifacts import ItemSearchQuery
from khoailanggraph.modules.artifacts.adapters import project_item_search
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.runs.infrastructure.tables import DirectiveRow, RunRow
from khoailanggraph.modules.workflow import DirectiveSource
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.shared.http.responses.pages import encode_cursor
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from support.api_helpers import review_item
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

TEST_DB = Path(gettempdir()) / "khoailang-white-box-items.db"
REGISTER = {"email": "items@example.com", "password": "secret12", "display_name": "Items"}
PROJECT_BODY = {"name": "Mentor platform", "description": None, "output_language": "en"}
TASK = "I want to build an online platform for university students to find mentors."
SEARCH_EXCERPT_CHARS = 80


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
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        yield http


async def seeded_run(client: AsyncClient) -> tuple[str, str]:
    """Sign in, create the project, run the workflow once."""
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    project = await client.post("/projects", json=PROJECT_BODY)
    project_id = project.json()["id"]
    thread = await client.post(f"/projects/{project_id}/threads")
    await client.post(f"/threads/{thread.json()['id']}/messages", json={"content": TASK})
    return project_id, thread.json()["id"]


async def test_items_carry_artifact_id(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(f"/projects/{project_id}/items", params={"q": "PER-001"})

    item = response.json()["items"][0]
    assert response.status_code == 200
    assert item["artifact_id"], "items resolve to their artifact for the tree"


async def test_a_persona_is_written_with_the_current_schema_of_its_kind(
    client: AsyncClient,
) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(f"/projects/{project_id}/items", params={"q": "PER-001"})

    persona = next(item for item in response.json()["items"] if item["kind"] == "persona")
    assert persona["schema_version"] == 3
    assert "scores" in persona["content"]
    assert "face" in persona["content"]


async def test_list_project_artifacts_tree(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(f"/projects/{project_id}/artifacts")

    body = response.json()
    assert response.status_code == 200
    kinds = {artifact["kind"] for artifact in body["items"]}
    assert {"elicitation_plan", "persona_catalog", "requirement_specification"} <= kinds
    first = body["items"][0]
    assert set(first) == {
        "id",
        "kind",
        "project_id",
        "title",
        "summary",
        "schema_version",
        "content",
        "subject_item_id",
        "version",
        "review_status",
        "item_count",
        "created_by",
        "updated_by",
        "created_at",
        "updated_at",
    }
    assert first["created_by"]["actor"] == "agent"
    assert first["created_by"]["run_id"] is not None
    assert first["created_by"]["agent_role"] == "planner"
    artifact_ids = {artifact["id"] for artifact in body["items"]}
    assert project_id not in artifact_ids
    assert len(artifact_ids) > 1


async def test_project_links_come_in_pages_and_keep_one_source(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    path = f"/projects/{project_id}/trace-links"
    every = (await client.get(path, params={"limit": 200})).json()["items"]
    assert len(every) > 1, "the workflow writes trace links"

    first = (await client.get(path, params={"limit": 1})).json()
    second = (await client.get(path, params={"limit": 1, "cursor": first["next_cursor"]})).json()
    source = every[0]["source_item_id"]
    of_source = (await client.get(path, params={"source_item_id": source, "limit": 200})).json()

    assert [first["items"][0]["id"], second["items"][0]["id"]] == [link["id"] for link in every[:2]]
    assert [link["id"] for link in of_source["items"]] == [
        link["id"] for link in every if link["source_item_id"] == source
    ]


async def test_list_project_links_gives_the_ids_of_both_ends(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(f"/projects/{project_id}/trace-links")

    body = response.json()
    assert response.status_code == 200
    assert body["items"], "the workflow writes trace links"
    link = body["items"][0]
    assert set(link) == {
        "id",
        "source_item_id",
        "target_item_id",
        "link_type",
        "target_version",
        "source_quote",
        "target_quote",
        "note",
    }
    types = {entry["link_type"] for entry in body["items"]}
    assert "derived_from" in types
    evidence = [entry for entry in body["items"] if entry["link_type"] == "evidenced_by"]
    assert any(entry["target_quote"] for entry in evidence), "interview evidence quotes the target"
    assert all(entry["source_quote"] is None for entry in evidence)


async def test_traceability_matrix_follows_the_definition(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(f"/projects/{project_id}/traceability/matrix")

    body = response.json()
    assert response.status_code == 200
    assert [column["key"] for column in body["columns"]] == [
        "backlog_item",
        "spec_requirement",
        "analyzed_requirement",
        "raw_requirement",
        "interview_message",
    ]
    assert body["columns"][3]["title"] == "Stated need / Unstated need"
    assert body["rows"], "the workflow writes derived_from chains"
    column_keys = {column["key"] for column in body["columns"]}
    for row in body["rows"]:
        assert set(row["cells"]) == column_keys
    first = body["rows"][0]["cells"]
    assert first["backlog_item"][0]["kind"] == "backlog_item"
    assert set(first["backlog_item"][0]) == {"item_id", "key", "kind", "title"}
    assert first["spec_requirement"][0]["kind"] == "spec_requirement"
    assert first["analyzed_requirement"][0]["kind"] == "analyzed_requirement"
    assert first["raw_requirement"], "the last level holds what the item above derives from"


async def test_traceability_coverage_lists_the_gaps(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(f"/projects/{project_id}/traceability/coverage")

    body = response.json()
    assert response.status_code == 200
    assert [gap["key"] for gap in body["gaps"]] == [
        "no_backlog_item",
        "no_source",
        "needs_review",
    ]
    for gap in body["gaps"]:
        assert gap["title"]
        assert gap["description"]
        for entry in gap["items"]:
            assert {"item_id", "key", "kind", "title"} <= set(entry)
            assert ("changed_targets" in entry) == (gap["key"] == "needs_review")


async def test_item_revisions_desc(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    items = await client.get(f"/projects/{project_id}/items", params={"q": "REQ-00"})
    item_id = items.json()["items"][0]["id"]

    response = await client.get(f"/items/{item_id}/revisions")

    body = response.json()
    assert response.status_code == 200
    assert body["items"], "the sink writes a revision per version"
    first = body["items"][0]
    assert set(first) == {"version", "change_reason", "changed_by", "created_at", "content"}
    assert first["changed_by"]["actor"] == "agent"
    versions = [entry["version"] for entry in body["items"]]
    assert versions == sorted(versions, reverse=True)


async def test_item_trace_gives_items_and_links(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    items = await client.get(f"/projects/{project_id}/items", params={"q": "US-0"})
    item_id = items.json()["items"][0]["id"]

    response = await client.get(f"/items/{item_id}/trace")

    body = response.json()
    assert response.status_code == 200
    assert set(body) == {"items", "links"}
    assert {"id", "artifact_id", "key", "kind", "version", "review_status", "content"} == set(
        body["items"][0]
    )
    assert item_id in {entry["id"] for entry in body["items"]}
    assert any(link["link_type"] == "derived_from" for link in body["links"])
    ends = {link["source_item_id"] for link in body["links"]} | {
        link["target_item_id"] for link in body["links"]
    }
    assert ends <= {entry["id"] for entry in body["items"]}
    keys = [entry["key"] for entry in body["items"]]
    assert keys == sorted(keys)


async def test_item_trace_keeps_its_direction(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    items = await client.get(f"/projects/{project_id}/items", params={"q": "US-0"})
    item_id = items.json()["items"][0]["id"]

    backward = (
        await client.get(f"/items/{item_id}/trace", params={"direction": "backward"})
    ).json()
    forward = (await client.get(f"/items/{item_id}/trace", params={"direction": "forward"})).json()
    invalid = await client.get(f"/items/{item_id}/trace", params={"direction": "up"})

    assert {entry["kind"] for entry in backward["items"]} > {"backlog_item", "spec_requirement"}
    assert {entry["kind"] for entry in forward["items"]} == {"backlog_item"}, (
        "nothing is built from a story"
    )
    assert invalid.status_code == 422


async def test_artifact_trace_covers_all_its_items(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    artifacts = await client.get(f"/projects/{project_id}/artifacts")
    backlog_id = next(a["id"] for a in artifacts.json()["items"] if a["kind"] == "product_backlog")
    stories = await client.get(f"/artifacts/{backlog_id}/items")

    response = await client.get(f"/artifacts/{backlog_id}/trace", params={"direction": "backward"})

    body = response.json()
    assert response.status_code == 200
    found = {entry["id"] for entry in body["items"]}
    assert {entry["id"] for entry in stories.json()["items"]} <= found
    assert {entry["kind"] for entry in body["items"]} >= {"raw_requirement", "interview_message"}
    missing = await client.get(f"/artifacts/{uuid4()}/trace")
    assert missing.status_code == 404


async def test_search_finds_spec_requirements(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(f"/projects/{project_id}/items", params={"q": "REQ-001"})

    body = response.json()
    assert response.status_code == 200
    assert body["items"], "workflow items searchable"
    item = body["items"][0]
    assert item["key"] == "REQ-001"
    assert item["kind"] == "spec_requirement"
    assert "title" in item["content"]


async def test_search_text_match_not_only_key(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    response = await client.get(
        f"/projects/{project_id}/items", params={"q": "Simple, fast interface"}
    )
    body = response.json()["items"]
    # "Simple, fast interface" là priority của persona PER-001
    assert any(item["kind"] == "persona" for item in body)


async def test_a_search_gives_the_order_of_the_item_search_and_no_text_gives_the_key_order(
    app: FastAPI, client: AsyncClient
) -> None:
    project_id, _thread_id = await seeded_run(client)
    query = "mentor"
    limit = 200

    searched = await client.get(
        f"/projects/{project_id}/items", params={"q": query, "limit": limit}
    )
    listed = await client.get(f"/projects/{project_id}/items", params={"limit": limit})
    async with container_of(app).session_factory()() as session:
        found = await project_item_search(session)(
            ProjectId(UUID(project_id)),
            ItemSearchQuery(text=query),
            max_items=limit,
            max_excerpt_chars=SEARCH_EXCERPT_CHARS,
        )

    searched_keys = [item["key"] for item in searched.json()["items"]]
    listed_keys = [item["key"] for item in listed.json()["items"]]
    assert searched_keys == [match.item.key for match in found.items]
    assert len(searched_keys) > 1
    assert listed_keys == sorted(listed_keys)


async def test_get_item_by_id(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    listing = await client.get(f"/projects/{project_id}/items")
    item_id = UUID(listing.json()["items"][0]["id"])

    response = await client.get(f"/items/{item_id}")
    assert response.status_code == 200
    assert response.json()["id"] == str(item_id)

    missing = await client.get(f"/items/{uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "The item does not exist."


async def test_artifact_kinds_full_contract(client: AsyncClient) -> None:
    await seeded_run(client)

    response = await client.get("/artifact-kinds")

    body = response.json()
    assert response.status_code == 200
    assert body["workflow_version"] == wf.latest_definition().version
    kinds = [k["kind"] for k in body["artifact_kinds"]]
    assert "elicitation_plan" in kinds
    assert "research_corpus" in kinds
    assert "requirements_analysis" in kinds
    assert len(kinds) == 8
    # The kinds of definition v2: persona + persona_catalog moved to v2, persona
    # to v3 for its face, and the served schema_version of every item kind
    # follows the definition.
    catalog = next(k for k in body["artifact_kinds"] if k["kind"] == "persona_catalog")
    assert catalog["schema_version"] == 2
    persona = next(item for item in catalog["item_kinds"] if item["kind"] == "persona")
    assert persona["schema_version"] == 3
    assert "evaluative_dimension" in persona["schema"]["properties"]
    assert "evidence" in persona["schema"]["properties"]
    assert "face" in persona["schema"]["properties"]
    research = next(k for k in body["artifact_kinds"] if k["kind"] == "research_corpus")
    assert {item["kind"] for item in research["item_kinds"]} == {
        "source_document",
        "stakeholder_observation",
    }
    # enum của x-value-list được fill (như mocks' withValueLists)
    spec_kind = next(k for k in body["artifact_kinds"] if k["kind"] == "requirements_analysis")
    raw = next(item for item in spec_kind["item_kinds"] if item["kind"] == "analyzed_requirement")
    priority = raw["schema"]["properties"]["priority"]
    assert priority["enum"] == ["must", "should", "could", "wont"]


async def test_workflow_definition_immutable_when_version_given(
    client: AsyncClient,
) -> None:
    await seeded_run(client)

    response = await client.get("/workflow/definition")
    assert response.status_code == 200
    assert response.json()["name"] == "requirements_engineering"
    assert "Cache-Control" not in response.headers

    pinned = await client.get("/workflow/definition", params={"version": 1})
    assert pinned.status_code == 200
    assert pinned.headers["Cache-Control"] == "public, max-age=31536000, immutable"


async def test_the_local_environment_asks_again_for_a_workflow_definition(
    app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await seeded_run(client)
    monkeypatch.setattr(container_of(app).settings().app, "app_env", "local")

    pinned = await client.get("/workflow/definition", params={"version": 1})

    assert pinned.status_code == 200
    assert pinned.headers["Cache-Control"] == "no-cache"


async def test_models_catalog_serves_allowlist(client: AsyncClient) -> None:
    await seeded_run(client)

    response = await client.get("/models")
    body = response.json()
    assert response.status_code == 200
    assert body["next_cursor"] is None
    entries = body["items"]
    assert [entry["model_id"] for entry in entries] == sorted(
        entry["model_id"] for entry in entries
    )
    entry = next(entry for entry in entries if entry["model_id"] == "openai:deepseek-v4.1-flash")
    assert set(entry) == {
        "model_id",
        "provider",
        "display_name",
        "capabilities",
        "context_window",
        "input_price_per_mtok",
        "output_price_per_mtok",
        "cache_read_price_per_mtok",
        "cache_write_price_per_mtok",
        "allowed_roles",
    }
    assert entry["provider"] == "openai"
    assert entry["cache_write_price_per_mtok"] is None
    assert {"planner", "analyst", "validator"} <= set(entry["allowed_roles"])


async def test_artifact_items_outline(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    artifacts = await client.get(f"/projects/{project_id}/artifacts")
    spec_id = next(
        (a["id"] for a in artifacts.json()["items"] if a["kind"] == "requirement_specification"),
        None,
    )
    assert spec_id is not None

    response = await client.get(f"/artifacts/{spec_id}/items")

    items = response.json()["items"]
    assert response.status_code == 200
    assert items, "the spec artifact carries its requirements"
    assert all(entry["artifact_id"] == spec_id for entry in items)
    assert response.json()["next_cursor"] is None


async def test_artifact_content_in_summary(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    artifacts = await client.get(f"/projects/{project_id}/artifacts")

    kinds = {a["kind"]: a for a in artifacts.json()["items"]}
    assert "content" in kinds["elicitation_plan"], "document fields served"
    assert isinstance(kinds["elicitation_plan"]["content"], dict)


ITEM_FIELDS = {
    "id",
    "artifact_id",
    "project_id",
    "key",
    "kind",
    "parent_item_id",
    "position",
    "outline_number",
    "schema_version",
    "version",
    "review_status",
    "created_by",
    "updated_by",
    "created_at",
    "updated_at",
    "content",
}


async def test_an_item_has_the_fields_of_the_client_schema(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    listing = await client.get(f"/projects/{project_id}/items", params={"kind": "backlog_item"})
    item = listing.json()["items"][0]

    response = await client.get(f"/items/{item['id']}")

    body = response.json()
    assert set(body) == ITEM_FIELDS
    assert body["created_by"]["actor"] == "agent"
    assert body["created_by"]["agent_role"] == "backlog_manager"
    assert body["created_by"]["run_id"] is not None
    assert body["updated_by"] == body["created_by"]
    assert body["outline_number"].isdigit()


async def test_outline_items_carry_a_depth_and_nest_with_the_tree_shape(
    client: AsyncClient,
) -> None:
    project_id, _thread_id = await seeded_run(client)
    artifacts = await client.get(f"/projects/{project_id}/artifacts")
    spec_id = next(
        a["id"] for a in artifacts.json()["items"] if a["kind"] == "requirement_specification"
    )

    flat = (await client.get(f"/artifacts/{spec_id}/items")).json()["items"]
    tree = (await client.get(f"/artifacts/{spec_id}/items", params={"shape": "tree"})).json()

    assert all(set(entry) == ITEM_FIELDS | {"depth"} for entry in flat)
    assert [entry["outline_number"] for entry in flat] == [str(n) for n in range(1, len(flat) + 1)]
    assert {entry["depth"] for entry in flat} == {1}
    assert [entry["id"] for entry in tree["items"]] == [entry["id"] for entry in flat]
    assert all(entry["children"] == [] for entry in tree["items"])


async def test_items_can_be_listed_by_the_run_that_wrote_them(client: AsyncClient) -> None:
    project_id, thread_id = await seeded_run(client)
    run_id = (await client.get(f"/threads/{thread_id}/runs")).json()["items"][0]["id"]

    written = await client.get(f"/projects/{project_id}/items", params={"run_id": run_id})
    other = await client.get(f"/projects/{project_id}/items", params={"run_id": str(uuid4())})

    assert written.json()["items"]
    assert other.json()["items"] == []


async def test_an_item_can_be_read_at_an_earlier_version(app: FastAPI, client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    listing = await client.get(f"/projects/{project_id}/items", params={"kind": "spec_requirement"})
    first = listing.json()["items"][0]
    await review_item(app, first["id"], ReviewStatus.REJECTED)

    before = await client.get(f"/items/{first['id']}", params={"version": first["version"]})
    after = await client.get(f"/items/{first['id']}", params={"version": first["version"] + 1})
    missing = await client.get(f"/items/{first['id']}", params={"version": 99})

    assert before.json()["review_status"] == first["review_status"]
    assert before.json()["version"] == first["version"]
    assert before.json()["updated_by"]["actor"] == "agent"
    assert after.json()["review_status"] == "rejected"
    assert after.json()["updated_by"]["agent_role"] == "validator"
    assert missing.status_code == 404
    assert set(before.json()) == ITEM_FIELDS


async def test_every_version_of_an_artifact_can_be_read(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)
    artifacts = await client.get(f"/projects/{project_id}/artifacts")
    spec = next(a for a in artifacts.json()["items"] if a["kind"] == "requirement_specification")

    current = await client.get(f"/artifacts/{spec['id']}")
    versions = [
        (await client.get(f"/artifacts/{spec['id']}", params={"version": number})).json()
        for number in range(1, spec["version"] + 1)
    ]

    assert current.json() == spec
    assert [entry["version"] for entry in versions] == list(range(1, spec["version"] + 1))
    counts = [entry["item_count"] for entry in versions]
    assert counts[0] == 0, "the artifact is created before its items"
    assert counts == sorted(counts)
    assert counts[-1] == spec["item_count"]
    assert (
        await client.get(f"/artifacts/{spec['id']}", params={"version": 999})
    ).status_code == 404
    assert (await client.get(f"/artifacts/{uuid4()}")).status_code == 404


async def test_the_items_of_an_artifact_can_be_read_as_they_were(
    app: FastAPI, client: AsyncClient
) -> None:
    project_id, _thread_id = await seeded_run(client)
    artifacts = await client.get(f"/projects/{project_id}/artifacts")
    spec = next(a for a in artifacts.json()["items"] if a["kind"] == "requirement_specification")
    now = (await client.get(f"/artifacts/{spec['id']}/items")).json()["items"]
    target = now[0]
    await review_item(app, target["id"], ReviewStatus.REJECTED)
    edited = (await client.get(f"/artifacts/{spec['id']}")).json()

    then = await client.get(f"/artifacts/{spec['id']}/items", params={"version": spec["version"]})
    first = await client.get(f"/artifacts/{spec['id']}/items", params={"version": 1})
    latest = await client.get(
        f"/artifacts/{spec['id']}/items", params={"version": edited["version"]}
    )

    assert edited["version"] == spec["version"] + 1, "an item version is an artifact version"
    assert [entry["id"] for entry in then.json()["items"]] == [entry["id"] for entry in now]
    assert then.json()["items"][0]["review_status"] == target["review_status"]
    assert latest.json()["items"][0]["review_status"] == "rejected"
    assert first.json()["items"] == []


async def test_the_chat_holds_the_message_of_the_user_and_the_report_of_each_step(
    client: AsyncClient,
) -> None:
    project_id, thread_id = await seeded_run(client)

    response = await client.get(f"/threads/{thread_id}/messages")

    body = response.json()
    messages = body["items"]
    assert response.status_code == 200
    assert [entry["sequence"] for entry in messages] == list(range(1, len(messages) + 1))
    assert messages[0]["author"] == "user"
    assert messages[0]["delivery"] == "started_run"
    reports = [entry for entry in messages if entry["author"] == "agent"]
    assert [entry["agent_role"] for entry in reports][:3] == [
        "intent_router",
        "planner",
        "corpus_builder",
    ]
    assert all(entry["content"] and entry["delivery"] is None for entry in reports)
    analyst = next(entry for entry in reports if entry["agent_role"] == "analyst")
    assert analyst["artifact_refs"][0]["kind"] == "requirements_analysis"
    assert {ref["kind"] for ref in analyst["item_refs"]} >= {
        "raw_requirement",
        "analyzed_requirement",
    }
    assert set(analyst["item_refs"][0]) == {"item_id", "kind", "key", "version"}
    assert set(analyst["artifact_refs"][0]) == {"artifact_id", "kind", "title", "version"}
    keys = [ref["key"] for ref in analyst["item_refs"]]
    assert keys == sorted(keys)
    # The refs point at items that exist.
    first = analyst["item_refs"][0]
    assert (await client.get(f"/items/{first['item_id']}")).status_code == 200
    paged = await client.get(f"/threads/{thread_id}/messages", params={"limit": 2})
    assert len(paged.json()["items"]) == 2
    assert paged.json()["next_cursor"] == encode_cursor(2)
    assert (await client.get(f"/threads/{uuid4()}/messages")).status_code == 404
    assert project_id


async def test_a_transcript_shows_its_summary_under_its_title(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    artifacts = (await client.get(f"/projects/{project_id}/artifacts")).json()["items"]

    transcripts = [entry for entry in artifacts if entry["kind"] == "interview_transcript"]
    assert len(transcripts) == 3
    for transcript in transcripts:
        assert transcript["title"].startswith("Interview with ")
        assert transcript["summary"]
        assert transcript["content"]["status"] == "completed"


async def test_a_review_marks_no_link_as_out_of_date(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    coverage = (await client.get(f"/projects/{project_id}/traceability/coverage")).json()

    needs_review = next(gap for gap in coverage["gaps"] if gap["key"] == "needs_review")
    for entry in needs_review["items"]:
        # What is left is a link to an item that a later pass replaced, never one that was
        # only approved.
        for change in entry["changed_targets"]:
            assert change["made_from_version"] == change["current_version"]


async def test_a_link_to_an_item_that_changed_afterwards_needs_a_check(
    app: FastAPI, client: AsyncClient
) -> None:
    project_id, _thread_id = await seeded_run(client)
    links = (
        await client.get(
            f"/projects/{project_id}/trace-links", params={"link_type": "derived_from"}
        )
    ).json()["items"]
    specs = {
        item["id"]: item
        for item in (
            await client.get(f"/projects/{project_id}/items", params={"kind": "spec_requirement"})
        ).json()["items"]
    }
    link = next(link for link in links if link["target_item_id"] in specs)
    target = specs[link["target_item_id"]]
    await review_item(app, target["id"], ReviewStatus.REJECTED)

    coverage = (await client.get(f"/projects/{project_id}/traceability/coverage")).json()

    needs_review = next(gap for gap in coverage["gaps"] if gap["key"] == "needs_review")
    entry = next(
        item for item in needs_review["items"] if item["item_id"] == link["source_item_id"]
    )
    [changed] = [
        change for change in entry["changed_targets"] if change["target"]["item_id"] == target["id"]
    ]
    assert changed["made_from_version"] == link["target_version"]
    assert changed["current_version"] == link["target_version"] + 1


async def test_the_documents_of_a_run_carry_a_summary_of_what_they_say(client: AsyncClient) -> None:
    project_id, _thread_id = await seeded_run(client)

    artifacts = (await client.get(f"/projects/{project_id}/artifacts")).json()["items"]

    summaries = {entry["kind"]: entry["summary"] for entry in artifacts}
    for kind in (
        "elicitation_plan",
        "requirements_analysis",
        "requirement_specification",
        "product_backlog",
        "interview_transcript",
    ):
        assert summaries[kind], f"{kind} has no summary"
    analysis = next(entry for entry in artifacts if entry["kind"] == "requirements_analysis")
    assert "key_findings" in analysis["content"], "the summary is not part of the content"
    plan = next(entry for entry in artifacts if entry["kind"] == "elicitation_plan")
    assert "summary" not in plan["content"]
    assert "report" not in plan["content"]


async def _the_run(client: AsyncClient, thread_id: str) -> str:
    return str((await client.get(f"/threads/{thread_id}/runs")).json()["items"][0]["id"])


async def test_the_state_of_a_run_is_the_state_of_its_last_step(client: AsyncClient) -> None:
    _project_id, thread_id = await seeded_run(client)
    run_id = await _the_run(client, thread_id)

    response = await client.get(f"/runs/{run_id}/state")

    body = response.json()
    assert response.status_code == 200
    assert set(body) == {"run_id", "step_id", "workflow_version", "values"}
    assert body["run_id"] == run_id
    assert body["workflow_version"] == wf.latest_definition().version
    values = body["values"]
    assert values["current_stage"] == "done"
    assert values["heard_personas"] == ["PER-001", "PER-002", "PER-003"]
    assert len(values["interview_transcripts"]) == 3
    assert set(values["interview_transcripts"][0]) == {"artifact_id", "kind", "title", "version"}
    assert set(values["elicitation_plan"]) == {"artifact_id", "kind", "title", "version"}
    schema = (await client.get("/workflow/definition")).json()["state_schema"]["properties"]
    assert set(values) <= set(schema), "the values follow the state schema of the definition"
    steps = (await client.get(f"/runs/{run_id}/steps")).json()["items"]
    assert body["step_id"] == steps[-1]["id"]


async def test_the_state_of_a_run_follows_the_state_schema_of_the_version_it_froze(
    app: FastAPI, client: AsyncClient
) -> None:
    _project_id, thread_id = await seeded_run(client)
    run_id = await _the_run(client, thread_id)
    first = wf.definition_at(1)
    assert first is not None
    first_fields = set(first.graph.state_schema()["properties"])
    latest = (await client.get(f"/runs/{run_id}/state")).json()["values"]
    assert set(latest) - first_fields, "the latest version shows a field that the first lacks"
    async with container_of(app).session_factory()() as session:
        run = await session.get_one(RunRow, UUID(run_id))
        run.workflow_version = first.version
        await session.commit()

    values = (await client.get(f"/runs/{run_id}/state")).json()["values"]

    assert values == {field: value for field, value in latest.items() if field in first_fields}


async def test_the_state_after_an_earlier_step_does_not_hold_what_came_later(
    client: AsyncClient,
) -> None:
    _project_id, thread_id = await seeded_run(client)
    run_id = await _the_run(client, thread_id)
    steps = (await client.get(f"/runs/{run_id}/steps")).json()["items"]
    planner = next(step for step in steps if step["node"] == "planner")

    early = await client.get(f"/runs/{run_id}/steps/{planner['id']}/state")
    last = await client.get(f"/runs/{run_id}/steps/{steps[-1]['id']}/state")

    assert early.status_code == 200
    assert early.json()["step_id"] == planner["id"]
    assert early.json()["values"]["current_stage"] == "planning"
    assert early.json()["values"].get("elicitation_plan") is not None
    assert not early.json()["values"].get("interview_transcripts")
    assert last.json()["values"]["current_stage"] == "done"
    assert (await client.get(f"/runs/{run_id}/steps/{uuid4()}/state")).status_code == 404
    assert (await client.get(f"/runs/{uuid4()}/steps/{planner['id']}/state")).status_code == 404


async def test_the_directives_of_a_run_explain_why_it_looped(client: AsyncClient) -> None:
    _project_id, thread_id = await seeded_run(client)
    run_id = await _the_run(client, thread_id)

    response = await client.get(f"/runs/{run_id}/directives")

    body = response.json()
    assert response.status_code == 200
    assert body["next_cursor"] is None
    iterations = [entry["iteration"] for entry in body["items"]]
    assert iterations == sorted(iterations)
    for directive in body["items"]:
        assert set(directive) == {
            "id",
            "run_id",
            "kind",
            "issued_by_step_id",
            "human_decision_id",
            "target_node",
            "source",
            "consumed_by_step_id",
            "iteration",
            "instruction",
            "items",
            "details",
            "created_at",
        }
        assert directive["kind"] in {"rework", "intent"}
        assert directive["source"] in {"message", "review_feedback", "rework", "validation"}
        for entry in directive["items"]:
            assert set(entry["item"]) == {"item_id", "kind", "key", "version"}
            assert entry["role"] in {"about", "addressed_to"}
    assert (await client.get(f"/runs/{uuid4()}/directives")).status_code == 404


async def test_a_directive_lists_the_items_it_refers_to_with_their_roles(
    app: FastAPI, client: AsyncClient
) -> None:
    project_id, thread_id = await seeded_run(client)
    run_id = await _the_run(client, thread_id)
    persona = (
        await client.get(f"/projects/{project_id}/items", params={"kind": "persona"})
    ).json()["items"][0]
    issue = (
        await client.get(f"/projects/{project_id}/items", params={"kind": "raw_requirement"})
    ).json()["items"][0]
    async with container_of(app).session_factory()() as session:
        for iteration, kind in ((2, "intent"), (1, "rework")):
            session.add(
                DirectiveRow(
                    run_id=UUID(run_id),
                    kind=kind,
                    target_node="interviewer",
                    source=DirectiveSource.MESSAGE,
                    iteration=iteration,
                    instruction=f"Directive {iteration}",
                    items_json=json.dumps(
                        [
                            {"item_id": issue["id"], "role": "about"},
                            {"item_id": persona["id"], "role": "addressed_to"},
                            {"item_id": str(uuid4()), "role": "about"},
                        ]
                    ).encode(),
                )
            )
        await session.commit()

    directives = (await client.get(f"/runs/{run_id}/directives")).json()["items"]

    # The router wrote the directive of the first message; the two above follow it by iteration.
    assert [entry["instruction"] for entry in directives][-2:] == ["Directive 1", "Directive 2"]
    first = directives[-2]
    assert [(entry["role"], entry["item"]["key"]) for entry in first["items"]] == [
        ("about", issue["key"]),
        ("addressed_to", persona["key"]),
    ], "an item that does not exist is left out"
    assert first["items"][0]["item"]["version"] == issue["version"]
    assert first["issued_by_step_id"] is None
    assert first["details"] == {}


async def test_a_content_schema_is_served_at_any_version_it_has(client: AsyncClient) -> None:
    await seeded_run(client)
    kinds = (await client.get("/artifact-kinds")).json()["artifact_kinds"]
    persona = next(
        item for kind in kinds for item in kind["item_kinds"] if item["kind"] == "persona"
    )

    current = await client.get(f"/content-schemas/persona/{persona['schema_version']}")
    older = await client.get("/content-schemas/persona/1")

    assert persona["schema_version"] == 3
    assert current.status_code == 200
    assert current.json() == persona["schema"]
    assert current.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert older.status_code == 200
    assert older.json()["x-schema-version"] == 1
    assert "evidence" not in older.json()["properties"]
    assert "evidence" in current.json()["properties"]
    second = await client.get("/content-schemas/persona/2")
    assert second.status_code == 200
    assert "face" not in second.json()["properties"]
    assert "face" in current.json()["properties"]
    stakeholder = older.json()["properties"]["stakeholder_type"]
    assert "x-value-from" in stakeholder or "enum" in stakeholder
    for path in ("/persona/9", "/nothing/1", "/persona/0"):
        assert (await client.get(f"/content-schemas{path}")).status_code == 404
