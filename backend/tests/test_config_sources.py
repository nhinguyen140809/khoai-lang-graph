"""Each setting is listed in one place: the example environment file, or the config file, which
holds its value."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from yaml import safe_load

from khoailanggraph.composition.settings import Settings, check_config_file, concerns
from khoailanggraph.shared.settings import BACKEND_DIR, ResearchSettings
from khoailanggraph.shared.settings.config_file import SEPARATOR, file_values, paths_of
from khoailanggraph.shared.settings.env import APP_CONFIG_FILE

if TYPE_CHECKING:
    from pathlib import Path

# A variable line, set or commented out: `NAME=` or `# NAME=`.
VARIABLE = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=", re.MULTILINE)
# A value of the config file and the variable that its comment names.
VALUE = re.compile(r"^\s*(?P<key>\w+): [^#\n]*\S  # (?P<variable>[A-Z][A-Z0-9_]*)$", re.MULTILINE)


def _paths() -> dict[str, str]:
    """The path in the config file of each variable that the file holds."""
    return {
        name.upper(): path
        for concern in concerns().values()
        for name, path in paths_of(concern).items()
    }


def _variables() -> set[str]:
    return {name.upper() for concern in concerns().values() for name in concern.model_fields}


def _changed(tmp_path: Path, old: str, new: str) -> Path:
    text = APP_CONFIG_FILE.read_text(encoding="utf-8")
    assert text.count(old) == 1
    file = tmp_path / "app.yaml"
    file.write_text(text.replace(old, new), encoding="utf-8")
    return file


def test_every_concern_is_checked() -> None:
    assert set(concerns()) == set(Settings.model_fields)


def test_a_setting_is_in_the_environment_example_or_in_the_config_file() -> None:
    listed = set(VARIABLE.findall((BACKEND_DIR / ".env.example").read_text(encoding="utf-8")))

    assert sorted(_variables() - listed - set(_paths())) == []
    assert sorted(listed & set(_paths())) == []


def test_the_config_file_has_exactly_the_keys_that_the_settings_read() -> None:
    check_config_file()


def test_a_value_of_the_config_file_names_the_variable_that_overrides_it() -> None:
    named = [
        (m["key"], m["variable"])
        for m in VALUE.finditer(APP_CONFIG_FILE.read_text(encoding="utf-8"))
    ]

    assert sorted(named) == sorted(
        (path.rpartition(SEPARATOR)[2], variable) for variable, path in _paths().items()
    )


def test_the_sections_of_the_config_file_are_the_concerns() -> None:
    assert set(safe_load(APP_CONFIG_FILE.read_text(encoding="utf-8"))) <= set(Settings.model_fields)


def test_a_setting_takes_the_value_of_the_config_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RESEARCH_MAX_ATTEMPTS", raising=False)
    written = file_values(APP_CONFIG_FILE)["research.retry.max_attempts"]

    assert ResearchSettings(_env_file=None).research_max_attempts == written


def test_a_variable_wins_over_the_config_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RESEARCH_MAX_ATTEMPTS", "7")

    assert ResearchSettings().research_max_attempts == 7


@pytest.mark.parametrize(
    ("new", "problem"),
    [
        (
            "    max_atempts: 2  # RESEARCH_MAX_ATTEMPTS",
            "research.retry.max_atempts",
        ),
        ("", r"without a value: \['research.retry.max_attempts'\]"),
        (
            "    max_attempts: 2\n    tavily_api_key: secret",
            "research.retry.tavily_api_key",
        ),
    ],
    ids=["misspelled", "missing", "a key that belongs to the environment"],
)
def test_a_config_file_with_other_keys_is_refused(tmp_path: Path, new: str, problem: str) -> None:
    file = _changed(tmp_path, "    max_attempts: 2  # RESEARCH_MAX_ATTEMPTS", new)

    with pytest.raises(ValueError, match=problem):
        check_config_file(file)
