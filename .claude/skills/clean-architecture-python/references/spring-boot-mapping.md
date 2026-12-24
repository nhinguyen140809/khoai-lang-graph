# Spring Boot to Python (FastAPI, SQLAlchemy) mapping

For a reader who thinks in Spring Boot: the same roles, and what plays them in a FastAPI backend with SQLAlchemy and a modular monolith.

| Spring Boot | Python backend | Notes |
| --- | --- | --- |
| `@Entity` (JPA) | SQLAlchemy model (`*Row`) in `infrastructure/` | The persistence model; never the domain entity. |
| Domain entity (plain class) | `@dataclass` in `domain/` | Holds the rules and the lifecycle methods. |
| Value object (`record`) | `@dataclass(frozen=True, slots=True)` | Validated in `__post_init__` or a factory. |
| `enum` | `StrEnum` | Stored as text by a `TypeDecorator`; one enum per closed set. |
| Repository interface (port) | `typing.Protocol` in `domain/repositories.py` | Split read and write by use. |
| `class X implements Port` | `class X(Port)`, the Protocol as base | The type checker checks the class; the import shows the dependency. |
| Adapter over a shared or library class | `class X(SharedClass, Port)` in the module's `infrastructure/` | Shared code imports no module, so the module's subclass names the port. |
| `@Repository` adapter | `Sql*Repository` in `infrastructure/` | Maps rows to entities; never commits. |
| `@Service` / use case | Class in `application/` with constructor injection | Orders the calls; the entity decides. |
| `@Transactional` | The session of the request, committed once at its end | A job opens and commits its own session. |
| `@RestController` | FastAPI `APIRouter` in `infrastructure/router.py` | Parses, calls the use case, maps the DTO. |
| Request and response DTO | Pydantic models in `infrastructure/schemas.py` | Pydantic stays at the HTTP edge. |
| `@ControllerAdvice` | Exception handlers that map the error code to a status | The use case raises; the edge answers. |
| `@Configuration` + `@Bean` | Composition root (app container, plain or a `dependency_injector` container) | The only place that imports the container library. |
| Constructor injection | `__init__` parameters plus FastAPI `Depends` | The class never imports the container library. |
| `@Qualifier` / profiles | Settings that choose the adapter at the root | Environment-specific values come from config. |
| `ApplicationEventPublisher` | Jobs enqueued in the same transaction (outbox) | Handled after the commit, idempotent. |
| Spring Modulith (module API, `ApplicationModules.verify()`) | Module `__init__.py` exporting a facade, import-linter contracts | A module imports only another module's package root. |
| `@WebMvcTest` / slice tests | `httpx.AsyncClient` against the app, in-memory fakes of the ports | Domain and use-case tests need no database. |
| `Clock` bean | `Clock` callable injected through the constructor | Same for id generation. |
