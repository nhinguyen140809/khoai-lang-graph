"""The file of the latest requirements workflow definition as plain JSON, for the tests that check
the file itself rather than what the app reads from it."""

import json
from typing import Any

from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as definition,
)

DOCUMENT: dict[str, Any] = json.loads(definition.definition_bytes())
