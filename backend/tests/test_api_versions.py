"""The versions of the documents of a project: a user reads them and restores an old one, and
changes a document in no other way."""

from __future__ import annotations

from pathlib import Path
from tempfile import gettempdir
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.shared.kernel.run_status import RunStatus
from support.api_helpers import review_item, seeded_run, set_run_status
from support.app import open_app
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

TEST_DB = Path(gettempdir()) / "khoailang-white-box-versions.db"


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


async def _spec(client: AsyncClient, project_id: str) -> dict[str, Any]:
    artifacts = (await client.get(f"/projects/{project_id}/artifacts")).json()["items"]
    return next(a for a in artifacts if a["kind"] == "requirement_specification")


async def _items(client: AsyncClient, artifact_id: str) -> list[dict[str, Any]]:
    return list((await client.get(f"/artifacts/{artifact_id}/items")).json()["items"])


async def _ended_project(app: FastAPI, client: AsyncClient) -> tuple[str, dict[str, Any]]:
    """A project whose run has ended, and its specification."""
    project_id, _thread_id = await seeded_run(client)
    await set_run_status(app, project_id, RunStatus.SUCCEEDED)
    return project_id, await _spec(client, project_id)


# - no direct change -


async def _direct_changes(client: AsyncClient, spec: dict[str, Any]) -> dict[str, Any]:
    """The changes that a user made by hand before, as a method, a path and a body."""
    item = (await _items(client, spec["id"]))[0]
    return {
        "change an item": ("PATCH", f"/items/{item['id']}", {"review_status": "approved"}),
        "change an artifact": ("PATCH", f"/artifacts/{spec['id']}", {"summary": "New"}),
        "add an item": (
            "POST",
            f"/artifacts/{spec['id']}/items",
            {"kind": "section", "content": {"title": "S", "introduction": None}},
        ),
        "reorder the items": (
            "POST",
            f"/artifacts/{spec['id']}/items/reorder",
            {"parent_item_id": None, "ids": [item["id"]]},
        ),
        "move an item": (
            "POST",
            f"/items/{item['id']}/move",
            {"parent_item_id": None, "position": 2},
        ),
    }


@pytest.mark.parametrize(
    "change",
    [
        "change an item",
        "change an artifact",
        "add an item",
        "reorder the items",
        "move an item",
    ],
)
async def test_a_user_does_not_change_a_document_by_hand(
    app: FastAPI, client: AsyncClient, change: str
) -> None:
    _project_id, spec = await _ended_project(app, client)
    method, path, body = (await _direct_changes(client, spec))[change]

    response = await client.request(method, path, json=body)

    assert response.status_code in {404, 405}, response.text
    assert (await _spec(client, spec["project_id"]))["version"] == spec["version"]


async def test_a_user_neither_makes_nor_removes_a_link(app: FastAPI, client: AsyncClient) -> None:
    project_id, spec = await _ended_project(app, client)
    items = await _items(client, spec["id"])
    path = f"/projects/{project_id}/trace-links"
    links = (await client.get(path)).json()["items"]
    body = {"source_item_id": items[0]["id"], "target_item_id": items[1]["id"], "link_type": "x"}

    made = await client.post(path, json=body)
    removed = await client.delete(f"/trace-links/{links[0]['id']}")

    assert (made.status_code, removed.status_code) == (404, 404)
    assert (await client.get(path)).json()["items"] == links


# - restoring a version -


def _read_at(entry: dict[str, Any]) -> dict[str, str]:
    """The header that says which version of an artifact or an item the user read."""
    return {"If-Match": str(entry["version"])}


@pytest.mark.parametrize("status", [RunStatus.QUEUED, RunStatus.RUNNING])
async def test_a_restore_or_a_deletion_is_refused_while_a_run_is_queued_or_running(
    app: FastAPI, client: AsyncClient, status: RunStatus
) -> None:
    project_id, spec = await _ended_project(app, client)
    item = (await _items(client, spec["id"]))[0]
    await set_run_status(app, project_id, status)

    responses = [
        await client.post(
            f"/items/{item['id']}/restore", json={"version": 1}, headers=_read_at(item)
        ),
        await client.post(
            f"/artifacts/{spec['id']}/restore", json={"version": 1}, headers=_read_at(spec)
        ),
        await client.delete(f"/items/{item['id']}", headers=_read_at(item)),
    ]

    for response in responses:
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "invalid_state"


async def test_a_restore_or_a_deletion_starts_from_the_version_that_the_user_read(
    app: FastAPI, client: AsyncClient
) -> None:
    _project_id, spec = await _ended_project(app, client)
    item = (await _items(client, spec["id"]))[0]
    old = {"If-Match": str(item["version"] - 1)}

    stale = [
        await client.post(f"/items/{item['id']}/restore", json={"version": 1}, headers=old),
        await client.delete(f"/items/{item['id']}", headers=old),
        await client.post(
            f"/artifacts/{spec['id']}/restore", json={"version": 1}, headers={"If-Match": "1"}
        ),
    ]
    unread = await client.delete(f"/items/{item['id']}")

    for response in stale:
        assert response.status_code == 409, response.text
        assert response.json()["code"] == "version_conflict"
    assert unread.status_code == 422
    assert (await client.get(f"/items/{item['id']}")).json()["version"] == item["version"]


@pytest.mark.parametrize("status", [RunStatus.INTERRUPTED, RunStatus.SUCCEEDED, RunStatus.FAILED])
async def test_an_item_goes_back_to_an_earlier_version_while_no_run_is_running(
    app: FastAPI, client: AsyncClient, status: RunStatus
) -> None:
    project_id, spec = await _ended_project(app, client)
    first = (await _items(client, spec["id"]))[0]
    await review_item(app, first["id"], ReviewStatus.REJECTED)
    await set_run_status(app, project_id, status)

    changed = (await client.get(f"/items/{first['id']}")).json()
    response = await client.post(
        f"/items/{first['id']}/restore",
        json={"version": first["version"]},
        headers=_read_at(changed),
    )

    assert response.status_code == 200, response.text
    assert response.json()["review_status"] == first["review_status"]
    assert response.json()["version"] == first["version"] + 2
    assert response.json()["updated_by"]["actor"] == "user"
    history = (await client.get(f"/items/{first['id']}/revisions")).json()["items"]
    assert history[0]["change_reason"] == "restored"
    restored = response.json()
    assert (
        await client.post(
            f"/items/{first['id']}/restore", json={"version": 99}, headers=_read_at(restored)
        )
    ).status_code == 404


async def test_an_artifact_goes_back_to_an_earlier_version_with_its_items(
    app: FastAPI, client: AsyncClient
) -> None:
    _project_id, spec = await _ended_project(app, client)
    items = await _items(client, spec["id"])
    await review_item(app, items[0]["id"], ReviewStatus.REJECTED)

    changed = await _spec(client, spec["project_id"])
    response = await client.post(
        f"/artifacts/{spec['id']}/restore",
        json={"version": spec["version"]},
        headers=_read_at(changed),
    )

    restored = response.json()
    assert response.status_code == 200, response.text
    assert restored["version"] == spec["version"] + 2
    assert restored["item_count"] == len(items)
    back = await _items(client, spec["id"])
    assert [item["id"] for item in back] == [item["id"] for item in items]
    assert back[0]["review_status"] == items[0]["review_status"]
    history = (await client.get(f"/artifacts/{spec['id']}/revisions")).json()["items"]
    assert history[0]["change_reason"] == "restored"
    assert (
        await client.post(
            f"/artifacts/{spec['id']}/restore", json={"version": 999}, headers=_read_at(restored)
        )
    ).status_code == 404


async def test_an_artifact_that_does_not_exist_responds_404(client: AsyncClient) -> None:
    await seeded_run(client)

    assert (await client.get(f"/artifacts/{uuid4()}/revisions")).status_code == 404
    assert (
        await client.post(
            f"/artifacts/{uuid4()}/restore", json={"version": 1}, headers={"If-Match": "1"}
        )
    ).status_code == 404
    assert (await client.delete(f"/items/{uuid4()}", headers={"If-Match": "1"})).status_code == 404


# - deleting an item -


async def test_a_deleted_item_leaves_the_lists_and_comes_back_with_a_restore(
    app: FastAPI, client: AsyncClient
) -> None:
    _project_id, spec = await _ended_project(app, client)
    items = await _items(client, spec["id"])
    gone = items[0]

    deleted = await client.delete(f"/items/{gone['id']}", headers=_read_at(gone))

    assert deleted.status_code == 204, deleted.text
    assert (await client.get(f"/items/{gone['id']}")).status_code == 404
    assert gone["id"] not in {item["id"] for item in await _items(client, spec["id"])}
    assert (await _spec(client, spec["project_id"]))["item_count"] == len(items) - 1
    then = await client.get(f"/items/{gone['id']}", params={"version": gone["version"]})
    assert then.json()["content"] == gone["content"]
    history = (await client.get(f"/items/{gone['id']}/revisions")).json()["items"]
    assert history[0]["change_reason"] == "deleted"
    assert history[0]["changed_by"]["actor"] == "user"

    back = await client.post(
        f"/items/{gone['id']}/restore",
        json={"version": gone["version"]},
        headers={"If-Match": str(gone["version"] + 1)},
    )

    assert back.status_code == 200, back.text
    assert back.json()["version"] == gone["version"] + 2, "a delete and a restore are two versions"
    assert gone["id"] in {item["id"] for item in await _items(client, spec["id"])}
