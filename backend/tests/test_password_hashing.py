"""How a password is hashed, and how the hash of an older account is replaced."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest
import sqlalchemy as sa

from khoailanggraph.api.container import container_of
from khoailanggraph.features.me import hashing
from khoailanggraph.features.me.models import UserRow
from support.api_helpers import REGISTER

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient

PASSWORD = REGISTER["password"]
ORIGIN = {"Origin": "http://localhost:3000"}


def _older_hash(password: str) -> str:
    salt = b"0123456789abcdef"
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 1000)
    return f"pbkdf2_sha256$1000${salt.hex()}${digest.hex()}"


def test_a_new_hash_is_argon2id_and_differs_each_time() -> None:
    first, second = hashing.hash_password(PASSWORD), hashing.hash_password(PASSWORD)

    assert first.startswith("$argon2id$")
    assert first != second
    assert hashing.verify_and_renew(PASSWORD, first) == (True, None)
    assert not hashing.verify_password("another password", first)


def test_the_hash_of_an_older_account_still_matches_and_is_renewed() -> None:
    is_valid, renewed = hashing.verify_and_renew(PASSWORD, _older_hash(PASSWORD))

    assert is_valid
    assert renewed is not None
    assert renewed.startswith("$argon2id$")
    assert hashing.verify_password(PASSWORD, renewed)


def test_a_wrong_password_does_not_renew_the_hash() -> None:
    assert hashing.verify_and_renew("another password", _older_hash(PASSWORD)) == (False, None)


@pytest.mark.parametrize("stored", ["", "plain", "pbkdf2_sha256$x", "pbkdf2_sha256$1$zz$00"])
def test_a_hash_that_cannot_be_read_matches_no_password(stored: str) -> None:
    assert not hashing.verify_password(PASSWORD, stored)


async def test_a_sign_in_replaces_the_hash_of_an_older_account(
    app: FastAPI, client: AsyncClient
) -> None:
    await client.post("/api/v1/auth/register", json=REGISTER, headers=ORIGIN)
    async with container_of(app).session_factory()() as session:
        await session.execute(sa.update(UserRow).values(password_hash=_older_hash(PASSWORD)))
        await session.commit()
    credentials = {"email": REGISTER["email"], "password": PASSWORD}

    first = await client.post("/api/v1/auth/login", json=credentials, headers=ORIGIN)
    async with container_of(app).session_factory()() as session:
        stored = await session.scalar(sa.select(UserRow.password_hash))
    second = await client.post("/api/v1/auth/login", json=credentials, headers=ORIGIN)

    assert (first.status_code, second.status_code) == (204, 204)
    assert stored is not None
    assert stored.startswith("$argon2id$")
