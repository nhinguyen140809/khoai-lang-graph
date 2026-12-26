"""Phase documents gate: upload, list, read, version, soft delete (§5)."""

from __future__ import annotations

import json
from pathlib import Path
from tempfile import gettempdir
from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import select

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.documents.infrastructure.document_files import DOCUMENT_FILES_JOB
from khoailanggraph.shared.http.state.app_state import session_factory_of
from khoailanggraph.shared.jobs.models import JobRow
from support.app import open_app
from support.documents import pdf_of
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

TEST_DB = Path(gettempdir()) / "khoailang-white-box-documents.db"
TEST_STORE = Path(gettempdir()) / "khoailang-documents-test"
REGISTER = {"email": "documents@example.com", "password": "secret12", "display_name": "Docs"}


@pytest.fixture
async def app() -> AsyncIterator[FastAPI]:
    TEST_DB.unlink(missing_ok=True)
    settings = make_settings(
        database_url=f"sqlite+aiosqlite:///{TEST_DB}",
        documents_dir=TEST_STORE,
        max_upload_size="1MB",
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


@pytest.fixture
async def project_id(client: AsyncClient) -> str:
    await client.post("/auth/register", json=REGISTER)
    await client.post("/auth/login", json={"email": REGISTER["email"], "password": "secret12"})
    created = await client.post(
        "/projects",
        json={"name": "Mentor platform", "description": None, "output_language": "en"},
    )
    return str(created.json()["id"])


async def upload(
    client: AsyncClient, project: str, name: str, content: bytes | str, **fields: str
) -> Response:
    payload = content.encode("utf-8") if isinstance(content, str) else content
    files = {"file": (name, payload, "text/plain")}
    return await client.post(f"/projects/{project}/documents", files=files, data=fields)


async def test_upload_txt_round_trip(client: AsyncClient, project_id: str) -> None:
    text = "61% said they would stop using a tool that needs more than a few taps."
    response = await upload(client, project_id, "survey.txt", text, title="Student survey")
    assert response.status_code == 201, response.text
    body = response.json()
    assert response.headers["location"] == f"{V1_PREFIX}/documents/{body['id']}"
    assert body["format"] == "txt"
    assert body["latest_version"] == 1
    assert body["text"] == text
    assert "storage_key" not in body

    detail = await client.get(f"/documents/{body['id']}")
    assert detail.status_code == 200
    assert detail.json()["text"] == text
    assert [v["version"] for v in detail.json()["versions"]] == [1]


async def test_each_format_extracts_text(client: AsyncClient, project_id: str) -> None:
    html = "<script>alert(1)</script><main><p>Commuters circle the lots nightly.</p></main>"
    assert (await upload(client, project_id, "thread.html", html)).json()[
        "text"
    ] == "Commuters circle the lots nightly."

    markdown = "## Needs\n- fast booking\n- privacy"
    text_md = (await upload(client, project_id, "notes.md", markdown)).json()["text"]
    assert text_md == markdown

    data = '{"quote": "mentors cap hours weekly", "n": 240}'
    text_json = (await upload(client, project_id, "data.json", data)).json()["text"]
    assert text_json == '{\n  "quote": "mentors cap hours weekly",\n  "n": 240\n}'


async def test_rejects_unsupported_format_and_oversize(
    client: AsyncClient, project_id: str
) -> None:
    refused = await upload(client, project_id, "setup.exe", b"MZ...")
    assert refused.status_code == 422
    assert refused.json()["code"] == "unsupported_format"

    huge = await upload(client, project_id, "big.txt", b"a" * (1024 * 1024 + 2))
    assert huge.status_code == 422
    assert huge.json()["code"] == "too_large"


async def test_new_version_appends_and_old_text_stays(client: AsyncClient, project_id: str) -> None:
    first = (await upload(client, project_id, "survey.txt", "first words")).json()
    second = await upload(
        client, project_id, "survey.txt", "second words", first_version_id=first["id"]
    )
    assert second.status_code == 201
    assert second.json()["latest_version"] == 2
    assert second.json()["text"] == "second words"
    assert [v["version"] for v in second.json()["versions"]] == [1, 2]

    pinned = await client.get(f"/documents/{first['id']}", params={"version": 1})
    assert pinned.json()["text"] == "first words"


async def test_list_is_newest_first_and_soft_delete(client: AsyncClient, project_id: str) -> None:
    first = (await upload(client, project_id, "a.txt", "one")).json()
    await upload(client, project_id, "b.txt", "two")

    listed = await client.get(f"/projects/{project_id}/documents")
    body = listed.json()
    assert listed.status_code == 200
    assert [doc["filename"] for doc in body["items"]] == ["b.txt", "a.txt"]
    assert body["next_cursor"] is None

    gone = await client.delete(f"/documents/{first['id']}")
    assert gone.status_code == 204
    missing = await client.get(f"/documents/{first['id']}")
    assert missing.status_code == 404
    after_delete = await client.get(f"/projects/{project_id}/documents")
    assert [doc["filename"] for doc in after_delete.json()["items"]] == ["b.txt"]


async def test_uploaded_text_is_capped_at_the_length_of_the_settings(
    client: AsyncClient, project_id: str
) -> None:
    """The extraction cap of the contract: the mining stage quotes from a
    bounded text, and a book-sized upload cannot blow up a run."""
    uploaded = (await upload(client, project_id, "book.txt", "word " * 9000)).json()

    assert len(uploaded["text"]) == get_settings().storage.max_document_chars


async def test_a_document_of_another_users_project_is_a_document_that_does_not_exist(
    app: FastAPI, client: AsyncClient, project_id: str
) -> None:
    """The answer names the document, as for an id that was never used, so it does not tell that
    the project of the document exists."""
    created = await upload(client, project_id, "survey.txt", "words")
    stranger = {"email": "stranger@example.com", "password": "secret12", "display_name": "S"}
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as other:
        await other.post("/auth/register", json=stranger)
        await other.post("/auth/login", json={"email": stranger["email"], "password": "secret12"})
        response = await other.get(f"/documents/{created.json()['id']}")

    assert response.status_code == 404
    assert response.json()["detail"] == "The document does not exist."


async def test_version_0_is_a_version_that_does_not_exist(
    client: AsyncClient, project_id: str
) -> None:
    created = await upload(client, project_id, "survey.txt", "words")

    response = await client.get(f"/documents/{created.json()['id']}", params={"version": 0})

    assert response.status_code == 404
    assert response.json()["detail"] == "Version 0 does not exist."


async def test_a_blank_title_keeps_the_title_that_the_document_has(
    client: AsyncClient, project_id: str
) -> None:
    created = await upload(client, project_id, "survey.txt", "one", title="   ")
    renamed = await upload(client, project_id, "survey.txt", "two", title="Survey of mentors")
    second = await upload(
        client, project_id, "survey.txt", "three", title="", first_version_id=renamed.json()["id"]
    )

    assert created.json()["title"] == "survey.txt"
    assert second.json()["title"] == "Survey of mentors"


async def test_a_binary_file_with_the_extension_of_a_text_format_is_refused(
    client: AsyncClient, project_id: str
) -> None:
    """The extension is chosen by the sender; the bytes tell what the file is."""
    refused = await upload(client, project_id, "notes.txt", b"MZ\x90\x00\x03\x00\x00\x00")

    assert refused.status_code == 422
    assert refused.json()["code"] == "unsupported_format"
    assert refused.json()["detail"] == "The file is not a txt file."


async def test_a_new_version_of_another_format_than_its_document_is_refused(
    client: AsyncClient, project_id: str
) -> None:
    """The format of a document is the one of its first file, and its text is read by it."""
    first = (await upload(client, project_id, "survey.md", "# Survey")).json()

    refused = await upload(
        client, project_id, "survey.json", '{"a": 1}', first_version_id=first["id"]
    )

    assert refused.status_code == 422
    assert refused.json()["code"] == "unsupported_format"
    assert refused.json()["detail"] == "A new version of this document is a md file."
    stored = await client.get(f"/documents/{first['id']}")
    assert stored.json()["latest_version"] == 1


async def test_a_pdf_upload_keeps_the_text_of_its_pages(
    client: AsyncClient, project_id: str
) -> None:
    response = await upload(
        client, project_id, "survey.pdf", pdf_of(["Students stop after a week"])
    )

    assert response.status_code == 201, response.text
    assert response.json()["format"] == "pdf"
    assert response.json()["text"] == "Students stop after a week"


async def test_a_damaged_pdf_upload_is_refused_as_unreadable(
    client: AsyncClient, project_id: str
) -> None:
    response = await upload(client, project_id, "survey.pdf", b"%PDF-1.4\nnot a body")

    assert response.status_code == 422
    assert response.json()["code"] == "unsupported_format"
    assert response.json()["detail"] == "The pdf file could not be read."


async def test_deleting_a_project_queues_the_deletion_of_the_files_of_its_documents(
    app: FastAPI, client: AsyncClient, project_id: str
) -> None:
    uploaded = (await upload(client, project_id, "survey.txt", "Students want fewer taps.")).json()
    stored = {path.name for path in TEST_STORE.rglob("*") if path.is_file()}

    deleted = await client.delete(f"/projects/{project_id}")

    async with session_factory_of(app)() as session:
        queued = (
            await session.scalars(select(JobRow).where(JobRow.kind == DOCUMENT_FILES_JOB))
        ).all()
    assert deleted.status_code == 204
    assert [set(json.loads(job.payload_json)["keys"]) <= stored for job in queued] == [True]
    assert (await client.get(f"/documents/{uploaded['id']}")).status_code == 404
    assert (await client.get(f"/projects/{project_id}")).status_code == 404
