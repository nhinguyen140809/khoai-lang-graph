"""The example environment file lists every variable that the settings read."""

from __future__ import annotations

import re

from khoailanggraph.settings import BACKEND_DIR, Settings

# A variable line, set or commented out: `NAME=` or `# NAME=`.
VARIABLE = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=", re.MULTILINE)


def _setting_names() -> set[str]:
    return {
        name.upper()
        for concern in Settings.model_fields.values()
        if concern.annotation is not None
        for name in concern.annotation.model_fields
    }


def test_the_example_lists_every_setting() -> None:
    listed = set(VARIABLE.findall((BACKEND_DIR / ".env.example").read_text(encoding="utf-8")))

    assert sorted(_setting_names() - listed) == []
