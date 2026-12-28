"""The words for a model, which are kept in versioned Markdown files and not in the code.

A package keeps its files in its `prompts` folder, as `<name>.v<version>.md`, and the description of
each tool that its agents call in the folder `prompts/tools`, as `<tool>.md`: a tool has one
description, which every role that calls it reads. A file has comments for its editors, which never
reach the model, and placeholders written as `{{ name }}`.
"""

from __future__ import annotations

import re
from importlib import resources
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

# The folder, inside `prompts`, of the descriptions of the tools.
TOOLS_FOLDER = "tools"
PLACEHOLDER = re.compile(r"\{\{ ([a-zA-Z][a-zA-Z0-9_]*) \}\}")
_COMMENT = re.compile(r"<!--.*?-->", flags=re.DOTALL)


def read_prompt_file(package: str, name: str, version: int) -> str:
    """The raw Markdown of one file, with its comments."""
    path = resources.files(package) / "prompts" / f"{name}.v{version}.md"
    return path.read_text(encoding="utf-8")


def strip_comments(text: str) -> str:
    """The text without its HTML comments."""
    return _COMMENT.sub("", text)


def load_text(package: str, name: str, version: int) -> str:
    """The words of one file as a model reads them, with the placeholders still in place."""
    return strip_comments(read_prompt_file(package, name, version)).strip()


def load_tool_description(package: str, name: str) -> str:
    """The description of a tool as a model reads it, with the placeholders still in place."""
    path = resources.files(package) / "prompts" / TOOLS_FOLDER / f"{name}.md"
    return strip_comments(path.read_text(encoding="utf-8")).strip()


def fill(text: str, values: Mapping[str, str]) -> str:
    """The text with a value for each placeholder; `KeyError` for one without a value. A value
    is data: what looks like a placeholder in it stays as it is."""
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], text)
