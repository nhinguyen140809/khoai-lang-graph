"""The places where a type is open on purpose, each under a name that says why.

The checker cannot see inside these: a parsed JSON file has the shape its schema promises, and a
type that pydantic builds at run time exists only when the code runs. A name in this module is the
only place that writes `Any` for such a value, so every other module is checked without it.
"""

from __future__ import annotations

from typing import Any

# A file of JSON or YAML as it was parsed, before anything reads a part of it.
type JsonDocument = dict[str, Any]
# A JSON Schema, which is a document whose parts the schema vocabulary names.
type JsonSchema = JsonDocument
# A type that is made while the code runs, for a field of a model that `create_model` builds.
type RuntimeType = Any
# The fields that `create_model` takes, each as a type with a default or a `Field`.
type ModelFields = dict[str, Any]
# What a library types for every case at once, which the code narrows where it reads it.
type LibraryValue = Any
