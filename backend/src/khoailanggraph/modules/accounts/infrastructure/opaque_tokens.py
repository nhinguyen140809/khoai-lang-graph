"""Opaque tokens: random secrets that a client holds, kept by the server only as their hash."""

from __future__ import annotations

import hashlib
import secrets

# The random bytes of a token.
_TOKEN_BYTES = 32


class OpaqueTokens:
    """Random URL-safe tokens, kept as their SHA-256 hash."""

    def new_token(self) -> str:  # noqa: PLR6301 - the methods of a token source
        """A new raw token, to give to the client and never to store."""
        return secrets.token_urlsafe(_TOKEN_BYTES)

    def token_hash(self, token: str) -> str:  # noqa: PLR6301 - the methods of a token source
        """The SHA-256 hash of a token, the only form of it that is stored."""
        return hashlib.sha256(token.encode("utf-8")).hexdigest()
