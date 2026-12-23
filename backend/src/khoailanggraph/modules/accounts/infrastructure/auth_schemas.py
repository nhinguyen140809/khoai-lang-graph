"""The request shapes of signing up and signing in."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterBody(BaseModel):
    """A new account that signs in with a password."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1)
    display_name: str = Field(min_length=1)


class LoginBody(BaseModel):
    """An email address and the password typed for it."""

    model_config = ConfigDict(extra="forbid")

    email: str
    password: str
