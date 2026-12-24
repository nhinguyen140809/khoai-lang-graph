---
name: clean-architecture-python
description: Provides implementation patterns for Clean Architecture, Hexagonal Architecture (Ports & Adapters), and Domain-Driven Design in Python applications with FastAPI or Flask. Use when designing maintainable backends with separation of concerns, implementing repository patterns, creating entities/value objects/aggregates, or structuring domain logic independent of frameworks for testability.
---

# Clean Architecture, DDD & Hexagonal Architecture for Python

## Local rules (they override the rest of this skill)

The examples below already follow these rules; when another source shows otherwise, these win.

Layers and wiring
- **Ports are `typing.Protocol` classes or `Callable` aliases**, not `ABC` classes, split by use: a read and a write repository (`UserReadRepository`, `UserWriteRepository`), and one that extends both (`UserRepository`) for the use cases that read and write, so that each caller depends only on what it uses and a fake implements all of what it names. An implementation, a fake in a test included, names the port it implements as its base (`class SqlUserRepository(UserRepository)`), as `implements` does in Java: the type checker checks the class where it is written, and its import shows the direction it depends in. Only the lower side declares a port, so that import keeps the one direction; two modules that each declared a port for the other would import each other. A class of the shared code that already has the methods of a port cannot name it, since shared code imports no module: the infrastructure of the module subclasses it and names the port too (`class OpaqueSessionTokens(OpaqueTokens, SessionTokens)`). Another module reaches an adapter through a function of the package that returns the port (`item_directory(db) -> ItemDirectory`), never through the class of its infrastructure. Only what has no class of the project stays structural: a `Callable` port or a callback `Protocol` (one `__call__`, for keyword arguments that `Callable` cannot express), filled by a function or a bound method, and a `Protocol` that describes a class of a library.
- **A repository never commits.** The unit of work is the request (or the job): one session, committed once by the code that opened it, so that every repository one use case calls commits together.
- **A DI library stays in the composition roots.** A project may wire its objects with a container library (such as `dependency_injector`) or with plain constructors; either way only the composition roots import it, and an import-linter contract says so. Domain, application and module code take their dependencies as constructor parameters and never use `@inject` or a provider; FastAPI dependencies read what the root built. When a module needs several ports from the root, they travel as one frozen dataclass under one key, so that a port left out fails the type check.
- **Time and ids come in through the constructor** (`Clock`, `IdSource`): never `datetime.utcnow()` (deprecated and naive), `datetime.now()` or `uuid4()` inside the domain or a use case.
- **A use case raises a domain error with a code** (not found, invalid state, field problems) and returns the entity or a frozen DTO; it never returns a `success` flag.
- **Module boundaries are checked by a tool** (import-linter contracts in CI). Another module is reached only through its facade and its frozen DTOs; a type that several modules show but none may import from its owner goes to a shared kernel, and only shapes that need Pydantic go to the HTTP layer.
- Inside a module of a modular monolith, keep the layer folders `domain/`, `application/`, `infrastructure/` when the project already uses them (see `evolutionary-modular-architecture` for the module rules).

Entities
- **An entity changes only through its methods**, named in the domain language (`rename`, `archive`, `restore`, `delete`, `revoke`), and each method checks the state it starts from. The application never assigns a lifecycle field.
- **Deleted is final**: a change of a deleted entity answers as a missing one (`404`). A move to the state the entity is in changes nothing and leaves `updated_at` alone.
- Logic that knows no domain (soft deletion, a partial change of named fields) is written once in the shared code and used by every entity, with the entity passing in what differs (its not-found message, its field enum).
- One concept has one word in every signature: the time of a change is `now: datetime` everywhere, not `at` in some methods.

Types
- **A closed set of values is one `StrEnum`**, used as it is by the column (a `TypeDecorator` over a string needs no migration), the domain, the port, the Pydantic schema and the query parameter. A `Literal` with the same values, a `NewType` over `str` or a `cast` between them is a copy that drifts.
- Before adding an enum, grep its values: two enums with the same meaning in one context are one. Two modules that each own a lifecycle may keep their own enum with the same values, since either may gain a state.
- A string parameter that takes only some values is a closed set: type it with the enum and let the type checker list the callers. A request field that a rule checks with its own message stays a string in the schema and becomes the enum after the check.
- Every enum becomes a component of the OpenAPI schema; compare the schema before and after a change and list what changed.

## Overview

This skill provides comprehensive guidance for implementing Clean Architecture, Hexagonal Architecture (Ports & Adapters), and Domain-Driven Design patterns in Python applications. It focuses on creating maintainable, testable, and framework-independent business logic through proper separation of concerns.

### Core Concepts

**Layered Architecture (Clean Architecture)** - Dependencies flow inward, inner layers know nothing about outer layers:

```
+-------------------------------------+
|  Infrastructure (Frameworks, DB)   |  <- Outer layer
+-------------------------------------+
|  Adapters (Controllers, Repos)     |
+-------------------------------------+
|  Use Cases (Application Logic)     |
+-------------------------------------+
|  Domain (Entities, Value Objects)  |  <- Inner layer
+-------------------------------------+
```

**Layers:**
- **Domain**: Entities, value objects, domain events, repository interfaces
- **Use Cases**: Application business rules, orchestrate domain objects
- **Adapters**: Interface implementations (controllers, repositories, gateways)
- **Infrastructure**: Framework configuration, database connections, external clients

**Hexagonal Architecture (Ports & Adapters)**
- **Ports**: Interfaces defining what the application needs
- **Adapters**: Concrete implementations of ports
- **Domain Core**: Business logic with no external dependencies

**Domain-Driven Design Tactical Patterns**
- **Entities**: Objects with identity and lifecycle
- **Value Objects**: Immutable objects defined by attributes
- **Aggregates**: Consistency boundaries with aggregate roots
- **Repositories**: Persistence abstraction for aggregates
- **Domain Events**: Capture significant occurrences in the domain

## When to Use

- Designing new Python backend systems with separation of concerns
- Refactoring tightly coupled code into layered architectures
- Implementing domain-driven design with bounded contexts
- Creating testable business logic independent of frameworks
- Building applications with FastAPI or Flask using clean patterns
- Setting up repository patterns with SQLAlchemy or async databases
- Implementing use case patterns with proper dependency injection

## Instructions

### 1. Define the Project Structure

Create the layered directory structure following the dependency rule. In a modular monolith, each module holds these three layers:

```
app/
+-- <module>/
|   +-- domain/               # Entities, value objects, repository Protocols - no framework
|   +-- application/          # Use cases and the ports they need from outside
|   +-- infrastructure/       # SQLAlchemy rows and repositories, routers, Pydantic schemas
|   +-- __init__.py           # The facade and the DTOs other modules may import
+-- shared/                   # Types and building blocks that know no domain
+-- platform/                 # Database, HTTP helpers, jobs, configuration
+-- container.py              # Composition root: builds every object with its constructor
+-- main.py                   # Application factory
```

### 2. Implement the Domain Layer

Start from the innermost layer with no external dependencies:

1. Create Value Objects using frozen dataclasses with validation in `__post_init__`
2. Define Entities with identity and methods that guard their state changes
3. Define Repository Interfaces (Ports) as `Protocol` classes, split by use
4. Keep all domain logic in entities - avoid anemic models

### 3. Implement the Use Cases Layer

Create application-specific business rules:

1. Define frozen dataclasses for the input of a use case
2. Create Use Case classes that receive the ports, the clock and the id source through the constructor
3. Implement methods named after the operation that orchestrate domain objects
4. Raise domain errors with a code; return the entity or a frozen DTO

### 4. Implement the Adapter Layer

Create concrete implementations of domain interfaces:

1. Implement Repository classes that name their Protocol as base
2. Use SQLAlchemy async sessions; never commit inside a repository
3. Map between domain entities and database rows
4. Create FastAPI routers that parse the request, call the use case and map the response

### 5. Implement the Infrastructure Layer

Configure frameworks and external dependencies:

1. Set up database connections and one session per request
2. Build every object in the composition root with its constructor
3. Expose what the root built through FastAPI dependencies
4. Define application settings and configuration

### 6. Create the Application Entry Point

Build the FastAPI application:

1. Build the container in the application factory
2. Configure application lifespan (startup/shutdown)
3. Register routers, exception handlers and middleware
4. Export the application factory function

### 7. Write Tests

Test each layer in isolation:

1. Unit test use cases with in-memory fakes of the ports and a fixed clock
2. Unit test domain entities and value objects
3. Integration test adapters with test databases
4. End-to-end test the full application stack

## Examples

### Example 1: Domain Layer - Value Object & Entity

```python
# users/domain/email.py
import re
from dataclasses import dataclass

_EMAIL_PATTERN = re.compile(r"^[\w.-]+@[\w.-]+\.\w+$")


@dataclass(frozen=True, slots=True)
class Email:
    value: str

    def __post_init__(self) -> None:
        if not _EMAIL_PATTERN.match(self.value):
            raise ValueError(f"Invalid email: {self.value}")


# users/domain/user.py
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from app.shared.errors import not_found
from app.users.domain import messages
from app.users.domain.email import Email


class UserStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


@dataclass(slots=True, kw_only=True)
class User:
    id: UUID
    email: Email
    name: str
    status: UserStatus
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None

    def disable(self, now: datetime) -> None:
        """Stop the user from signing in; disabling a disabled user changes nothing."""
        self._check_not_deleted()
        if self.status is not UserStatus.DISABLED:
            self.status = UserStatus.DISABLED
            self.updated_at = now

    def may_sign_in(self) -> bool:
        return self.deleted_at is None and self.status is UserStatus.ACTIVE

    def _check_not_deleted(self) -> None:
        if self.deleted_at is not None:
            raise not_found(messages.USER_NOT_FOUND)
```

### Example 2: Repository Ports (Protocols)

```python
# users/domain/repositories.py
from typing import Protocol
from uuid import UUID

from app.users.domain.email import Email
from app.users.domain.user import User


class UserReadRepository(Protocol):
    async def by_id(self, user_id: UUID) -> User | None: ...
    async def by_email(self, email: Email) -> User | None: ...


class UserWriteRepository(Protocol):
    async def add(self, user: User) -> None: ...
    async def save(self, user: User) -> None: ...


class UserRepository(UserReadRepository, UserWriteRepository, Protocol):
    """For the use cases that read and write the users."""
```

### Example 3: Use Case Layer

```python
# users/application/create_user.py
from dataclasses import dataclass

from app.shared.clock import Clock
from app.shared.errors import conflict, fields_invalid
from app.shared.ids import IdSource
from app.users.domain import messages
from app.users.domain.email import Email
from app.users.domain.repositories import UserRepository
from app.users.domain.user import User, UserStatus


@dataclass(frozen=True, slots=True, kw_only=True)
class NewUser:
    email: str
    name: str


class CreateUser:
    def __init__(self, users: UserRepository, *, clock: Clock, new_id: IdSource) -> None:
        self._users = users
        self._clock = clock
        self._new_id = new_id

    async def __call__(self, new_user: NewUser) -> User:
        try:
            email = Email(new_user.email)
        except ValueError:
            raise fields_invalid([{"field": "email", "message": messages.EMAIL_INVALID}]) from None
        if await self._users.by_email(email) is not None:
            raise conflict(messages.EMAIL_TAKEN)
        now = self._clock()
        user = User(
            id=self._new_id(),
            email=email,
            name=new_user.name.strip(),
            status=UserStatus.ACTIVE,
            created_at=now,
            updated_at=now,
        )
        await self._users.add(user)
        return user
```

### Example 4: Adapter Layer - Repository Implementation

```python
# users/infrastructure/repositories.py
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.users.domain.email import Email
from app.users.domain.repositories import UserRepository
from app.users.domain.user import User
from app.users.infrastructure.models import UserRow


class SqlUserRepository(UserRepository):
    """It flushes but never commits: the request owns the commit."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, user_id: UUID) -> User | None:
        row = await self._db.get(UserRow, user_id)
        return None if row is None else _user_of(row)

    async def by_email(self, email: Email) -> User | None:
        row = await self._db.scalar(select(UserRow).where(UserRow.email == email.value))
        return None if row is None else _user_of(row)

    async def add(self, user: User) -> None:
        self._db.add(_row_of(user))
        await self._db.flush()

    async def save(self, user: User) -> None:
        row = await self._db.get_one(UserRow, user.id)
        row.name, row.status = user.name, user.status
        row.updated_at, row.deleted_at = user.updated_at, user.deleted_at
        await self._db.flush()


def _user_of(row: UserRow) -> User:
    return User(
        id=row.id,
        email=Email(row.email),
        name=row.name,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
        deleted_at=row.deleted_at,
    )


def _row_of(user: User) -> UserRow:
    return UserRow(
        id=user.id,
        email=user.email.value,
        name=user.name,
        status=user.status,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )
```

### Example 5: Composition Root

```python
# container.py
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from app.platform.settings import Settings
from app.shared.clock import Clock
from app.shared.ids import IdSource


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True, kw_only=True)
class Container:
    """Everything the requests share, built once at startup with plain constructors."""

    settings: Settings
    clock: Clock = utc_now
    new_id: IdSource = uuid4
```

### Example 6: FastAPI Router

```python
# users/infrastructure/router.py
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel

from app.platform.http.deps import DbSession, container_of
from app.users.application.create_user import CreateUser, NewUser
from app.users.infrastructure.repositories import SqlUserRepository

router = APIRouter(prefix="/users", tags=["users"])


class UserBody(BaseModel):
    email: str
    name: str


class UserResponse(BaseModel):
    id: str
    email: str
    name: str


def create_user(request: Request, db: DbSession) -> CreateUser:
    container = container_of(request.app)
    return CreateUser(SqlUserRepository(db), clock=container.clock, new_id=container.new_id)


@router.post("", status_code=status.HTTP_201_CREATED)
async def post_user(
    body: UserBody, create: Annotated[CreateUser, Depends(create_user)]
) -> UserResponse:
    """Parse, call the use case, map the response; an error raised by the use case becomes its
    status in the exception handler."""
    user = await create(NewUser(email=body.email, name=body.name))
    return UserResponse(id=str(user.id), email=user.email.value, name=user.name)
```

### Example 7: Application Entry Point

```python
# main.py
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.container import Container
from app.platform.http.errors import add_error_handlers
from app.platform.settings import Settings
from app.users.infrastructure import router as users


def create_app(settings: Settings | None = None) -> FastAPI:
    container = Container(settings=settings or Settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.container = container
        yield

    app = FastAPI(title="Clean Architecture API", lifespan=lifespan)
    add_error_handlers(app)
    app.include_router(users.router)
    return app
```

### Example 8: Unit Testing Use Cases

```python
# tests/test_create_user.py
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.shared.errors import AppError, ErrorCode
from app.users.application.create_user import CreateUser, NewUser
from app.users.domain.email import Email
from app.users.domain.repositories import UserRepository
from app.users.domain.user import User

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class InMemoryUserRepository(UserRepository):
    users: dict[UUID, User] = field(default_factory=dict)

    async def by_id(self, user_id: UUID) -> User | None:
        return self.users.get(user_id)

    async def by_email(self, email: Email) -> User | None:
        return next((user for user in self.users.values() if user.email == email), None)

    async def add(self, user: User) -> None:
        self.users[user.id] = user

    async def save(self, user: User) -> None:
        self.users[user.id] = user


def _create_user(users: InMemoryUserRepository) -> CreateUser:
    return CreateUser(users, clock=lambda: NOW, new_id=uuid4)


async def test_a_new_user_is_added_at_the_time_of_the_clock() -> None:
    users = InMemoryUserRepository()

    user = await _create_user(users)(NewUser(email="test@example.com", name=" Test "))

    assert (users.users[user.id].name, user.created_at) == ("Test", NOW)


async def test_a_taken_email_is_refused() -> None:
    users = InMemoryUserRepository()
    await _create_user(users)(NewUser(email="test@example.com", name="Test"))

    with pytest.raises(AppError) as raised:
        await _create_user(users)(NewUser(email="test@example.com", name="Other"))

    assert raised.value.code == ErrorCode.CONFLICT
```

## Best Practices

1. **Dependency Rule**: Dependencies must always point inward toward the domain - never outward
2. **Immutable Value Objects**: Always use frozen dataclasses for value objects with validation in `__post_init__`
3. **Rich Domain Models**: Put business logic in entities, not in services or use cases
4. **Use Cases as Orchestrators**: Use cases coordinate workflows but domain objects make decisions
5. **Async by Default**: Use async/await for all I/O operations to support modern async frameworks
6. **Pydantic at Boundary**: Use Pydantic models only at the API boundary, never in domain layer
7. **Repository per Aggregate**: Create one repository per aggregate root, not per entity
8. **Guarded Changes**: Each state change is a method of the entity that checks the state it starts from
9. **Dependency Injection**: Inject dependencies, the clock and the id source through constructors
10. **Errors, not flags**: Raise a domain error with a code; return the entity or a frozen DTO

## Constraints and Warnings

### Architecture Constraints

- **Dependency Rule**: Dependencies must always point inward toward the domain - never outward
- **Framework Independence**: Domain layer must have no framework dependencies (no FastAPI, SQLAlchemy, Pydantic imports)
- **Interface Segregation**: Keep repository interfaces focused and small - avoid god interfaces
- **Repository per Aggregate**: Create one repository per aggregate root, not per entity

### Implementation Constraints

- **Immutable Value Objects**: Always use frozen dataclasses for value objects
- **Rich Domain Models**: Put business logic in entities, not in services or use cases
- **Use Cases as Orchestrators**: Use cases coordinate workflows but domain objects make decisions
- **Async by Default**: Use async/await for all I/O operations to support modern async frameworks
- **Pydantic at Boundary**: Use Pydantic models only at the API boundary, not in domain layer

### Common Pitfalls to Avoid

- **Anemic Domain Models**: Entities with only getters/setters and no behavior violate DDD principles
- **Leaky Abstractions**: ORM models leaking into domain layer creates tight coupling
- **Fat Controllers**: Business logic in controllers instead of use cases defeats the architecture
- **Missing Abstractions**: Direct database calls in use cases break the dependency rule
- **Circular Dependencies**: Be careful with imports between layers - use dependency injection to avoid
- **Over-Engineering**: Not every CRUD app needs full DDD - evaluate complexity before applying

## References

- `references/spring-boot-mapping.md` - The roles of Spring Boot (entity, repository, service, `@Transactional`, `@ControllerAdvice`, Spring Modulith) and what plays them in a FastAPI backend

## Source

Vendored from github.com/giuseppe-trisciuoglio/developer-kit (plugins/developer-kit-python/skills/clean-architecture), commit fe73fb3, 2026-12-23. MIT license. Changes of this repo: renamed from `clean-architecture` to `clean-architecture-python`; the `allowed-tools` line removed so that the skill grants no tool without a prompt; the section "Local rules" added at the top; the project structure, the instructions, the eight examples and two best practices rewritten to follow those rules (Protocol ports that adapters name as their base, no commit in a repository, DI library only in the composition roots, injected clock and ids, errors instead of success flags, guarded entity methods); the two upstream references removed, since their examples contradict the rules; `references/spring-boot-mapping.md` added.
