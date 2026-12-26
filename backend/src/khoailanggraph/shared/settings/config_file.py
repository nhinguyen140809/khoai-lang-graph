"""Settings that a YAML file of the repository holds, grouped by topic."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING

from pydantic_settings import PydanticBaseSettingsSource
from yaml import safe_load

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping
    from pathlib import Path

    from pydantic.fields import FieldInfo
    from pydantic_settings import BaseSettings

SEPARATOR = "."


@dataclass(frozen=True)
class InFile:
    """Marks a field whose value the config file holds: its path, such as `auth.session.days`.

    A field without the mark is never read from the file, so a key or an address written there is
    refused.
    """

    path: str


def paths_of(settings: type[BaseSettings]) -> dict[str, str]:
    """The path in the config file of each field that the file holds."""
    return {
        name: mark.path
        for name, field in settings.model_fields.items()
        for mark in field.metadata
        if isinstance(mark, InFile)
    }


@lru_cache
def file_values(file: Path) -> Mapping[str, object]:
    """The values of the config file by their path."""
    return dict(_leaves(safe_load(file.read_text(encoding="utf-8")), ()))


def check_file(file: Path, expected: set[str]) -> None:
    """Refuse a config file with a key that no setting has, or without one that a setting needs."""
    written = set(file_values(file))
    unknown, missing = sorted(written - expected), sorted(expected - written)
    if unknown or missing:
        msg = f"{file}: keys that no setting has: {unknown}; keys without a value: {missing}"
        raise ValueError(msg)


def _leaves(node: object, path: tuple[str, ...]) -> Iterator[tuple[str, object]]:
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _leaves(value, (*path, str(key)))
    else:
        yield SEPARATOR.join(path), node


class ConfigFileSource(PydanticBaseSettingsSource):
    """Reads the marked fields of a class of settings from the config file."""

    def __init__(self, settings_cls: type[BaseSettings], file: Path) -> None:
        super().__init__(settings_cls)
        self._paths = paths_of(settings_cls)
        self._file = file

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[object, str, bool]:  # noqa: ARG002, D102 - see PydanticBaseSettingsSource
        return file_values(self._file)[self._paths[field_name]], field_name, False

    def __call__(self) -> dict[str, object]:
        """The value of each marked field that the file has."""
        if not self._paths:
            return {}
        values = file_values(self._file)
        return {name: values[path] for name, path in self._paths.items() if path in values}
