"""Every error code is defined once: the registry, the tables of the documentation and the answers
of the API agree, and no code is written by hand outside the registry."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from httpx import ASGITransport, AsyncClient

from khoailanggraph.api.errors import BLANK_PROBLEM_TYPE, problem_body
from khoailanggraph.main import create_app
from khoailanggraph.shared.types import errors
from khoailanggraph.shared.types.errors import ERRORS, AppError, ErrorCode, Layer
from support.params import as_params
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import Callable

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC = REPO_ROOT / "backend" / "src" / "khoailanggraph"
REGISTRY = SRC / "shared" / "types" / "errors.py"
API_DOC = REPO_ROOT / "docs" / "API.md"
RUNTIME_DOC = REPO_ROOT / "docs" / "architecture" / "runtime.md"

# A row of a table of codes: `| <status> | `<code>` | ... |` or `| `<code>` | ... |`.
HTTP_ROW = re.compile(r"^\| (\d{3}) \| `([a-z_]+)` \|", re.MULTILINE)
CODE_ROW = re.compile(r"^\| `([a-z_]+)` \|", re.MULTILINE)
# Places that write an error code by hand instead of naming it in the registry.
HAND_WRITTEN = re.compile(r'error_code\s*=\s*"|"code":\s*"|RunLimitError\(\s*"')


def _section(text: str, start: str, end: str) -> str:
    return text[text.index(start) : text.index(end, text.index(start))]


def _codes_of(layer: Layer) -> set[str]:
    return {str(code) for code, spec in ERRORS.items() if layer in spec.layers}


def test_the_http_table_of_the_api_lists_every_http_code_with_its_status() -> None:
    table = _section(API_DOC.read_text(encoding="utf-8"), "### Errors", "`run.error.code`")

    documented = {code: int(status) for status, code in HTTP_ROW.findall(table)}

    assert documented == {
        str(code): spec.http_status
        for code, spec in ERRORS.items()
        if Layer.HTTP in spec.layers and spec.http_status is not None
    }


def test_the_run_tables_list_every_code_a_run_fails_with() -> None:
    api = _section(API_DOC.read_text(encoding="utf-8"), "| `run.error.code` |", "\n\n")
    runtime = _section(RUNTIME_DOC.read_text(encoding="utf-8"), "### Failures", "### Cancellation")

    assert set(CODE_ROW.findall(api)) - {"run.error.code"} == _codes_of(Layer.RUN)
    assert set(CODE_ROW.findall(runtime)) == _codes_of(Layer.RUN)


def test_an_http_code_has_a_status_and_every_code_a_title() -> None:
    assert all(spec.title for spec in ERRORS.values())
    assert all(ERRORS[ErrorCode(code)].http_status for code in _codes_of(Layer.HTTP))
    assert set(ERRORS) == set(ErrorCode)


@dataclass(frozen=True)
class HelperCase:
    name: str
    make: Callable[[], AppError]
    code: ErrorCode
    pending: str | None = None


HELPER_CASES = [
    HelperCase("not found", lambda: errors.not_found("x"), ErrorCode.NOT_FOUND),
    HelperCase(
        "validation failed", lambda: errors.validation_failed("x"), ErrorCode.VALIDATION_FAILED
    ),
    HelperCase("fields invalid", lambda: errors.fields_invalid([]), ErrorCode.VALIDATION_FAILED),
    HelperCase(
        "field invalid",
        lambda: errors.field_invalid(field="f", message="m"),
        ErrorCode.VALIDATION_FAILED,
    ),
    HelperCase("invalid state", lambda: errors.invalid_state("x"), ErrorCode.INVALID_STATE),
    HelperCase("invalid request", lambda: errors.invalid_request("x"), ErrorCode.INVALID_REQUEST),
    HelperCase(
        "version conflict", lambda: errors.version_conflict("x"), ErrorCode.VERSION_CONFLICT
    ),
    HelperCase("forbidden", lambda: errors.forbidden("x"), ErrorCode.FORBIDDEN),
    HelperCase("unauthenticated", errors.unauthenticated, ErrorCode.UNAUTHENTICATED),
    HelperCase(
        "run already active",
        lambda: errors.run_already_active("x"),
        ErrorCode.RUN_ALREADY_ACTIVE,
    ),
    HelperCase(
        "idempotency conflict",
        lambda: errors.idempotency_conflict("x"),
        ErrorCode.IDEMPOTENCY_CONFLICT,
    ),
]


@pytest.mark.parametrize("case", as_params(HELPER_CASES))
def test_a_helper_gives_the_code_it_is_named_after(case: HelperCase) -> None:
    assert case.make().code == case.code


def test_a_field_problem_names_its_field() -> None:
    error = errors.field_invalid(field="title", message="Enter a title.")

    assert problem_body(error)["errors"] == [{"field": "title", "message": "Enter a title."}]


@pytest.mark.parametrize(
    ("base_url", "expected"),
    [
        pytest.param(None, BLANK_PROBLEM_TYPE, id="no base"),
        pytest.param(
            "https://docs.example/problems/",
            "https://docs.example/problems/not_found",
            id="with a base",
        ),
    ],
)
def test_the_type_of_an_error_is_the_base_followed_by_the_code(
    base_url: str | None, expected: str
) -> None:
    body = problem_body(errors.not_found("The item does not exist."), base_url)

    assert body["type"] == expected
    assert (body["status"], body["code"], body["title"]) == (404, "not_found", "Not found")


async def test_an_error_nobody_caught_is_an_internal_error_with_no_detail() -> None:
    app = create_app(
        make_settings(
            database_url="sqlite+aiosqlite:///:memory:",
            problem_type_base_url="https://docs.example/problems/",
        )
    )

    @app.get("/boom")
    async def boom() -> None:
        msg = "a secret of the server"
        raise RuntimeError(msg)

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.get("/boom")

    assert response.status_code == 500
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json() == {
        "type": "https://docs.example/problems/internal_error",
        "title": "Internal error",
        "status": 500,
        "code": "internal_error",
    }


async def test_a_code_that_only_a_run_has_is_an_internal_error_of_a_request() -> None:
    app = create_app(make_settings(database_url="sqlite+aiosqlite:///:memory:"))

    @app.get("/boom")
    async def boom() -> None:
        raise AppError(ErrorCode.REFUSED, "The model refused to answer.")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.get("/boom")

    assert (response.status_code, response.json()["code"]) == (500, "internal_error")
    assert "detail" not in response.json()


def test_no_module_writes_an_error_code_by_hand() -> None:
    found = [
        f"{path.relative_to(SRC)}:{number}"
        for path in sorted(SRC.rglob("*.py"))
        if path != REGISTRY
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if HAND_WRITTEN.search(line)
    ]

    assert found == []
