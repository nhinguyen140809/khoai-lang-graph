"""Modules that cut a text, read and write a JSON column, number the rows of a list, or page a
list by themselves: how many times."""

TEXT_CUTS: dict[str, int] = {
    "agents.requirements_engineering.nodes": 1,
}

JSON_COLUMN_CODECS: dict[str, int] = {
    "platform.http.idempotency": 1,
}

HAND_NUMBERING: dict[str, int] = {
    "features.artifacts.service": 2,
    "features.runs.router": 1,
}

HAND_PAGING: dict[str, int] = {}
