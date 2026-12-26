"""The catalog of models: the order of its entries and the agent roles each model may serve."""

from __future__ import annotations

from khoailanggraph.modules.model_catalog.application.catalog import ModelCatalog
from khoailanggraph.modules.model_catalog.domain.offered_model import OfferedModel
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.types.model_capability import ModelCapability

WORKFLOW_ROLES = ("analyst", "writer")


def _model(model_id: str, allowed_roles: tuple[AgentRole, ...] | None = None) -> OfferedModel:
    return OfferedModel(
        model_id=model_id,
        display_name=model_id,
        capabilities=(ModelCapability.TOOL_CALLING,),
        context_window=128_000,
        input_price_per_mtok=None,
        output_price_per_mtok=None,
        cache_read_price_per_mtok=None,
        cache_write_price_per_mtok=None,
        allowed_roles=allowed_roles,
    )


def test_the_entries_are_ordered_by_the_id_of_their_model() -> None:
    catalog = ModelCatalog(
        lambda: [_model("openai:gpt-b"), _model("anthropic:claude-a")], lambda: WORKFLOW_ROLES
    )

    assert [entry.model.model_id for entry in catalog.entries()] == [
        "anthropic:claude-a",
        "openai:gpt-b",
    ]


def test_a_model_that_names_no_role_serves_every_role_of_the_workflow() -> None:
    writer_only = (AgentRole("writer"),)
    catalog = ModelCatalog(
        lambda: [_model("a:any"), _model("b:writer", writer_only)], lambda: WORKFLOW_ROLES
    )

    assert [entry.served_roles for entry in catalog.entries()] == [
        (AgentRole("analyst"), AgentRole("writer")),
        writer_only,
    ]


def test_the_provider_of_a_model_is_the_name_before_the_colon_of_its_id() -> None:
    assert _model("gemini:gemini-2.5-flash").provider == "gemini"
