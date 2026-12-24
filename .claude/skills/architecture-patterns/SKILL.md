---
name: architecture-patterns
description: Implement proven backend architecture patterns including Clean Architecture, Hexagonal Architecture, and Domain-Driven Design. Use this skill when designing clean architecture for a new microservice, when refactoring a monolith to use bounded contexts, when implementing hexagonal or onion architecture patterns, or when debugging dependency cycles between application layers.
---

# Architecture Patterns

## Local rules (they override the rest of this skill)

- Ports in Python are `typing.Protocol` classes or `Callable` aliases, not `ABC` base classes. An adapter, and a fake in a test, names the port it implements as its base (`class InMemoryUserRepository(UserRepository)`), as `implements` does in Java, so the type checker checks it where it is written and its import shows the direction it depends in.
- A use case raises the error type of the project (an error with a code that the HTTP layer maps to a status) instead of returning a `success` flag; the caller cannot forget to check it.
- For a modular monolith (several bounded contexts in one deploy), read `evolutionary-modular-architecture` as well; for the mapping from Spring Boot terms, read `clean-architecture-python/references/spring-boot-mapping.md`; for the full rules of a Python backend, read `clean-architecture-python`.

Master proven backend architecture patterns including Clean Architecture, Hexagonal Architecture, and Domain-Driven Design to build maintainable, testable, and scalable systems.

**Given:** a service boundary or module to architect.
**Produces:** layered structure with clear dependency rules, interface definitions, and test boundaries.

## When to Use This Skill

- Designing new backend services or microservices from scratch
- Refactoring monolithic applications where business logic is entangled with ORM models or HTTP concerns
- Establishing bounded contexts before splitting a system into services
- Debugging dependency cycles where infrastructure code bleeds into the domain layer
- Creating testable codebases where use-case tests do not require a running database
- Implementing domain-driven design tactical patterns (aggregates, value objects, domain events)

## Core Concepts

### 1. Clean Architecture (Uncle Bob)

**Layers (dependency flows inward):**

- **Entities**: Core business models, no framework imports
- **Use Cases**: Application business rules, orchestrate entities
- **Interface Adapters**: Controllers, presenters, gateways — translate between use cases and external formats
- **Frameworks & Drivers**: UI, database, external services — all at the outermost ring

**Key Principles:**

- Dependencies point inward only; inner layers know nothing about outer layers
- Business logic is independent of frameworks, databases, and delivery mechanisms
- Every layer boundary is crossed via an abstract interface
- Testable without UI, database, or external services

### 2. Hexagonal Architecture (Ports and Adapters)

**Components:**

- **Domain Core**: Business logic lives here, framework-free
- **Ports**: Abstract interfaces that define how the core interacts with the outside world (driving and driven)
- **Adapters**: Concrete implementations of ports (PostgreSQL adapter, Stripe adapter, REST adapter)

**Benefits:**

- Swap implementations without touching the core (e.g., replace PostgreSQL with DynamoDB)
- Use in-memory adapters in tests — no Docker required
- Technology decisions deferred to the edges

### 3. Domain-Driven Design (DDD)

**Strategic Patterns:**

- **Bounded Contexts**: Isolate a coherent model for one subdomain; avoid sharing a single model across the whole system
- **Context Mapping**: Define how contexts relate (Anti-Corruption Layer, Shared Kernel, Open Host Service)
- **Ubiquitous Language**: Every term in code matches the term used by domain experts

**Tactical Patterns:**

- **Entities**: Objects with stable identity that change over time
- **Value Objects**: Immutable objects identified by their attributes (Email, Money, Address)
- **Aggregates**: Consistency boundaries; only the root is accessible from outside
- **Repositories**: Persist and reconstitute aggregates; abstract over the storage mechanism
- **Domain Events**: Capture things that happened inside the domain; used for cross-aggregate coordination

## Testing — In-Memory Adapters

The hallmark of correctly applied Clean Architecture is that every use case can be exercised in a plain unit test with no real database, no Docker, and no network:

```python
# tests/unit/test_create_user.py
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.users.application.create_user import CreateUser, NewUser
from app.users.domain.repositories import UserRepository
from app.users.domain.user import User
from app.shared.errors import AppError, ErrorCode

NOW = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass
class InMemoryUserRepository(UserRepository):
    """The users in a dict, for the tests of the use cases."""

    users: dict[UUID, User] = field(default_factory=dict)

    async def by_email(self, email: str) -> User | None:
        return next((user for user in self.users.values() if user.email == email), None)

    async def add(self, user: User) -> None:
        self.users[user.id] = user


async def test_a_new_user_is_added() -> None:
    repository = InMemoryUserRepository()
    create_user = CreateUser(repository, clock=lambda: NOW, new_id=uuid4)

    user = await create_user(NewUser(email="alice@example.com", name="Alice"))

    assert repository.users[user.id].email == "alice@example.com"


async def test_a_taken_email_is_refused() -> None:
    repository = InMemoryUserRepository()
    create_user = CreateUser(repository, clock=lambda: NOW, new_id=uuid4)
    await create_user(NewUser(email="alice@example.com", name="Alice"))

    with pytest.raises(AppError) as raised:
        await create_user(NewUser(email="alice@example.com", name="Alice 2"))

    assert raised.value.code == ErrorCode.CONFLICT
```

## Troubleshooting

### Use case tests require a running database

Business logic has leaked into the infrastructure layer. Move all database calls behind an `IRepository` interface and inject an in-memory implementation in tests (see Testing section above). The use case constructor must accept the abstract port, not the concrete class.

### Circular imports between layers

A common symptom is `ImportError: cannot import name X` between `use_cases` and `adapters`. This happens when a use case imports a concrete adapter class instead of the abstract port. Enforce the rule: `use_cases/` imports only from `domain/` (entities and interfaces). It must never import from `adapters/` or `infrastructure/`.

### Framework decorators appearing in domain entities

If SQLAlchemy `Column()` or Pydantic `Field()` annotations appear on domain entities, the entity is no longer pure. Create a separate ORM model in `adapters/repositories/` and map to/from the domain entity in the repository's `_to_entity()` method.

### All logic ending up in controllers

When the controller grows beyond HTTP parsing and response formatting, extract the logic into a use case class. A controller method should do three things only: parse the request, call a use case, map the response.

### Value objects raising errors too late

Validate invariants in `__post_init__` (Python) or the constructor so an invalid `Email` or `Money` cannot be constructed at all. This surfaces bad data at the boundary, not deep inside business logic.

### Context bleed across bounded contexts

If the `Order` context is importing `User` entities from the `Identity` context, introduce an Anti-Corruption Layer. The `Order` context should hold its own lightweight `CustomerId` value object and only call the `Identity` context through an explicit interface.

## Advanced Patterns

For detailed DDD bounded context mapping, full multi-service project trees, Anti-Corruption Layer implementations, and Onion Architecture comparisons, see:

- [`references/advanced-patterns.md`](references/advanced-patterns.md)

## Related Skills

- `microservices-patterns` — Apply these architecture patterns when decomposing a monolith into services
- `cqrs-implementation` — Use Clean Architecture as the structural foundation for CQRS command/query separation
- `saga-orchestration` — Sagas require well-defined aggregate boundaries, which DDD tactical patterns provide
- `event-store-design` — Domain events produced by aggregates feed directly into an event store

## Source

Vendored from github.com/wshobson/agents (plugins/backend-development/skills/architecture-patterns), commit a6ee654, 2026-12-23. MIT license. Changes of this repo: the section "Local rules" added at the top; the testing example rewritten with a fake that names its Protocol as base and a raised error; `references/details.md` removed (it repeats `clean-architecture-python` with ABC ports and success flags); in `references/advanced-patterns.md` the multi-service tree and the DI-library wiring removed, the ACL port made a Protocol, and the event time and the use case result fixed. In `references/advanced-patterns.md`, the port `CatalogClientPort` became `CatalogClient`, since a port takes no `Port` suffix.
