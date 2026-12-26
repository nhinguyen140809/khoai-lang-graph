"""What the account routes take from their request: the operations of the accounts over the
database session of the request, and the cookie that carries the token of a session."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

from khoailanggraph.modules.accounts.application.auth.account_creation import AccountCreation
from khoailanggraph.modules.accounts.application.auth.password_change import PasswordChange
from khoailanggraph.modules.accounts.application.auth.password_sign_in import PasswordSignInMethod
from khoailanggraph.modules.accounts.application.auth.registration import PasswordRegistration
from khoailanggraph.modules.accounts.application.auth.sign_in import SignIn
from khoailanggraph.modules.accounts.application.auth.user_sessions import UserSessions
from khoailanggraph.modules.accounts.application.profile.profiles import Profiles
from khoailanggraph.modules.accounts.application.profile.user_settings_service import (
    UserSettingsService,
)
from khoailanggraph.modules.accounts.domain.password_rules import PasswordRules
from khoailanggraph.modules.accounts.infrastructure.credentials.hashing import (
    PASSWORD_HASHER,
    PASSWORD_VERIFIER,
    SESSION_TOKENS,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.user_sessions import (
    SqlUserSessionRepository,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.user_settings import (
    SqlModelSettingRepository,
    SqlUserSettingsRepository,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.users import SqlUserRepository
from khoailanggraph.modules.accounts.infrastructure.session_settings import AuthSettings
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.session.session_cookie import SessionTokenCookie
from khoailanggraph.shared.http.state.app_state import AppKey, state_dependency, state_of
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts.application.ports import (
        AgentRoles,
        RunDefaultsRules,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountPorts:
    """The ports of the accounts that the composition root fills: the rules of the workflow that
    the settings of a user follow."""

    run_defaults_rules: RunDefaultsRules
    agent_roles: AgentRoles


ACCOUNT_PORTS: AppKey[AccountPorts] = AppKey("account_ports")
AUTH_SETTINGS: AppKey[AuthSettings] = AppKey("auth_settings")
CurrentAuthSettings = Annotated[AuthSettings, Depends(state_dependency(AUTH_SETTINGS))]


def session_token_cookie(auth: CurrentAuthSettings) -> SessionTokenCookie:
    """The cookie of the session token, sent over HTTPS only when the settings say so."""
    return SessionTokenCookie(secure=auth.session_cookie_secure)


def user_sessions(db: deps.DbSession, auth: CurrentAuthSettings) -> UserSessions:
    """The sessions of the users, each open for the lifetime that the auth settings give."""
    return UserSessions(
        SqlUserSessionRepository(db),
        tokens=SESSION_TOKENS,
        lifetime=auth.session_lifetime,
        clock=utcnow,
        new_id=new_id,
    )


def user_sign_in(db: deps.DbSession, sessions: SignedInSessions) -> SignIn:
    """Signing in by any sign-in method, and signing out."""
    return SignIn(SqlUserRepository(db), sessions, clock=utcnow)


def password_sign_in(db: deps.DbSession) -> PasswordSignInMethod:
    """The password as a sign-in method."""
    return PasswordSignInMethod(SqlUserRepository(db), PASSWORD_VERIFIER)


def password_registration(db: deps.DbSession, auth: CurrentAuthSettings) -> PasswordRegistration:
    """Creating an account that signs in with a password as long as the auth settings ask."""
    users = SqlUserRepository(db)
    return PasswordRegistration(
        users,
        AccountCreation(users, SqlUserSettingsRepository(db), clock=utcnow, new_id=new_id),
        passwords=PASSWORD_HASHER,
        rules=PasswordRules(min_length=auth.min_password_length),
    )


def password_change(
    db: deps.DbSession, auth: CurrentAuthSettings, sessions: SignedInSessions
) -> PasswordChange:
    """Changing a password, to one as long as the auth settings ask."""
    return PasswordChange(
        SqlUserRepository(db),
        sessions,
        passwords=PASSWORD_HASHER,
        verifier=PASSWORD_VERIFIER,
        rules=PasswordRules(min_length=auth.min_password_length),
        clock=utcnow,
    )


def user_profiles(db: deps.DbSession) -> Profiles:
    """The profiles of the users."""
    return Profiles(SqlUserRepository(db), clock=utcnow)


def user_settings_service(request: Request, db: deps.DbSession) -> UserSettingsService:
    """The settings of the users, checked against the rules of the workflow."""
    ports = state_of(request.app, ACCOUNT_PORTS)
    return UserSettingsService(
        SqlUserSettingsRepository(db),
        SqlModelSettingRepository(db),
        run_defaults_rules=ports.run_defaults_rules,
        agent_roles=ports.agent_roles,
        clock=utcnow,
    )


SessionCookie = Annotated[SessionTokenCookie, Depends(session_token_cookie)]
SignedInSessions = Annotated[UserSessions, Depends(user_sessions)]
UserSignIn = Annotated[SignIn, Depends(user_sign_in)]
PasswordMethod = Annotated[PasswordSignInMethod, Depends(password_sign_in)]
UserRegistration = Annotated[PasswordRegistration, Depends(password_registration)]
UserPasswordChange = Annotated[PasswordChange, Depends(password_change)]
UserProfiles = Annotated[Profiles, Depends(user_profiles)]
SettingsService = Annotated[UserSettingsService, Depends(user_settings_service)]
