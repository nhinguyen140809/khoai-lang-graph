#!/usr/bin/env python
"""Send the messages of `evals/assistant_messages.json` to the assistant and say how many it answers
as it should, so that a change of its prompt or of its tools can be compared.

    uv run python scripts/measure_assistant.py               # each message once
    uv run python scripts/measure_assistant.py --trials 3    # each message three times
    uv run python scripts/measure_assistant.py --only open_item open_document

The sample project is written to a database of its own, which is deleted at the end, and the tools
read it there. The model is called two or three times for each message. Four things are counted:

- kind: the message goes where `kind` says
- reads: every tool of `reads` was used; the key beside a tool is one that finds the answer
- words: the answer matches each pattern of `says` and none of `never_says`
- commands: the answer gives the client exactly the commands of `commands`

What an entry leaves out is not judged.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from contextlib import asynccontextmanager
from dataclasses import dataclass, fields
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Any

from structlog.testing import capture_logs

import khoailanggraph.composition.table_registry  # noqa: F401 - registers every table
from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.accounts.infrastructure.tables import UserRow
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.modules.assistant.infrastructure.service import Asked, decide
from khoailanggraph.modules.model_access.adapters import load_registry, model_clients
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.projects.infrastructure.tables import ProjectRow
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.threads import MessageAuthor, ThreadSnapshot
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow, ThreadRow
from khoailanggraph.modules.trace_links.infrastructure.tables import TraceLinkRow
from khoailanggraph.modules.workflow.domain.run_config import RunConfig
from khoailanggraph.shared.database.db import ensure_schema, make_async_engine, make_session_factory
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.settings.database import DatabaseSettings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Mapping, Sequence
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

    from khoailanggraph.composition.settings import Settings

MESSAGES = Path(__file__).parent.parent / "evals" / "assistant_messages.json"
MESSAGES_AT_ONCE = 4
# What the assistant logs when a call fails; it then hands the message to the workflow.
FAILURE_LOG = "assistant decision failed"


@dataclass(frozen=True)
class Message:
    """One entry of the file, with the answer that it should get."""

    key: str
    message: str
    kind: str
    history: Sequence[str] = ()
    reads: Sequence[tuple[str, str | None]] = ()
    says: Sequence[str] = ()
    never_says: Sequence[str] = ()
    commands: Sequence[str] | None = None


@dataclass(frozen=True)
class Answer:
    """What the assistant did with a message."""

    kind: str
    text: str = ""
    tools: tuple[str, ...] = ()
    commands: tuple[str, ...] = ()


@dataclass(frozen=True)
class Verdict:
    """Which parts of an answer are right."""

    kind: bool
    reads: bool
    words: bool
    commands: bool


PARTS = [part.name for part in fields(Verdict)]


@dataclass(frozen=True)
class SampleProject:
    """The sample project in its database, with a thread for each message."""

    sessions: async_sessionmaker[AsyncSession]
    project_id: ProjectId
    thread_ids: Mapping[str, ThreadId]


def read_file() -> tuple[dict[str, Any], list[Message]]:
    data = json.loads(MESSAGES.read_text(encoding="utf-8"))
    return data["project"], [Message(**entry) for entry in data["messages"]]


def judge(message: Message, answer: Answer) -> Verdict:
    def found(pattern: str) -> bool:
        return re.search(pattern, answer.text, re.IGNORECASE) is not None

    return Verdict(
        kind=answer.kind == message.kind,
        reads={tool for tool, _key in message.reads} <= set(answer.tools),
        words=all(map(found, message.says)) and not any(map(found, message.never_says)),
        commands=message.commands is None or sorted(message.commands) == sorted(answer.commands),
    )


@asynccontextmanager
async def sample_project(
    project: Mapping[str, Any], messages: Sequence[Message]
) -> AsyncIterator[SampleProject]:
    """The project of the file in a new database, which is deleted afterwards."""
    with TemporaryDirectory() as folder:
        url = f"sqlite+aiosqlite:///{Path(folder) / 'assistant.db'}"
        engine = make_async_engine(DatabaseSettings(database_url=url))
        try:
            await ensure_schema(engine)
            sessions = make_session_factory(engine)
            async with sessions() as session:
                project_id, thread_ids = await _write(session, project, messages)
                await session.commit()
            yield SampleProject(sessions, project_id, thread_ids)
        finally:
            await engine.dispose()


async def _write(
    session: AsyncSession, project: Mapping[str, Any], messages: Sequence[Message]
) -> tuple[ProjectId, dict[str, ThreadId]]:
    user = UserRow(id=new_id(), email="sample@example.com", display_name="Sample")
    session.add(user)
    await session.flush()
    row = ProjectRow(id=new_id(), owner_id=user.id, name=project["name"])
    session.add(row)
    await session.flush()
    threads = {
        message.key: ThreadRow(id=new_id(), project_id=row.id, created_by=user.id)
        for message in messages
    }
    session.add_all(threads.values())
    await session.flush()
    _write_run(session, user.id, row.id, next(iter(threads.values())).id)
    for message in messages:
        _write_history(session, threads[message.key].id, message.history)
    await _write_documents(session, row.id, project)
    return ProjectId(row.id), {key: ThreadId(thread.id) for key, thread in threads.items()}


def _write_run(session: AsyncSession, user_id: UUID, project_id: UUID, thread_id: UUID) -> None:
    session.add(
        RunRow(
            thread_id=thread_id,
            project_id=project_id,
            number=1,
            started_by=user_id,
            workflow_name="requirements_engineering",
            workflow_version=2,
            status=RunStatus.SUCCEEDED,
            current_stage="validation",
            run_config_json=b"{}",
        )
    )


def _write_history(session: AsyncSession, thread_id: UUID, history: Sequence[str]) -> None:
    """The earlier lines, each written as `user: ...` or `<role of the agent>: ...`."""
    for sequence, line in enumerate(history, start=1):
        who, _, content = line.partition(": ")
        is_user = who == MessageAuthor.USER
        session.add(
            MessageRow(
                thread_id=thread_id,
                sequence=sequence,
                author=MessageAuthor.USER if is_user else MessageAuthor.AGENT,
                agent_role=None if is_user else who,
                content=content,
            )
        )


async def _write_documents(
    session: AsyncSession, project_id: UUID, project: Mapping[str, Any]
) -> None:
    ids: dict[str, UUID] = {}
    for document in project["documents"]:
        artifact = ArtifactRow(
            id=new_id(),
            project_id=project_id,
            kind=document["kind"],
            title=document["title"],
            content_json=json_bytes(document["content"]),
        )
        session.add(artifact)
        await session.flush()
        for position, item in enumerate(document["items"]):
            ids[item["key"]] = new_id()
            session.add(
                ArtifactItemRow(
                    id=ids[item["key"]],
                    artifact_id=artifact.id,
                    project_id=project_id,
                    kind=item["kind"],
                    key=item["key"],
                    position=position,
                    content_json=json_bytes(item["content"]),
                )
            )
    for link_type, source, target in project["links"]:
        session.add(
            TraceLinkRow(
                project_id=project_id,
                link_type=link_type,
                source_item_id=ids[source],
                target_item_id=ids[target],
                target_version=1,
            )
        )


# The sample message is not posted to its thread, so every message of the thread came before it.
AFTER_EVERY_MESSAGE = sys.maxsize


async def _thread_snapshot(session: AsyncSession, thread_id: ThreadId) -> ThreadSnapshot:
    """The thread of the sample, as the assistant is told of it."""
    row = await session.get_one(ThreadRow, thread_id)
    return ThreadSnapshot(id=ThreadId(row.id), project_id=ProjectId(row.project_id))


async def ask(sample: SampleProject, message: Message, settings: Settings) -> Answer:
    """The answer of the assistant to one message."""
    async with sample.sessions() as session:
        owner_id = (await session.get_one(ProjectRow, sample.project_id)).owner_id
        project = await projects_facade(session).open_project(sample.project_id, owner_id)
        outcome = await decide(
            session,
            Asked(
                project=project,
                thread=await _thread_snapshot(session, sample.thread_ids[message.key]),
                content=message.message,
                message_sequence=AFTER_EVERY_MESSAGE,
                user_id=project.owner_id,
                settings=settings.runs,
                usage=settings.usage,
                limits=settings.assistant,
                clients=model_clients(load_registry(settings.llm), settings.llm),
                run_config=RunConfig(models={}, review_checkpoints=[]),
            ),
        )
    return Answer(
        kind=outcome.decision.kind,
        text=outcome.decision.text,
        tools=tuple(tool for tool, _key in outcome.reads.calls),
        commands=tuple(command.command for command in outcome.decision.commands),
    )


async def measure(
    trials: int, settings: Settings, only: Sequence[str] | None = None
) -> list[tuple[Message, list[Answer]]]:
    project, messages = read_file()
    if only is not None:
        messages = [message for message in messages if message.key in only]
    room = asyncio.Semaphore(MESSAGES_AT_ONCE)

    async def in_turn(sample: SampleProject, message: Message) -> Answer:
        async with room:
            return await ask(sample, message, settings)

    async with sample_project(project, messages) as sample:
        answers = await asyncio.gather(
            *(in_turn(sample, message) for message in messages for _ in range(trials))
        )
    return [
        (message, answers[index * trials : (index + 1) * trials])
        for index, message in enumerate(messages)
    ]


def report(results: Sequence[tuple[Message, Sequence[Answer]]]) -> None:
    """One line for each message, and under it each answer that is wrong in some part."""
    row = "{:<28}" + "{:>10}" * len(PARTS)
    print(row.format("message", *PARTS))
    all_verdicts: list[Verdict] = []
    for message, answers in results:
        verdicts = [judge(message, answer) for answer in answers]
        all_verdicts += verdicts
        print(row.format(message.key, *_counts(verdicts)))
        for answer, verdict in zip(answers, verdicts, strict=True):
            wrong = [part for part in PARTS if not getattr(verdict, part)]
            if wrong:
                used = ", ".join(answer.tools) or "no tool"
                print(f"    wrong {', '.join(wrong)}: {answer.kind}, {used}, {answer.commands}")
                print(f"      {' '.join(answer.text.split())}")
    print(row.format("all", *_counts(all_verdicts)))


def _counts(verdicts: Sequence[Verdict]) -> list[str]:
    return [f"{sum(getattr(v, part) for v in verdicts)}/{len(verdicts)}" for part in PARTS]


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--trials", type=int, default=1, help="how often each message is sent")
    keys = [message.key for message in read_file()[1]]
    parser.add_argument("--only", nargs="+", choices=keys, metavar="KEY", help="these messages")
    options = parser.parse_args()
    with capture_logs() as logs:
        results = asyncio.run(measure(options.trials, get_settings(), options.only))
    report(results)
    failures = [entry for entry in logs if str(entry["event"]).startswith(FAILURE_LOG)]
    for entry in failures:
        print(f"failed, and so counted as sent to the workflow: {entry.get('error')}")


if __name__ == "__main__":
    main()
