#!/usr/bin/env python
"""Write the OpenAPI schema of the API to `frontend/openapi.json`.

The web app can generate its client from that file. It is written on demand and not committed
while the API still changes often:

    uv run python scripts/export_openapi.py          # write the file
    uv run python scripts/export_openapi.py --check  # exit 1 when the file differs from the schema
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from khoailanggraph.main import create_app

if TYPE_CHECKING:
    from fastapi import FastAPI

REPO_ROOT = Path(__file__).resolve().parents[2]
SNAPSHOT = REPO_ROOT / "frontend" / "openapi.json"
INDENT = 2


def schema_text(app: FastAPI) -> str:
    """The schema of the app as the file holds it."""
    return json.dumps(app.openapi(), indent=INDENT, ensure_ascii=False) + "\n"


def main() -> int:
    """Write the file, or with `--check` report whether it differs."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="only report a difference")
    args = parser.parse_args()
    text = schema_text(create_app())
    if args.check:
        current = SNAPSHOT.read_text(encoding="utf-8") if SNAPSHOT.exists() else None
        if current != text:
            print(f"differs: {SNAPSHOT.relative_to(REPO_ROOT)}")
            return 1
        return 0
    SNAPSHOT.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
