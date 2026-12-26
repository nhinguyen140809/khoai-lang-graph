"""The adapters of the accounts, for the infrastructure of the other modules and the composition
roots: the facade over the database session of the caller, and the settings of the sign-in."""

from khoailanggraph.modules.accounts.infrastructure.facade import accounts_facade
from khoailanggraph.modules.accounts.infrastructure.session_settings import AuthSettings

__all__ = [
    "AuthSettings",
    "accounts_facade",
]
