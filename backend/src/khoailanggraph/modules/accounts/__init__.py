"""Accounts: users, their sessions and their settings.

This package is the public API of the module, `AccountsFacade`, and holds no framework; its
adapters (`accounts_facade` over the database session of the caller, the settings) are in
`adapters`, for the infrastructure of the other modules and the composition roots. What the facade
returns are shared types, which a caller imports from the shared code.

Who is signed in reaches other modules through the HTTP layer of the shared code, which the
accounts serve through a port; the composition root wires it.
"""

from khoailanggraph.modules.accounts.application.facade import AccountsFacade

__all__ = [
    "AccountsFacade",
]
