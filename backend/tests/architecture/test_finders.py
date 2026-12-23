"""The rules that read more than one pattern of code find what they are for, and nothing else."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

from architecture.implementation_names import misnamed_in
from architecture.model_text import model_texts_in
from architecture.policy_constants import policy_constants_in
from architecture.shared_helpers import (
    hand_numbering_in,
    hand_paging_in,
    json_column_codecs_in,
    run_limit_reads_in,
    text_cuts_in,
)
from architecture.sources import SourceFile

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class TextCase:
    name: str
    code: str
    places: set[str]


@pytest.mark.parametrize(
    ("code", "names"),
    [
        ("MAX_ROUNDS = 6", {"MAX_ROUNDS"}),
        ("_ANSWER_LIMIT: int = 20 * 30", {"_ANSWER_LIMIT"}),
        ("class Search:\n    HISTORY_SIZE = 8", {"HISTORY_SIZE"}),
        ("MAX_ROUNDS = RULES['max_rounds']", set()),
        ("COST_LIMIT = 'The run reached its limit.'", set()),
        ("PAGE_SIZE = 50", set()),
    ],
)
def test_a_number_named_after_a_limit_is_found(code: str, names: set[str]) -> None:
    assert policy_constants_in(ast.parse(code)) == names


TEXT_CASES = [
    TextCase(
        "a text in the message",
        "def ask():\n    return SystemMessage(content='You sort the answers.')",
        {"one.ask"},
    ),
    TextCase(
        "a constant",
        "TASK = 'You sort {what} for us.'\n"
        "def ask():\n    return [('system', TASK.format(what=1))]",
        {"one.TASK"},
    ),
    TextCase(
        "a constant of another module",
        "from khoailanggraph.two import TASK\ndef ask():\n    return HumanMessage(TASK)",
        {"two.TASK"},
    ),
    TextCase(
        "a local text that grows",
        "def ask():\n    text = data\n    text += 'Choose the best one.'\n"
        "    return ('human', text)",
        {"one.ask"},
    ),
    TextCase(
        "data in its tags",
        "def ask():\n    return ('human', f'<new_message>\\n{text}\\n</new_message>')",
        set(),
    ),
    TextCase(
        "the keys of data",
        "def ask():\n    return ('human', dumps({'number': 1, 'publisher': 2, 'text': 3}))",
        set(),
    ),
    TextCase(
        "words for a person", "def tell():\n    return Note('The search found nothing new.')", set()
    ),
]


@pytest.mark.parametrize("case", TEXT_CASES, ids=lambda case: case.name)
def test_words_for_a_model_are_found_where_they_are_written(case: TextCase, tmp_path: Path) -> None:
    sources = []
    for module, code in {"one": case.code, "two": "TASK = 'You sort the answers.'"}.items():
        path = tmp_path / f"{module}.py"
        path.write_text(code, encoding="utf-8")
        sources.append(SourceFile(path, f"khoailanggraph.{module}"))

    assert model_texts_in(sources) == case.places


INTERFACE = "class DocumentSearch(Protocol):\n    def search(self): ...\n"


@pytest.mark.parametrize(
    ("code", "found"),
    [
        ("class WebSearch(DocumentSearch): ...", set()),
        ("class SitesDecorator:\n    def search(self): ...", set()),
        ("class ResearchFacade:\n    def search(self): ...", set()),
        ("class Finder:\n    def search(self): ...", {"one.Finder -> DocumentSearch"}),
        ("class Finder(DocumentSearch): ...", {"one.Finder -> DocumentSearch"}),
        ("class Finder:\n    def find(self): ...", set()),
    ],
)
def test_an_implementation_with_another_name_is_found(code: str, found: set[str]) -> None:
    assert misnamed_in({"one": ast.parse(INTERFACE + code)}) == found


def test_a_class_without_the_attributes_of_an_interface_does_not_implement_it() -> None:
    interface = "class Upload(Protocol):\n    name: str\n    def read(self): ...\n"
    reader = "class Reader:\n    def read(self): ...\n"
    file = "class File:\n    def __init__(self):\n        self.name = ''\n    def read(self): ...\n"

    assert misnamed_in({"one": ast.parse(interface + reader + file)}) == {"one.File -> Upload"}


@pytest.mark.parametrize(
    ("code", "count"),
    [
        ('short = text[:80] + "..."', 1),
        ('short = text[:80].rstrip() + " \u2026"', 1),
        ('short = text[: text.rfind(" ")] + "..."', 1),
        ('line = text[:80] + "\\n"', 0),
        ('label = name + "..."', 0),
        ("short = truncate(text, 80)", 0),
    ],
)
def test_a_text_cut_by_hand_is_found(code: str, count: int) -> None:
    assert text_cuts_in(ast.parse(code)) == count


@pytest.mark.parametrize(
    ("code", "count"),
    [
        ('row.usage_json = json.dumps(usage).encode("utf-8")', 1),
        ('EventRow(data_json=jsonlib.dumps({"a": 1}).encode())', 1),
        ("config = json.loads(row.run_config_json)", 1),
        ('config = json.loads((row.run_config_json or b"{}").decode("utf-8"))', 1),
        ("row.usage_json = json_bytes(usage)", 0),
        ("cursor = json.dumps({'s': 1}).encode()", 0),
        ("payload = json.loads(response.body)", 0),
    ],
)
def test_a_json_column_written_or_read_by_hand_is_found(code: str, count: int) -> None:
    assert json_column_codecs_in(ast.parse(code)) == count


@pytest.mark.parametrize(
    ("code", "count"),
    [
        (
            (
                "def next_id(s):\n"
                "    top = s.scalar(select(func.max(Row.sequence)))\n"
                "    return (top or 0) + 1"
            ),
            1,
        ),
        (
            (
                "async def next_id(db):\n"
                "    top = await db.scalar(select(func.max(Row.n)))\n"
                "    return int(top or 0) + 1"
            ),
            1,
        ),
        (
            (
                "def add(s):\n"
                "    last = select(func.max(Row.n))\n"
                "    return insert_numbered(s, last, build, what='row')"
            ),
            0,
        ),
        ("def last_id(s):\n    return int(s.scalar(select(func.max(Row.sequence))) or 0)", 0),
        ("def bigger(a, b):\n    return max(a, b) + 1", 0),
    ],
)
def test_a_number_taken_by_hand_is_found(code: str, count: int) -> None:
    assert hand_numbering_in(ast.parse(code)) == count


@pytest.mark.parametrize(
    ("code", "count"),
    [
        ("rows = await db.scalars(statement.offset(cursor).limit(limit + 1))", 1),
        ("window = catalog[cursor : cursor + limit]", 1),
        ("window = entries[page.cursor :]", 1),
        ("rows, next_cursor = await fetch_page(db, statement, cursor=cursor, limit=limit)", 0),
        ("window, next_cursor = page_of(catalog, cursor=cursor, limit=limit)", 0),
        ("head = text[:80]", 0),
    ],
)
def test_a_page_cut_by_hand_is_found(code: str, count: int) -> None:
    assert hand_paging_in(ast.parse(code)) == count


@pytest.mark.parametrize(
    ("code", "count"),
    [
        ('limit = config.get("max_steps", 50)', 1),
        ('cost = config["max_cost_usd"]', 1),
        ('steps = int(self.config.get("max_steps", DEFAULT_MAX_STEPS)) * 2', 1),
        ("limit = ExecutionConfig.model_validate(config).max_steps", 0),
        ('config["max_steps"] = 10', 0),
        ('models = chosen.get("models")', 0),
    ],
)
def test_a_limit_of_a_run_read_from_a_dict_is_found(code: str, count: int) -> None:
    assert run_limit_reads_in(ast.parse(code)) == count
