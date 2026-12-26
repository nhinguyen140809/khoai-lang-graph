"""The read about the meaning of a word: the definition of the project first, then that of the app.

The answer says where the meaning comes from, so that a reader can tell what the project decided
from what the app means, and both from what a model knows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow import kinds
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.text import truncate
from khoailanggraph.shared.types.vocabulary import Vocabulary

from .documents import latest_artifact
from .vocabulary import normal, singular, vocabulary

if TYPE_CHECKING:
    from .registry import ToolContext
    from .vocabulary import Word

# The document whose definitions are those of the project.
DEFINING_DOCUMENT = kinds.REQUIREMENT_SPECIFICATION
# How many words with a similar name are offered when the app has none of the name.
SIMILAR_WORDS = 5


async def _project_meaning(ctx: ToolContext, name: str) -> str | None:
    """What the project says the word means, in the definitions of its specification."""
    document = await latest_artifact(ctx, DEFINING_DOCUMENT)
    if document is None:
        return None
    definitions = read_object(document.content_json).get("definitions")
    for entry in definitions if isinstance(definitions, list) else []:
        if isinstance(entry, dict) and normal(str(entry.get("term", ""))) == name:
            ctx.reads.note_artifact(document)
            return str(entry.get("definition", ""))
    return None


def _app_words(name: str) -> tuple[Word, ...]:
    words = vocabulary()
    return tuple(dict.fromkeys((*words.get(name, ()), *words.get(singular(name), ()))))


async def look_up_term(ctx: ToolContext, key: str | None) -> str:
    """What a word means, and who says so: the project, the app or neither."""
    if key is None or not key.strip():
        return "No word was given. Name a word of the app or of the project."
    asked = key.strip()
    name = normal(asked)
    lines: list[str] = []
    in_project = await _project_meaning(ctx, name)
    if in_project:
        lines.append(f"This project defines {asked}: {in_project}")
    in_app = _app_words(name)
    if in_app:
        lines.append("In the app:")
        lines += [f"- {word.line()}" for word in in_app]
    if not lines:
        similar = Vocabulary(tuple(vocabulary())).closest_to(name, SIMILAR_WORDS)
        hint = f" The app has words with a similar name: {', '.join(similar)}." if similar else ""
        return f"Neither the project nor the app defines {asked}.{hint}"
    return truncate("\n".join(lines), ctx.limits.assistant_read_max_chars)
