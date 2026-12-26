#!/usr/bin/env python
"""Copy the content schemas and the workflow definitions of `docs/` into the package.

`docs/schemas/**` and `docs/workflow/` are the source of these files; the
package holds byte-identical copies so that it runs without the repository:

    uv run python scripts/sync_from_docs.py          # write the copies
    uv run python scripts/sync_from_docs.py --check  # list the copies that differ, exit 1

What is copied:

- every `docs/schemas/{artifacts,items}/*.json` to `modules/artifacts/domain/content/schemas/`;
- `docs/faces/faces.catalog.json` to `modules/artifacts/domain/content/faces/`, which the persona
  generator reads to pick the face of a persona;
- every `docs/workflow/requirements_engineering.v<N>.json` to
  `modules/workflow/requirements_engineering/definition.v<N>.json`;
- every `docs/workflow/assistance.v<N>.json` to `modules/workflow/assistance/definition.v<N>.json`;
- `docs/workflow/definition.schema.json`, `docs/workflow/acts.catalog.json` and
  `docs/workflow/commands.catalog.json` to `modules/workflow/shared/`, which every workflow reads;
- every `docs/guide/*.md`, the pages for the users of the app, to `modules/workflow/shared/guide/`;
- every `docs/workflow/prompts/*.md` (the template and the example prompts) to
  `modules/workflow/requirements_engineering/prompts/`. The prompts of the other roles live
  only in the package.

A copy whose source is gone is reported (and removed when writing).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PACKAGE = REPO_ROOT / "backend" / "src" / "khoailanggraph"
SCHEMAS_SRC = REPO_ROOT / "docs" / "schemas"
SCHEMAS_DST = PACKAGE / "modules" / "artifacts" / "domain" / "content" / "schemas"
FACES_SRC = REPO_ROOT / "docs" / "faces"
FACES_DST = PACKAGE / "modules" / "artifacts" / "domain" / "content" / "faces"
WORKFLOW_SRC = REPO_ROOT / "docs" / "workflow"
GUIDE_SRC = REPO_ROOT / "docs" / "guide"
WORKFLOW_DST = PACKAGE / "modules" / "workflow" / "requirements_engineering"
SHARED_DST = PACKAGE / "modules" / "workflow" / "shared"
ASSISTANCE_DST = PACKAGE / "modules" / "workflow" / "assistance"

_DEFINITION_NAME = re.compile(r"^requirements_engineering\.v(\d+)\.json$")
_ASSISTANCE_NAME = re.compile(r"^assistance\.v(\d+)\.json$")


def plan() -> dict[Path, Path]:
    """Destination file -> source file, for every copy the package must hold."""
    pairs: dict[Path, Path] = {}
    for level in ("artifacts", "items"):
        for source in sorted((SCHEMAS_SRC / level).glob("*.json")):
            pairs[SCHEMAS_DST / source.name] = source
    pairs[FACES_DST / "faces.catalog.json"] = FACES_SRC / "faces.catalog.json"
    for source in sorted(WORKFLOW_SRC.glob("requirements_engineering.v*.json")):
        match = _DEFINITION_NAME.match(source.name)
        if match is not None:
            pairs[WORKFLOW_DST / f"definition.v{match.group(1)}.json"] = source
    for source in sorted(WORKFLOW_SRC.glob("assistance.v*.json")):
        match = _ASSISTANCE_NAME.match(source.name)
        if match is not None:
            pairs[ASSISTANCE_DST / f"definition.v{match.group(1)}.json"] = source
    for shared in ("definition.schema.json", "acts.catalog.json", "commands.catalog.json"):
        pairs[SHARED_DST / shared] = WORKFLOW_SRC / shared
    for source in sorted(GUIDE_SRC.glob("*.md")):
        pairs[SHARED_DST / "guide" / source.name] = source
    for source in sorted((WORKFLOW_SRC / "prompts").glob("*.md")):
        pairs[WORKFLOW_DST / "prompts" / source.name] = source
    return pairs


def stale() -> list[Path]:
    """Copies in the package whose source no longer exists."""
    wanted = set(plan())
    found = [
        *SCHEMAS_DST.glob("*.json"),
        *FACES_DST.glob("*.json"),
        *WORKFLOW_DST.glob("definition*.json"),
        *ASSISTANCE_DST.glob("definition*.json"),
    ]
    return sorted(path for path in found if path not in wanted)


def differing() -> list[Path]:
    """Destinations that are missing or differ from their source."""
    return [
        destination
        for destination, source in plan().items()
        if not destination.is_file() or destination.read_bytes() != source.read_bytes()
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="only report, change nothing")
    args = parser.parse_args()

    changed = differing()
    extra = stale()
    if args.check:
        for path in changed:
            print(f"differs: {path.relative_to(REPO_ROOT)}")
        for path in extra:
            print(f"no source: {path.relative_to(REPO_ROOT)}")
        return 1 if changed or extra else 0

    for destination, source in plan().items():
        if destination in changed:
            destination.write_bytes(source.read_bytes())
    for path in extra:
        path.unlink()
    print(f"copied {len(changed)} files, removed {len(extra)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
