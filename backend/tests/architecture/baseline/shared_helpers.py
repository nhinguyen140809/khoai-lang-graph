"""Modules that cut a text, or read and write a JSON column, by themselves: how many times."""

TEXT_CUTS: dict[str, int] = {
    "agents.requirements_engineering.nodes": 1,
}

JSON_COLUMN_CODECS: dict[str, int] = {
    "platform.http.idempotency": 1,
}
