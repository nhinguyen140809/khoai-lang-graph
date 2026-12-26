"""The rate limits of the attempts to sign in or to register: by the address of the request, and by
the account, whatever address it comes from."""

from __future__ import annotations

from hashlib import sha256

from fastapi import Depends, Request

from khoailanggraph.shared.http import rate_limit
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode

# The starts of the keys of the two limits.
AUTH_OF_ADDRESS = "auth-address"
LOGIN_OF_ACCOUNT = "login-account"

# The address of a request whose client is not known.
UNKNOWN_ADDRESS = "unknown"


@raises(ErrorCode.RATE_LIMITED)
async def count_auth_attempt(request: Request) -> None:
    """Count one attempt to sign in or to register from the address of the request, whatever the
    account. A route that takes such attempts depends on it, so it counts even when the body is
    refused."""
    address = request.client.host if request.client else UNKNOWN_ADDRESS
    await rate_limit.count(
        request,
        AUTH_OF_ADDRESS,
        address,
        rate_limit.limits_of(request).rate_limit_max_auth_attempts,
    )


# The mark of a route that takes attempts to sign in: `dependencies=[AuthAttempt]`.
AuthAttempt = Depends(count_auth_attempt)


async def count_login(request: Request, email: str) -> None:
    """Count one attempt to sign in to an account, whatever address it comes from and whether the
    account exists or not. The key is a hash: an email is personal and of any length."""
    account = sha256(email.lower().encode()).hexdigest()
    await rate_limit.count(
        request,
        LOGIN_OF_ACCOUNT,
        account,
        rate_limit.limits_of(request).rate_limit_max_login_attempts,
    )
