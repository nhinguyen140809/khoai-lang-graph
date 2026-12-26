"""The hermetic installer: the scripted provider + the fixture corpus.

Production has no fake branch, so every consumer that needs the offline
storyline — the test suite and the seed script — installs the test doubles
at the same two seams: the providers of the models (one more, for `fake:*`
ids) and the run executor (whose roles and search tool default to the fixtures).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph.composition import document_search
from khoailanggraph.modules.model_access.infrastructure import factory as llm_factory
from khoailanggraph.modules.model_access.infrastructure.providers import PROVIDERS
from khoailanggraph.modules.model_access.infrastructure.providers.contract import ModelProvider
from khoailanggraph.modules.runs.infrastructure import service as runs_service
from khoailanggraph.modules.workflow import latest_definition
from khoailanggraph.shared.kernel.agent_role import AgentRole
from support.fake_data import make_demo_data
from support.fake_llm import FakeChatModel
from support.fake_search import FakeDocumentSearch

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.modules.model_access.infrastructure.providers import EarlyFinish, ModelSpec

FAKE_PROVIDER = "fake"
FAKE_MODEL_ID = f"{FAKE_PROVIDER}:demo"


class FakeModelProvider(ModelProvider):
    """Serves the scripted model; the name of the model names its dataset."""

    def chat_model(self, spec: ModelSpec) -> BaseChatModel:
        # mypy cannot see the attribute that `install_fake_provider` adds.
        seam: Any = llm_factory
        return FakeChatModel(demo=seam.make_demo_data(spec.name))

    @property
    def cache_mark(self) -> None:
        """The scripted model reads no cache marks."""
        return None

    def early_finish_in(self, metadata: Mapping[str, object]) -> EarlyFinish | None:
        del metadata
        return None

    def early_finish_of(self, error: Exception) -> EarlyFinish | None:
        del error
        return None


def install_fake_provider() -> None:
    """Answer `fake:*` model ids and serve the fixture corpus from now on.

    Permanent by design (the process exits with its purpose served): tests
    install it in `conftest.py`, the seed before its scripted run. Tests that
    need a drifting dataset may still patch `llm_factory.make_demo_data`.
    """
    # mypy cannot see an attribute the patch installs; the seam is Any.
    seam: Any = llm_factory
    seam.make_demo_data = make_demo_data
    PROVIDERS[FAKE_PROVIDER] = FakeModelProvider()
    # The executor seams: every role resolves to the scripted model, and the
    # run's search tool is the fixture corpus. Any-typed — mypy does not
    # re-check an attribute the patch swaps at runtime.
    service_seam: Any = runs_service
    service_seam.role_models = lambda: {
        **dict.fromkeys(latest_definition().roles.agent_roles(), FAKE_MODEL_ID),
        # The assistant is not a role of the workflow, but it is answered by the same scripted
        # model in a test, so that no test reaches a provider.
        AgentRole("assistant"): FAKE_MODEL_ID,
    }
    search_seam: Any = document_search
    search_seam.run_search_builder = lambda *_: FakeDocumentSearch()
