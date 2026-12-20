"""The account use cases beyond the profile: password, sessions, settings and usage."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import delete, select, update

from khoailanggraph.agents.requirements_engineering import definition as wf
from khoailanggraph.features.me import account_schemas as schemas
from khoailanggraph.features.me import hashing, service
from khoailanggraph.features.me.messages import (
    MONTH_INVALID,
    PASSWORD_TOO_SHORT,
    PASSWORD_UNCHANGED,
    PASSWORD_WRONG,
    SESSION_NOT_FOUND,
    SETTING_IS_NULL,
)
from khoailanggraph.features.me.models import ModelSettingsRow, SessionRow, UserRow, UserSettingsRow
from khoailanggraph.features.projects.validation import model_problems, run_defaults_problems
from khoailanggraph.features.runs import usage as run_usage
from khoailanggraph.features.runs.models import RunRow, RunStepRow
from khoailanggraph.llm.usage import Usage, add_usage, usage_of, zero_usage
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.shared.types.errors import (
    FieldProblem,
    field_invalid,
    fields_invalid,
    invalid_request,
    not_found,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.me.schemas import UserSettingsPatch

GROUPS = ("day", "project", "agent_role", "model")
MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


async def change_password(
    session: AsyncSession,
    user: UserRow,
    current_session_id: UUID | None,
    body: schemas.PasswordBody,
    min_length: int,
) -> None:
    """Change the password to one of at least `min_length` characters and revoke every other
    session of the user."""
    stored = user.password_hash or ""
    if not stored or not hashing.verify_password(body.current_password, stored):
        raise field_invalid(field="current_password", message=PASSWORD_WRONG)
    if len(body.new_password) < min_length:
        msg = PASSWORD_TOO_SHORT.format(length=min_length)
        raise field_invalid(field="new_password", message=msg)
    if body.new_password == body.current_password:
        raise field_invalid(field="new_password", message=PASSWORD_UNCHANGED)
    user.password_hash = hashing.hash_password(body.new_password)
    user.updated_at = utcnow()
    statement = update(SessionRow).where(
        SessionRow.user_id == user.id, SessionRow.revoked_at.is_(None)
    )
    if current_session_id is not None:
        statement = statement.where(SessionRow.id != current_session_id)
    await session.execute(
        statement.values(revoked_at=utcnow()).execution_options(synchronize_session=False)
    )


async def list_sessions(
    session: AsyncSession, user: UserRow, current_session_id: UUID | None
) -> list[schemas.SessionView]:
    """The sessions that are not revoked and not expired, the most recently seen first."""
    rows = (
        await session.scalars(
            select(SessionRow)
            .where(
                SessionRow.user_id == user.id,
                SessionRow.revoked_at.is_(None),
                SessionRow.expires_at > utcnow(),
            )
            .order_by(SessionRow.last_seen_at.desc())
        )
    ).all()
    return [
        schemas.SessionView(
            id=str(row.id),
            expires_at=row.expires_at,
            last_seen_at=row.last_seen_at,
            user_agent=row.user_agent,
            ip_address=row.ip_address,
            created_at=row.created_at,
            current=row.id == current_session_id,
        )
        for row in rows
    ]


async def revoke_session(session: AsyncSession, user: UserRow, session_id: UUID) -> None:
    """Revoke one session of the user; a session that is revoked, expired or not theirs is 404."""
    row = await session.get(SessionRow, session_id)
    if (
        row is None
        or row.user_id != user.id
        or row.revoked_at is not None
        or row.expires_at <= utcnow().replace(tzinfo=None)
    ):
        raise not_found(SESSION_NOT_FOUND)
    row.revoked_at = utcnow()


async def update_settings(
    session: AsyncSession, user: UserRow, body: UserSettingsPatch
) -> UserSettingsRow:
    """Change the settings that the body names, after checking all of them."""
    given = {name: getattr(body, name) for name in body.model_fields_set}
    problems: list[FieldProblem] = [
        {"field": name, "message": SETTING_IS_NULL}
        for name, value in sorted(given.items())
        if value is None
    ]
    if body.default_run_config is not None:
        problems += run_defaults_problems("default_run_config", body.default_run_config)
    if problems:
        raise fields_invalid(problems)
    row = await service.load_settings(session, str(user.id))
    if not given:
        return row
    if body.default_run_config is not None:
        del given["default_run_config"]
        row.default_run_config_json = body.default_run_config.model_dump_json().encode("utf-8")
    for name, value in given.items():
        setattr(row, name, value)
    row.updated_at = utcnow()
    await session.flush()
    return row


async def model_settings(session: AsyncSession, user: UserRow) -> list[schemas.ModelSetting]:  # noqa: D103 - older than the rule
    rows = (
        await session.scalars(
            select(ModelSettingsRow)
            .where(ModelSettingsRow.user_id == user.id)
            .order_by(ModelSettingsRow.agent_role)
        )
    ).all()
    return [
        schemas.ModelSetting(
            agent_role=row.agent_role, model_id=row.model_id, temperature=row.temperature
        )
        for row in rows
    ]


async def replace_model_settings(
    session: AsyncSession, user: UserRow, body: schemas.ModelSettingsBody
) -> list[schemas.ModelSetting]:
    """Replace the model of each role the user chose; every role is a role of the workflow, given
    once, with a model of the catalog that may serve it."""
    roles = set(wf.agent_roles())
    problems: list[FieldProblem] = []
    seen: set[str] = set()
    for index, item in enumerate(body.items):
        prefix = f"items.{index}"
        if item.agent_role not in roles:
            problems.append({"field": f"{prefix}.agent_role", "message": "Not an agent role."})
        elif item.agent_role in seen:
            problems.append({"field": f"{prefix}.agent_role", "message": "Given more than once."})
        seen.add(item.agent_role)
        if item.agent_role in roles:
            for problem in model_problems("models", {item.agent_role: item.model_id}):
                problems.append({"field": f"{prefix}.model_id", "message": problem["message"]})  # noqa: PERF401 - older than the rule
        if item.temperature is not None and not 0 <= item.temperature <= 1:
            problems.append({"field": f"{prefix}.temperature", "message": "From 0 to 1."})
    if problems:
        raise fields_invalid(problems)
    await session.execute(delete(ModelSettingsRow).where(ModelSettingsRow.user_id == user.id))
    for item in body.items:
        session.add(
            ModelSettingsRow(
                user_id=user.id,
                agent_role=item.agent_role,
                model_id=item.model_id,
                temperature=item.temperature,
            )
        )
    await session.flush()
    return await model_settings(session, user)


def _totals(usage: Usage) -> schemas.UsageTotals:
    return schemas.UsageTotals(**usage)


async def usage_of_month(
    session: AsyncSession,
    user: UserRow,
    month: str | None,
    group_by: str | None,
    default_budget_usd: float | None,
) -> schemas.UsageView:
    """The tokens and the cost of the user in a month: the total and, when asked, the groups.
    A user with no budget of their own has the default."""
    if month is not None and not MONTH_PATTERN.match(month):
        raise invalid_request(MONTH_INVALID)
    if group_by is not None and group_by not in GROUPS:
        msg = f"group_by is one of {', '.join(GROUPS)}."
        raise invalid_request(msg)
    start, end = run_usage.month_bounds(month)
    rows = (
        await session.execute(
            select(RunStepRow, RunRow.project_id)
            .join(RunRow, RunRow.id == RunStepRow.run_id)
            .where(
                RunRow.started_by == user.id,
                RunStepRow.started_at >= start.replace(tzinfo=None),
                RunStepRow.started_at < end.replace(tzinfo=None),
            )
        )
    ).all()
    total = zero_usage()
    groups: dict[str, Usage] = {}

    def add(
        usage: Usage,
        day: str,
        project_id: Any,  # noqa: ANN401 - older than the rule
        agent_role: str | None,
        model: str | None,
    ) -> None:
        nonlocal total
        total = add_usage(total, usage)
        key: Any = {
            "day": day,
            "project": str(project_id),
            "agent_role": agent_role,
            "model": model,
        }.get(group_by or "")
        if key is not None:
            groups[key] = add_usage(groups.get(key, zero_usage()), usage)

    for step, project_id in rows:
        add(
            usage_of(step.usage_json),
            step.started_at.strftime("%Y-%m-%d"),
            project_id,
            step.agent_role,
            step.model_id,
        )
    # The assistant answers before any run exists, so its turns stand beside the steps rather than
    # under one: without them the view would show a smaller month than the one that was spent.
    for turn in await run_usage.assistant_turns_in(session, UUID(str(user.id)), start, end):
        add(
            usage_of(turn.usage_json),
            turn.created_at.strftime("%Y-%m-%d"),
            turn.project_id,
            "assistant",
            turn.model_id,
        )
    ordered = sorted(
        groups.items(),
        key=(lambda pair: pair[0])
        if group_by == "day"  # noqa: PLR2004 - older than the rule
        else (lambda pair: (-pair[1]["cost_usd"], pair[0])),
    )
    budget = user.monthly_budget_usd if user.monthly_budget_usd is not None else default_budget_usd
    return schemas.UsageView(
        month=start.strftime("%Y-%m"),
        budget_usd=budget,
        total=_totals(total),
        groups=[schemas.UsageGroup(key=key, usage=_totals(usage)) for key, usage in ordered],
    )


def current_session_id(value: object) -> UUID | None:  # noqa: D103 - older than the rule
    return value if isinstance(value, UUID) else None
