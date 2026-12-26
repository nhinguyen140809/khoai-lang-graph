"""Modules that cut a text, read and write a JSON column, number the rows of a list, page a list,
or read the limits of a run from a dict by themselves: how many times."""

TEXT_CUTS: dict[str, int] = {}

JSON_COLUMN_CODECS: dict[str, int] = {
    "shared.http.idempotent_requests.idempotency": 1,
}

HAND_NUMBERING: dict[str, int] = {}

HAND_PAGING: dict[str, int] = {}

RUN_LIMIT_READS: dict[str, int] = {}
