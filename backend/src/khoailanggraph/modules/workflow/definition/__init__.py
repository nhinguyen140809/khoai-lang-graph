"""What every workflow shares: the schema that a definition is valid against, and the catalogs that
its stages, its tools and its answers name entries of."""

from khoailanggraph.modules.workflow.definition.catalogs import act_catalog, definition_schema

__all__ = ["act_catalog", "definition_schema"]
