"""A user story belongs to the epic it was written for: the epic is its parent item, a rework
keeps or moves it, what the user placed stays, and an epic that holds no story is asked about and
then listed.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import nodes, views
from khoailanggraph.agents.requirements_engineering import validation as checks
from khoailanggraph.agents.requirements_engineering.outputs import NewBacklogItem
from khoailanggraph.features.artifacts import editing
from khoailanggraph.features.artifacts.models import ArtifactItemRow, ItemRevisionRow
from khoailanggraph.features.artifacts.service import SqlArtifactSink
from khoailanggraph.platform.db import make_sync_session_factory
from khoailanggraph.platform.origin import Origin
from support.fake_data import DemoData
from support.in_memory_sinks import InMemoryArtifactSink
from test_api_executor import _send, _thread, app, client
from test_validation_rules import _issues_of, _run, _validations

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient

__all__ = ["app", "client"]


def _fields(ref: str, title: str, kind: str, **more: Any) -> dict[str, Any]:
    story = kind == "user_story"
    return {
        "ref": ref,
        "item_type": kind,
        "title": title,
        "as_a": "barista" if story else None,
        "i_want": title if story else None,
        "so_that": "the shop runs" if story else None,
        "acceptance_criteria": [{"given": "an order", "when": "it is sent", "then": "it shows"}],
        "priority": "must",
        "story_points": 2 if story else None,
        "derived_from": ["REQ-001"],
        "depends_on": [],
        **more,
    }


def _epic(ref: str, title: str, **more: Any) -> NewBacklogItem:
    return NewBacklogItem.model_validate(_fields(ref, title, "epic", **more))


def _story(ref: str, title: str, **more: Any) -> NewBacklogItem:
    return NewBacklogItem.model_validate(_fields(ref, title, "user_story", **more))


class _Backlog:
    """A backlog in the memory store, written answer by answer."""

    def __init__(self) -> None:
        self.sink = InMemoryArtifactSink()
        spec = self.sink.create_artifact(
            "p1",
            "requirement_specification",
            title="Spec",
            content={"purpose": "P", "scope": "S", "out_of_scope": [], "definitions": []},
        )
        requirement = self.sink.add_item(
            spec["artifact_id"],
            "spec_requirement",
            {
                "title": "Orders",
                "statement": "The system shall take orders.",
                "type": "functional",
                "quality_category": None,
                "priority": "must",
                "rationale": "Asked.",
                "acceptance_criteria": ["It does."],
                "fit_criterion": None,
                "verification_method": "test",
            },
            ref="R1",
        )
        self.requirement = dict(requirement)
        self.record = self.sink.create_artifact(
            "p1",
            "product_backlog",
            title="Product backlog",
            content={"product_goal": "G", "prioritization_notes": "N", "definition_of_done": []},
        )

    def write(self, *drafts: NewBacklogItem) -> None:
        artifact = str(self.record["artifact_id"])
        nodes._write_backlog_items(
            self.sink,
            artifact,
            list(drafts),
            self.live(),
            {"REQ-001": self.requirement},
        )
        nodes._settle_epics(self.sink, "p1")

    def live(self) -> list[Any]:
        record = self.sink.read_artifact("p1", "product_backlog")
        return nodes.live_items(self.sink, record)

    def epics_of(self) -> dict[str, str | None]:
        """The title of each live story with the title of its epic."""
        items = self.live()
        titles = {item["key"]: str(item["content"]["title"]) for item in items}
        return {
            str(item["content"]["title"]): titles.get(item.get("parent", ""))
            for item in items
            if item["content"]["item_type"] == "user_story"
        }

    def item(self, title: str) -> Any:
        return next(item for item in self.live() if item["content"]["title"] == title)

    def notes(self) -> str:
        return "\n".join(str(note.get("text")) for note in self.sink.notes)


def test_a_story_is_written_into_its_epic_wherever_the_answer_lists_it() -> None:
    backlog = _Backlog()

    backlog.write(
        _story("S1", "Take an order", epic="E1"),
        _epic("E1", "Counter"),
        _story("S2", "Print the day", epic=None),
    )

    assert backlog.epics_of() == {"Take an order": "Counter", "Print the day": None}
    story, epic = backlog.item("Take an order"), backlog.item("Counter")
    assert story["parent"] == epic["key"]
    assert story["version"] == 1, "writing a story into its epic is one write"
    assert f'"epic": "{epic["key"]}"' in views.prompt_views(backlog.live())


def test_a_rework_keeps_moves_or_takes_a_story_out_of_its_epic() -> None:
    backlog = _Backlog()
    backlog.write(_epic("E1", "Counter"), _epic("E2", "Bar"), _story("S1", "Send", epic="E1"))
    counter, bar = backlog.item("Counter")["key"], backlog.item("Bar")["key"]
    key = backlog.item("Send")["key"]

    backlog.write(_story(key, "Send"))  # says nothing about its epic
    assert backlog.epics_of() == {"Send": "Counter"}
    assert backlog.item("Send")["version"] == 1

    backlog.write(_story(key, "Send", epic=counter))  # where it is already
    assert backlog.item("Send")["version"] == 1

    before = backlog.live()
    backlog.write(_story(key, "Send", epic=bar))
    assert backlog.epics_of() == {"Send": "Bar"}
    assert backlog.item("Send")["version"] == 2
    changed, _standing = nodes._changes(before, backlog.live(), {})
    assert key in changed, "a move is a change a request of the user can claim"
    moved = backlog.item("Send")
    assert nodes._fingerprint(moved) != nodes._fingerprint(
        next(item for item in before if item["key"] == key)
    ), "the next check reads it as changed"

    backlog.write(_story(key, "Send", epic="none"))
    assert backlog.epics_of() == {"Send": None}


def test_a_name_that_is_no_epic_places_nothing_and_is_said() -> None:
    backlog = _Backlog()
    backlog.write(_story("S1", "Send"))
    other = backlog.item("Send")["key"]

    backlog.write(_story("S2", "Take", epic=other), _story("S3", "Void", epic="EP-999"))

    assert backlog.epics_of() == {"Send": None, "Take": None, "Void": None}
    assert f"not put in {other}: the backlog has no such epic" in backlog.notes()
    assert "not put in EP-999" in backlog.notes()


def test_the_stories_follow_the_epic_that_replaces_theirs() -> None:
    backlog = _Backlog()
    backlog.write(_epic("E1", "Counter"), _story("S1", "Send", epic="E1"))
    old = backlog.item("Counter")["key"]

    backlog.write(_epic("E9", "Front desk", supersedes=[old]))

    assert backlog.epics_of() == {"Send": "Front desk"}


def test_a_story_that_replaces_another_stays_in_its_epic() -> None:
    backlog = _Backlog()
    backlog.write(_epic("E1", "Counter"), _story("S1", "Send", epic="E1"))
    old = backlog.item("Send")["key"]

    backlog.write(_story("S9", "Send to the bar", supersedes=[old]))

    assert backlog.epics_of() == {"Send to the bar": "Counter"}


def test_no_story_stays_in_an_epic_that_was_taken_out() -> None:
    backlog = _Backlog()
    backlog.write(_epic("E1", "Counter"), _story("S1", "Send", epic="E1"))

    backlog.sink.mark_item_superseded(backlog.item("Counter")["item_id"])
    nodes._settle_epics(backlog.sink, "p1")

    assert backlog.epics_of() == {"Send": None}


def test_a_story_the_user_placed_stays_there_and_it_is_said() -> None:
    backlog = _Backlog()
    backlog.write(_epic("E1", "Counter"), _epic("E2", "Bar"), _story("S1", "Send", epic="E1"))
    key, bar = backlog.item("Send")["key"], backlog.item("Bar")["key"]
    next(item for item in backlog.sink.items if item["key"] == key)["placed_by_user"] = True

    backlog.write(_story(key, "Send", epic=bar))

    assert backlog.epics_of() == {"Send": "Counter"}
    assert "stays where you put it" in backlog.notes()


def test_the_check_of_the_code_lists_an_epic_that_holds_no_story() -> None:
    backlog = _Backlog()
    backlog.write(_epic("E1", "Counter"), _epic("E2", "Bar"), _story("S1", "Send", epic="E1"))
    bar = backlog.item("Bar")["key"]

    found = [
        finding
        for finding in checks.trace_findings([], backlog.live(), set())
        if finding.check == "T06"
    ]

    assert [(finding.key, finding.category, finding.severity) for finding in found] == [
        (bar, "backlog", "medium")
    ]
    assert checks.is_code_title(found[0].title)
    assert checks.is_bare_epic_title(found[0].title)
    rows = checks.check_results({}, found, 0, backlog=True)
    assert rows[-1] == {
        "check": "Every epic holds at least one user story",
        "result": "failed",
        "note": f"Found in {bar}.",
    }
    alone = checks.check_results({}, [], 0, backlog=False)
    assert "Every epic holds at least one user story" not in [row["check"] for row in alone]


def _with_epics(system: str, user: str, *, place: bool) -> dict[str, Any]:
    """The demo backlog under one epic that no story names; asked again for the stories of the
    epic, it puts the first one in it when `place` is set."""
    draft = dict(DemoData.BacklogOutput(system, "", 1))
    stories = [dict(item) for item in draft["items"]]
    if "These epics hold no user story" in user:
        moved = {**stories[0], "ref": "US-002", "epic": "EP-001", "title": "Other words"}
        return {**draft, "items": [moved] if place else []}
    epic = _fields("E1", "Mentoring", "epic", derived_from=["REQ-001"])
    return {**draft, "items": [epic, *stories]}


def test_an_epic_with_no_story_is_asked_for_and_the_story_joins_it_in_its_own_words() -> None:
    asked: list[str] = []

    class _Placing(DemoData):
        def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            asked.append(user)
            return _with_epics(system, user, place=True)

    sink, final = _run(_Placing())

    assert final["status"] == "succeeded"
    assert any("These epics hold no user story" in prompt for prompt in asked)
    items = {item["key"]: item for item in sink.items if item["kind"] == "backlog_item"}
    joined = items["US-002"]
    assert joined["parent_id"] == items["EP-001"]["item_id"]
    assert joined["content"]["title"] != "Other words", "only its place was asked for"
    issues = _issues_of(sink, _validations(sink)[-1])
    assert not [i for i in issues if str(i["content"]["title"]).endswith("holds no user story")]


def test_an_epic_that_stays_empty_is_said_and_listed_by_the_check() -> None:
    class _Empty(DemoData):
        def BacklogOutput(self, system: str, user: str, call_number: int) -> dict[str, Any]:  # noqa: N802 - schema name
            return _with_epics(system, user, place=False)

    sink, final = _run(_Empty())

    assert final["status"] == "succeeded"
    assert any("still holds no user story" in str(note.get("text")) for note in sink.notes)
    issues = _issues_of(sink, _validations(sink)[-1])
    assert [i for i in issues if str(i["content"]["title"]) == "EP-001 holds no user story"]


async def test_the_store_keeps_a_move_as_a_version_and_knows_what_the_user_placed(
    client: AsyncClient, app: FastAPI
) -> None:
    run = (await _send(client, await _thread(client), []))["run"]
    assert run["status"] == "succeeded"
    engine = app.state.sync_engine
    with make_sync_session_factory(engine)() as session:
        story = next(
            row
            for row in session.scalars(
                select(ArtifactItemRow).where(ArtifactItemRow.kind == "backlog_item")
            )
            if row.deleted_at is None and row.review_status != "superseded"
        )
        sink = SqlArtifactSink(engine, run_id=UUID(run["id"]))
        sink.bind(session)
        epic = sink.add_item(
            str(story.artifact_id),
            "backlog_item",
            {
                "item_type": "epic",
                "title": "Mentoring",
                "as_a": None,
                "i_want": None,
                "so_that": None,
                "acceptance_criteria": [],
                "priority": "must",
                "story_points": None,
                "delivery_status": "todo",
            },
        )
        version = story.version

        moved = sink.set_parent(str(story.id), epic["item_id"])
        again = sink.set_parent(str(story.id), epic["item_id"])

        assert (moved["version"], again["version"]) == (version + 1, version + 1)
        read = sink.read_item(str(story.id))
        assert read["parent"] == epic["key"]
        assert not read.get("placed_by_user")
        revision = session.get(ItemRevisionRow, (story.id, version + 1))
        assert revision is not None
        assert epic["item_id"] in revision.snapshot_json.decode()

        # The trace of the story says the epic it is part of, without a link for it.
        session.commit()
        trace = (await client.get(f"/api/v1/items/{story.id}/trace")).json()
        assert {"part_item_id": str(story.id), "whole_item_id": epic["item_id"]} in trace["parts"]
        assert epic["item_id"] in {entry["id"] for entry in trace["items"]}
        assert epic["item_id"] not in {
            link[end] for link in trace["links"] for end in ("source_item_id", "target_item_id")
        }

        editing.move_item(
            session, story.id, parent_item_id=None, position=1, by=Origin(actor="user")
        )
        session.flush()

        read = sink.read_item(str(story.id))
        assert "parent" not in read
        assert read.get("placed_by_user") is True

        # The history says each move, and nothing for the versions that moved nothing.
        session.commit()
        history = (await client.get(f"/api/v1/items/{story.id}/revisions")).json()["items"]
        said = {entry["version"]: entry["moved"] for entry in history if entry["moved"]}
        assert said == {
            version + 1: {"from_key": None, "to_key": epic["key"]},
            version + 2: {"from_key": epic["key"], "to_key": None},
        }
