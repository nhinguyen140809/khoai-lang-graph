"""The hashing of passwords and of session tokens that the accounts use, and the check of a typed
password. None keeps any state, so one of each serves every request."""

from __future__ import annotations

from khoailanggraph.modules.accounts.application.ports import SessionTokens
from khoailanggraph.modules.accounts.domain.password_verification import (
    PasswordHasher,
    PasswordVerifier,
)
from khoailanggraph.modules.accounts.infrastructure.credentials.opaque_tokens import OpaqueTokens
from khoailanggraph.modules.accounts.infrastructure.credentials.password_hashing import (
    Argon2PasswordHasher,
)


class Argon2AccountPasswordHasher(Argon2PasswordHasher, PasswordHasher):
    """The Argon2 hashing of passwords, as the hasher of the passwords of the
    accounts."""


class OpaqueSessionTokens(OpaqueTokens, SessionTokens):
    """The opaque tokens, as the tokens of the sessions of the
    accounts."""


PASSWORD_HASHER = Argon2AccountPasswordHasher()
SESSION_TOKENS = OpaqueSessionTokens()
PASSWORD_VERIFIER = PasswordVerifier(PASSWORD_HASHER)
