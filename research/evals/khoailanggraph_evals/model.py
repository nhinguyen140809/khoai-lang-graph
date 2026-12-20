"""What every model of the data files shares: an unknown field is an error, never ignored."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

import yaml
from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from pathlib import Path

DIGEST_LENGTH = 12


class DataModel(BaseModel):
    """A part of a data file."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def load_yaml[ModelT: BaseModel](kind: type[ModelT], path: Path) -> ModelT:
    """The file as a model; a problem names the file."""
    try:
        return kind.model_validate(yaml.safe_load(path.read_text("utf-8")))
    except ValueError as error:
        msg = f"{path}: {error}"
        raise ValueError(msg) from error


def digest_of(value: object) -> str:
    """A short name for the content of a JSON value: the same content has the same digest."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:DIGEST_LENGTH]
