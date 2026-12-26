"""Accounts: users, their sessions and their settings.

This package is the public API of the module, the only place another module imports it from:
`AccountsFacade` (`SyncAccountsFacade` for a caller that does not await), and `accounts_facade`
and `sync_accounts_facade`, which build them over the database session of the caller.
What the facade returns are shared types, which a caller imports from the shared code.

Who is signed in reaches other modules through the HTTP layer of the shared code, which the
accounts serve through a port; the composition root wires it.
"""

from khoailanggraph.modules.accounts.application.facade import AccountsFacade, SyncAccountsFacade
from khoailanggraph.modules.accounts.infrastructure.budget_limits import AccountBudgetLimits
from khoailanggraph.modules.accounts.infrastructure.facade import (
    accounts_facade,
    sync_accounts_facade,
)

__all__ = [
    "AccountBudgetLimits",
    "AccountsFacade",
    "SyncAccountsFacade",
    "accounts_facade",
    "sync_accounts_facade",
]
