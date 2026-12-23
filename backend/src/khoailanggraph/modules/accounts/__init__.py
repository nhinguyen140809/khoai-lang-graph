"""Accounts: users, their sessions and their settings.

This package is the public API of the module, the only place another module imports it from:
`AccountsFacade` with the types it returns, and `accounts_facade`, which builds it over the
database session of the caller. Who is signed in reaches other modules through the HTTP layer of
the shared code, which the accounts serve through a port; the composition root wires it.
"""

from khoailanggraph.modules.accounts.application.facade import AccountsFacade
from khoailanggraph.modules.accounts.domain.user_settings import Language, RunDefaults
from khoailanggraph.modules.accounts.infrastructure.facade import accounts_facade

__all__ = ["AccountsFacade", "Language", "RunDefaults", "accounts_facade"]
