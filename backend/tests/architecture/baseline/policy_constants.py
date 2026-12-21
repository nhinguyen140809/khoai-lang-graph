"""Limits of the agents that are numbers in their code."""

POLICY_CONSTANTS: set[str] = {
    "agents.requirements_engineering.corpus_search.MAX_CALLS_PER_ROUND",
    "agents.requirements_engineering.corpus_search.MAX_ROUNDS",
    "agents.requirements_engineering.corpus_search.MAX_SEARCHES",
    "agents.requirements_engineering.decisions._STATE_RENDER_LIMIT",
    "agents.requirements_engineering.nodes.PERSONA_ANSWER_LIMIT",
    "features.assistant.tools.reads.ANSWER_LIMIT",
    "features.assistant.tools.reads.FIELD_LIMIT",
    "features.assistant.tools.reads.ISSUE_LIMIT",
    "features.assistant.tools.reads.ITEM_FIELD_LIMIT",
    "features.assistant.tools.reads.ITEM_LIMIT",
    "features.assistant.tools.reads.LIST_LIMIT",
    "features.assistant.tools.reads.SEARCH_SCAN_LIMIT",
    "features.assistant.tools.registry.MAX_REFS",
}
