"""The hashing of passwords and of session tokens that the accounts use, and the check of a typed
password. None keeps any state, so one of each serves every request."""

from __future__ import annotations

from khoailanggraph.modules.accounts.domain.password_verification import PasswordVerifier
from khoailanggraph.shared.security.opaque_tokens import OpaqueTokens
from khoailanggraph.shared.security.password_hashing import Argon2PasswordHasher

PASSWORD_HASHER = Argon2PasswordHasher()
SESSION_TOKENS = OpaqueTokens()
PASSWORD_VERIFIER = PasswordVerifier(PASSWORD_HASHER)
