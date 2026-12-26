"""What each step sends to the model: its instructions, its context and the form of its answer.

The files of `model_requests/` show what is sent now; they do not say that it is right. A refactor
leaves them as they are. A change of a prompt, a context or an output model changes them in the
same commit: run this file with `--update-snapshots` and read the diff.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

import khoailanggraph.modules.model_access.infrastructure.factory as llm_factory
from support import snapshots
from support.api_helpers import seeded_run
from support.compiled_graphs import compiled_requirements_graph
from support.fake_llm import FakeChatModel
from support.run_context import fake_run_context
from support.whole_run import AsksNothing, whole_run_state

if TYPE_CHECKING:
    from collections.abc import Sequence

    import pytest
    from httpx import AsyncClient
    from langchain_core.messages import BaseMessage


FOLDER = Path(__file__).parent / "model_requests"
ASSISTANT = "AssistantStep"


def _text_of(messages: Sequence[BaseMessage], schema: dict[str, Any]) -> str:
    parts = [f"===== {message.type} =====\n{message.content}" for message in messages]
    form = json.dumps(schema, indent=2, ensure_ascii=False)
    return "\n\n".join([*parts, f"===== form of the answer =====\n{form}"]) + "\n"


def _record(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """The first request of each kind from now on, by the name of the answer it asks for."""
    requests: dict[str, str] = {}
    answer = FakeChatModel._generate  # noqa: SLF001 - the one place that every request passes

    def recorded(self: FakeChatModel, messages: Sequence[BaseMessage], **kwargs: Any) -> Any:
        schema = self._bound_schema
        assert schema is not None
        if schema.__name__ not in requests:
            requests[schema.__name__] = _text_of(messages, schema.model_json_schema())
        return answer(self, messages, **kwargs)

    monkeypatch.setattr(FakeChatModel, "_generate", recorded)
    return requests


def _check(folder: Path, requests: dict[str, str], request: pytest.FixtureRequest) -> None:
    if request.config.getoption(snapshots.UPDATE_OPTION):
        snapshots.write(folder, requests)

    changed = snapshots.differences(folder, requests)

    assert not changed, (
        "The requests to the model changed. When this is on purpose, run this file with "
        f"{snapshots.UPDATE_OPTION} and read the diff.\n\n" + "\n\n".join(changed)
    )


def test_what_the_workflow_sends_to_the_model_changes_only_on_purpose(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    monkeypatch.setattr(llm_factory, "make_demo_data", lambda _name: AsksNothing())
    requests = _record(monkeypatch)

    final = compiled_requirements_graph().invoke(whole_run_state(), context=fake_run_context())

    assert final["status"] == "succeeded", final.get("error")
    _check(FOLDER / "requirements_engineering", requests, request)


async def test_what_the_assistant_sends_to_the_model_changes_only_on_purpose(
    file_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> None:
    _project_id, thread_id = await seeded_run(file_client)
    requests = _record(monkeypatch)

    sent = await file_client.post(
        f"/threads/{thread_id}/messages", json={"content": "What does REQ-001 say?"}
    )

    assert sent.status_code == 201, sent.text
    _check(FOLDER / "assistance", {ASSISTANT: requests[ASSISTANT]}, request)
