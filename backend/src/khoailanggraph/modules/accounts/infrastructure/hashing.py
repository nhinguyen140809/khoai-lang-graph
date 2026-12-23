"""The hashing of passwords and of session tokens that the accounts use. Neither keeps any
state, so one of each serves every request."""

from __future__ import annotations

from khoailanggraph.shared.security.opaque_tokens import OpaqueTokens
from khoailanggraph.shared.security.password_hashing import Argon2PasswordHasher

PASSWORD_HASHER = Argon2PasswordHasher()
SESSION_TOKENS = OpaqueTokens()
