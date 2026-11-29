"""A value that a model writes outside a closed list of the definition does not fail the run."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest

import khoailanggraph.llm.factory as llm_factory
from support.fake_data import DemoData
from test_api_executor import API, _send, _thread, app, client

if TYPE_CHECKING:
    from collections.abc import Iterator

    from httpx import AsyncClient

__all__ = ["app", "client"]


class _SettledByTheUser(DemoData):
    """An analyst that names the way a conflict was settled in words of its own."""

    method = "user_decision"
    written = 0

    def AnalystOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
        draft = dict(DemoData.AnalystOutput(system, user, call_number))
        for conflict in draft.get("conflicts", []):
            conflict.update(
                status="resolved",
                resolution="The user settled it.",
                resolution_strategy=self.method,
            )
            self.written += 1
        return draft


@pytest.fixture
def model() -> Iterator[_SettledByTheUser]:
    data = _SettledByTheUser()
    llm_factory.reset_model_cache()
    with patch.object(llm_factory, "make_demo_data", lambda _name: data):
        yield data
    llm_factory.reset_model_cache()


@pytest.mark.parametrize(
    ("said", "stored"), [("user_decision", None), ("compromise", "compromise")]
)
async def test_a_conflict_keeps_only_a_method_of_the_list(
    client: AsyncClient, model: _SettledByTheUser, said: str, stored: str | None
) -> None:
    model.method = said
    thread_id = await _thread(client)

    run = (await _send(client, thread_id, []))["run"]

    ended = (await client.get(f"{API}/runs/{run['id']}")).json()
    assert ended["status"] == "succeeded", ended["error"]
    assert model.written
    listed = await client.get(f"{API}/projects/{ended['project_id']}/items", params={"limit": 200})
    conflicts = [item for item in listed.json()["items"] if item["kind"] == "conflict"]
    assert conflicts
    assert {item["content"]["resolution_strategy"] for item in conflicts} == {stored}
