"""The stages of the requirements engineering workflow that the code names, by their key in the
workflow definition."""

from __future__ import annotations

from khoailanggraph.modules.workflow.domain.stage_name import StageName

# The stage of the intent router, where a run starts and where a message of the user goes.
INTENT_ROUTING = StageName("intent_routing")
# The stage of a run whose work is done: it follows the last node, so no node has it.
DONE = StageName("done")
