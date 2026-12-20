# Thiết kế kiến trúc đích (target design)

Ngày 2026-12-04, cập nhật 2026-12-12. Bản thiết kế toàn diện dựa trên chức năng hiện có của
codebase (xem `codebase-audit.md` để biết hiện trạng và lý do đổi). Thiết kế KHÁC
implementation một cách có ý định: implementation chỉ là nguồn cho biết đang có gì và chỗ nào
không ổn.
Phong cách: modular monolith cắt theo chức năng (package-by-feature). Bên trong mỗi module,
code chia ba package `domain`, `application`, `infrastructure` theo các vòng của Clean
Architecture. Hexagonal (port và adapter) áp ở những seam có thay đổi thật, worker theo kế
hoạch nấc 3 (`scale-worker-plan.md`).
Mục 1, mục 2 và bảng import giữa module đồng bộ với mục "Structure of the Code" của chương 5
(System Design) trong report. Tài liệu này là bản nháp thiết kế của nhóm, chưa duyệt chung.
Bản bung chi tiết từng file lớn (trách nhiệm thật bên trong và interface của đơn vị mới) nằm
ở `large-file-decomposition.md`; vị trí class trong ba package của từng module nằm ở
`execution-classes.md` cho phần thực thi run.

## 1. Luật phụ thuộc

Code cắt trước hết theo chức năng: mỗi chức năng người dùng thấy là một module, cùng với
workflow, model access và execution (mục 2). Mỗi module chia ba package:

| Package | Vòng Clean Architecture | Nội dung | Được import |
|---|---|---|---|
| `domain` | Entities | rule và kiểu dữ liệu của module | shared types |
| `application` | Use Cases | operation (use case) của module và các interface nó cần, như repository interface | `domain` của module, shared types |
| `infrastructure` | Interface Adapters, Frameworks & Drivers | implement interface bằng bảng của module và adapter của dịch vụ ngoài; chứa endpoint (router, schema request và response) | `application` và `domain` của module, shared code |

`application` ở đây là vòng use case, không phải "API application" (chương trình nhận request).

Các luật:

1. **Trong một module**, import chỉ hướng vào trong: `infrastructure` -> `application` ->
   `domain`. Interface do `application` khai báo được implement ở `infrastructure` của cùng
   module.
2. **Giữa các module**, module chỉ import `domain` của module kia và những gì `application`
   của nó cung cấp (các operation và các interface để module khác implement). Không import
   `infrastructure`, bảng hay repository interface của module khác. Phần `domain` và
   `application` được import là public API của module.
3. **Không có vòng**: không module nào import module đang import nó. Module cần một module như
   vậy thì khai báo interface riêng cho module kia implement (cách phá vòng của Acyclic
   Dependencies Principle).
4. **Shared code** không import module nào. Chỉ `infrastructure` của module và entry point
   được import shared code, trừ shared types mà mọi package được import.
5. **Entry point** (API application, worker, evaluation harness) tạo implementation mà
   chương trình của nó cần rồi đưa cho các module (composition root).
6. **Workflow** chỉ import `domain` của Entries. Mọi thứ khác nó cần thì khai báo interface
   nhỏ của riêng nó, Execution implement (mục 3).
7. Một thao tác ghi xuyên module (ví dụ lưu kết quả một bước) chạy trong một transaction do
   `infrastructure` của bên gọi mở bằng shared database access; repository của các module
   được gọi tham gia transaction đó.
8. **Import `domain` của module khác** chỉ dành cho kiểu dùng chung: value object, enum,
   domain exception và rule dạng hàm thuần. Không tạo hay sửa entity của module khác; ghi dữ
   liệu của module đó phải qua operation trong `application` của nó, để rule toàn vẹn và
   transaction luôn do module chủ kiểm soát. Từ `application` của module khác chỉ import các
   operation và các interface được khai báo để module đó implement. Mỗi import trong bảng
   dưới đây ghi lý do; thêm import mới thì thêm một hàng lý do, và việc phân biệt entity với
   kiểu dùng chung do review kiểm tra vì import-linter không phân biệt được.
9. **Facade của module** (tùy chọn) là tên của class public API khi một thao tác phải phối
   hợp nhiều use case, hoặc khi cần cố định bề mặt API của module ở mức nhỏ: class
   `<Module>Facade` nằm trong `application` và được export qua `__init__`. Facade chỉ ủy quyền
   cho use case bên trong, không chứa business logic. Khi các operation của `application` đã
   gọn thì không thêm Facade, vì chính `application` đã là public API. Facade không tự ngăn
   được import thẳng vào bên trong module; việc đó do contract 2 ở danh sách dưới đây đảm
   nhiệm.

Import một module được phép thực hiện từ module khác (mọi import khác bị chặn):

| Module | Được import | Khai báo để module khác implement | Lý do |
|---|---|---|---|
| Accounts | không | không | |
| Projects | Accounts, Conversations, Documents, Entries, Comments, Runs, Exports | không | xóa dữ liệu của project ở mọi module |
| Conversations | không | kiểm tra run chưa xong của một conversation (Runs) | |
| Documents | không | không | |
| Entries | không | không | |
| Model access | không | không | |
| Comments | Entries | yêu cầu run xử lý comment (Runs) | comment gắn với entry |
| Workflow | `domain` của Entries | các interface của workflow chính (Execution) | cùng một rule áp dụng cho ghi từ bước chạy và ghi từ request, nên không lệch nhau |
| Assistant | Workflow | interface của assistant (Execution) | chưa ghi; nhóm bổ sung |
| Exports | Entries, Comments, Conversations, Documents | không | đọc dữ liệu để render ra định dạng xuất |
| Runs | Conversations, Comments, Entries, `domain` của Workflow | không | run thuộc conversation, và cấu trúc workflow có một nguồn duy nhất để đọc |
| Execution | Runs, Conversations, Documents, Entries, Comments, Model access, Workflow, Assistant | không | gom các module mà một bước dùng |

Projects chỉ import nhiều module để xóa dữ liệu của project; Execution gom các module mà một
bước dùng.

Đóng băng bằng import-linter, mỗi luật một contract:

1. Trong mỗi module: `infrastructure` -> `application` -> `domain` (không đi ngược).
2. Giữa các module: chỉ các import trong bảng trên; không import `infrastructure`, bảng hay
   repository interface của module khác.
3. Không vòng giữa các module.
4. `shared` không import module nào, và `shared/types` không import gì ngoài chính nó.
5. `workflow` chỉ import `domain` của `artifacts`; không import `api`, `worker`, `research`.

## 2. Cây thư mục đích

```
backend/src/khoailanggraph/
├── shared/                    # shared code, không import module nào
│   ├── types/                 # ApiError, Page, Cursor, clock, ids, blob serialize;
│   │                          # mọi package được import
│   ├── database/              # engine, session, transaction dùng chung
│   ├── security/              # hash mật khẩu, mã hóa key, giới hạn tốc độ request
│   ├── search/                # công cụ tìm web và bài báo (từ tools/)
│   └── settings/              # đọc setting một lần lúc khởi động, truyền tường minh
├── modules/                   # từng chức năng một module (từ features/)
│   ├── accounts/
│   ├── projects/
│   ├── threads/
│   ├── documents/
│   ├── artifacts/             # gồm rule của entry, trace link, content schema (từ domain/)
│   ├── comments/              # mới
│   ├── exports/
│   ├── runs/                  # run và bảng của nó, event log, queue, cấu hình, usage
│   ├── execution/             # thực thi run; không có bảng
│   ├── llm/                   # gọi provider (model access)
│   ├── workflow/              # definition, prompt, node, graph (từ agents/)
│   └── assistant/
├── api/                       # API application: app, middleware, deps, format lỗi,
│                              # gắn endpoint của các module
├── worker/                    # entry point của worker (nấc 2/3)
└── research/                  # evaluation harness: chạy workflow không cần API
```

Mỗi module có cấu trúc giống nhau:

```
modules/<tên>/
├── domain/           # rule và kiểu dữ liệu; chỉ import shared/types
├── application/      # operation (use case) và interface cần dùng
└── infrastructure/   # implement interface (bảng, adapter dịch vụ ngoài), endpoint
```

Ví dụ module runs, theo hình class của `execution-classes.md`:

```
modules/runs/
├── domain/           # Run (các transition và việc từ chối transition không hợp lệ),
│                     # RunConfig
├── application/      # RunService, RunConfigResolver, UsageQueries; interface
│                     # RunQueue, RunStateStore
└── infrastructure/   # bảng runs và event log, SqlRunQueue, DatabaseStateStore, router
```

Tên package dùng tên kỹ thuật đã có trong code (`threads`, `artifacts`, `llm`); tên trong cột
đầu là tên của module trong report. Các module ở bảng sau, kèm package hiện tại mà code đi ra:

| Module (tên trong report) | Package đích | Từ hiện tại | Nội dung chính |
|---|---|---|---|
| Accounts | `accounts` | `features/me` | tài khoản, đăng nhập, session |
| Projects | `projects` | `features/projects` | project, idea, setting, membership, xóa dữ liệu project |
| Conversations | `threads` | `features/threads` | thread và message |
| Documents | `documents` | `features/documents` | upload, lưu, đọc document của project |
| Entries | `artifacts` | `features/artifacts`, `domain/` | artifact, item, trace link, rule toàn vẹn, version |
| Comments | `comments` | mới (issue #132, #133) | comment của user trên entry |
| Exports | `exports` | `features/exports` | render artifact ra định dạng xuất |
| Runs | `runs` | `features/runs` (service, config, usage, router) | run, event log, queue, cấu hình run, usage |
| Execution | `execution` | `features/runs/executor.py` | thực thi run, guard, giữ state |
| Model access | `llm` | `llm/` | provider, model profile, key mã hóa, giới hạn chi phí; không lưu usage |
| Workflow | `workflow` | `agents/` | definition, prompt, node, routing, graph, interface cần từ ngoài |
| Assistant | `assistant` | `features/assistant` | chat trợ giúp; khai báo interface Project reader |

Execution không có bảng. Runs giữ run và bảng của nó, nên request chỉ đọc hoặc đổi run không
phụ thuộc các module mà việc thực thi một bước dùng. Model access không lưu usage: nó nhận
giới hạn chi phí và budget từ bên gọi dưới dạng số, rồi trả usage của từng call; Execution
đọc số tiền từ Runs, gọi Model access, rồi ghi usage trong một transaction ngắn riêng, nên
chi phí của một lần thử bị ngắt vẫn được ghi.

## 3. Các interface mà workflow cần từ ngoài

Nguyên tắc: interface sống cùng consumer (workflow cần gì thì workflow khai báo), adapter viết
structural Protocol (không kế thừa, như hiện tại). Mỗi role nhận đúng những interface mà task
của nó cần. Execution implement từng interface bằng cách gọi module ghi ở cột cuối.

| Interface | Dùng để | Implement bằng |
|---|---|---|
| Entry reader | đọc entry hiện tại của project, kèm version và link | Entries |
| Progress sink | báo event cho thấy tiến độ của bước | event log của Runs |
| Model client | gọi model của một role trong giới hạn chi phí và budget | Model access |
| Answer confidence | lấy độ tin cậy mà một model riêng gán cho câu trả lời, khi được bật | Model access |
| Document search | tìm web và bài báo | `shared/search` |
| Upload reader | đọc document user đã upload | Documents |
| Message reader | đọc message đang chờ | Conversations |
| Comment reader | đọc comment mà bước phải xử lý và các comment chưa giải quyết khác | Comments |
| Project reader (do Assistant khai báo) | đọc kết quả, comment, run và budget còn lại của project, không sửa gì | Entries, Comments, Runs, settings |

Workflow không ghi entry hay state. Khi một bước kết thúc, step execution (Execution) kiểm
tra kết quả bằng domain rule của Entries rồi lưu cùng state của run trong một transaction
ngắn. So với bản trước của tài liệu này, các port `ArtifactWriter`, `TraceWriter`,
`DirectiveSink`, `RunStateStore` và `BudgetGate` không còn là port của workflow: chúng thành
interface bên trong Runs và Execution.

Phía chương trình (entry point), thêm 2 port cho scale, nằm trong Runs:

| Port | Method | Adapter | Ai dùng |
|---|---|---|---|
| `RunStarter` | start(run_id, config) | `InlineStarter` (nấc 1, thread như hiện tại), `QueuedStarter` (nấc 2/3) | endpoint tạo run |
| `RunQueue` | enqueue(run_id), claim(worker_id), complete(run_id) | `SqlRunQueue` (dùng bảng runs, nấc 2), `PostgresRunQueue` (nấc 3) | Worker; QueuedStarter |

## 4. Class theo module (mỗi class đúng một trách nhiệm)

Vị trí chính xác của từng class trong ba package của module được chốt khi tách; luật ở mục 1
áp dụng cho mọi vị trí.

### workflow

| Class/file | Trách nhiệm |
|---|---|
| `definition/loader.py` | đọc definition.v*.json, validate bằng pydantic schema, trả object typed |
| `prompts/PromptRegistry` | trả prompt text của (role, version), từ file .md |
| `outputs/*` | pydantic model output theo role (từ outputs.py, tách file theo role); chọn version theo definition |
| `nodes/planner.py` ... `nodes/validation.py` | mỗi file nhóm node của 1-2 role: planner, corpus (corpus_builder), miner (stakeholder_miner), generator (persona_generator), interviewing (interviewer + persona_agent), analysis (analyst), engineering (requirement_engineer + backlog_manager), validation (validator), routing (intent_router), checkpoints (checkpoint_plan/personas/analysis/spec, ask_*, rework_elicitation) |
| `nodes/common.py` | `safe_node`, `_invoke` (qua Model client), lắp instruction; phần link/quote chuyển sang dùng domain của Entries |
| `routing.py` | các hàm conditional edge, đọc options từ definition (giữ) |
| `graph.py` | build_re_graph(interfaces): dịch definition sang StateGraph, node nhận interface qua configurable (giữ cách hiện tại) |

### runs

| Class | Trách nhiệm |
|---|---|
| `Run` | entity; mỗi operation là một transition, từ chối transition không hợp lệ |
| `RunService` | CRUD, list, chi tiết run (từ service.py) |
| `RunConfigResolver` | resolve config theo thứ tự request -> project -> setting rồi freeze (từ config.py) |
| `ResumeRules` | validate câu trả lời của interrupt (từ resume.py) |
| `UsageQueries` | tổng usage/cost cho budget và GET /me/usage (từ usage.py) |
| `RunViews` | DTO mapper run/message/interrupt/step (từ các hàm `*_output` trong service.py) |
| `RunQueue`, `SqlRunQueue` | claim run giữa worker (mục 5); mỗi write của run chỉ được nhận từ worker còn giữ claim |

### execution (tách từ executor.py 1.089 dòng)

| Class | Trách nhiệm |
|---|---|
| `StateAssembler` | dựng REState khởi tạo (project refs, artifact refs) và state resumed từ interrupt (từ `_started_state`, `_resumed_state`, `_project_refs`) |
| `RunExecution` | điều phối MỘT run: nhận state, walk graph, lưu state qua `RunStateStore`, chạy guard giữa các bước (từ RunWalker, không còn biết DB) |
| `StepExecution` | thực thi một bước, kiểm tra kết quả bằng domain rule và lưu kết quả cùng state trong một transaction ngắn |
| `StepGuard` (port nội bộ) | kiểm tra giữa hai bước; các guard: `CancelGuard`, `StepLimitGuard`, `MessageGuard` (message user gửi giữa chừng); thêm hành vi = append guard, không sửa RunExecution |
| `GraphWalker` | duy nhất import langgraph; invoke graph theo node, đọc stream events, đẩy notes sang Progress sink |
| `DocumentRestorer` | đưa documents về điểm retry bắt đầu (từ restore.py) |
| `AnsweringJob` | message của thread -> run assistance (từ answering.py) |
| adapter của interface workflow | implement các interface ở mục 3 bằng operation của module trong cột "Implement bằng" |

### artifacts (Entries)

| Class | Trách nhiệm |
|---|---|
| `domain/` | content schema, rule toàn vẹn của artifact, item và trace link, key generation, domain exception (từ `domain/` cũ) |
| `ArtifactRepository` | truy vấn: outline, nested outline, item view, matches (từ nửa đọc của service.py) |
| `SqlArtifactReader` / `SqlArtifactWriter` / `SqlTraceWriter` | repository đọc, ghi, ghi trace link (từ `SqlArtifactSink`); tham gia transaction do bên gọi mở |
| `ContentValidator` | validate_item_content + content schema (từ service.py) |
| `EditingService` | sửa entry của user (giữ editing.py) |
| `TraceabilityService` | trace link hai chiều (giữ traceability.py) |
| `RevisionPolicy` | khi nào tạo version mới, origin của thay đổi (từ bump_artifact, item_revision_row) |

### Các module còn lại

| Module | Class chính | Trách nhiệm |
|---|---|---|
| documents | `DocumentService`, `DocumentRepository` | upload, lưu, đọc documents của project |
| exports | `ExportService`, `Renderers` | render artifact ra định dạng xuất (renderers.py giữ) |
| projects | `ProjectService`, `ProjectValidation` | project CRUD, idea, setting (validation.py giữ) |
| threads (Conversations) | `ThreadService`, `MessageSequence` | thread và message (sequence.py giữ) |
| accounts | `AccountService`, `AuthHasher`, `MeRouter` | account, mật khẩu (hashing.py đổi tên AuthHasher); hash và mã hóa dùng `shared/security` |
| assistant | `AssistantService`, `AssistantRecorder`, `ReadTools` | chat trợ giúp, ghi cuộc trò chuyện, tool chỉ đọc (reads.py giữ) |
| comments | `CommentService`, `CommentRepository` | comment của user trên entry; chưa có code |

### llm (Model access)

| Class | Trách nhiệm |
|---|---|
| `ModelProfiles` | đọc models.yaml, profile của model id (giữ default_registry) |
| `ProviderRegistry` | map provider -> hàm dựng client; `register("openai", ...)`; thêm provider = đăng ký, không sửa if/elif (sửa OCP) |
| `ChatClient` | implement Model client; cache model theo role, lazy import provider, kiểm tra giới hạn chi phí và budget trước mỗi call, trả usage của call (từ UsageGate + _chat_turn) |

### shared/database và migrations

| Thành phần | Trách nhiệm |
|---|---|
| `models/` | bảng SQLAlchemy nằm trong `infrastructure` của module sở hữu (từ các models.py rải rác); mỗi module chỉ đọc bảng của mình |
| `migrations/` | alembic (giữ) |
| `engine.py` | tạo engine theo settings (sqlite hoặc postgres, một nơi duy nhất) |

### worker/ (nấc 2/3)

| Class/file | Trách nhiệm |
|---|---|
| `__main__.py` | entry point: dựng composition root kiểu worker (không web), chạy `Worker.serve()` |
| `Worker` | vòng lặp: claim run từ `RunQueue`, dựng `RunExecution`, chạy, complete; backoff khi hàng rỗng; chạy nhiều run cùng lúc tới một capacity là setting |
| `StuckRunSweeper` | run running mà heartbeat im quá timeout (worker chết) -> đặt lại queued |

### api/ (API application)

| Thành phần | Trách nhiệm |
|---|---|
| `api/` | tạo app, gắn endpoint của các module dưới `/api/v1`, kiểm tra session và membership của project, trả lỗi theo một format; KHÔNG tự dựng executor |
| `api/deps.py` | request scope: session, current user, idempotency (dùng `shared`) |

Composition root là nơi DUY NHẤT biết mọi implementation: mỗi entry point (API application,
worker, evaluation harness) tạo implementation mà chương trình của nó cần rồi đưa cho các
module. Chọn `RunStarter` theo config (inline hay queue).

## 5. Worker (nấc 3) trong thiết kế này

Luồng: API nhận request -> `RunService` ghi run (status queued) -> `RunStarter.start`
(QueuedStarter: chỉ đánh dấu, hoặc ghi queue nếu tách bảng) -> trả response ngay.
`Worker.claim()` lấy run bằng UPDATE có điều kiện (không hai worker nhận cùng run),
dựng `RunExecution` với cùng graph và interface như nấc 1, walk từng bước, mỗi bước commit
state qua `RunStateStore`. Chết giữa chừng: `StuckRunSweeper` đưa run về queued, worker
kế tiếp chạy tiếp từ state đã lưu. Đổi `engine.py` sang Postgres khi có worker thứ hai.

Điểm thiết kế quan trọng: `RunExecution` không biết nó đang chạy trong process API
hay worker; mọi khác biệt nằm ở `RunStarter` (API side) và `Worker` (entry). Đây là cái
giúp nấc 1 lên nấc 3 không đổi engine.

## 6. SOLID và design pattern trong thiết kế này

| Nguyên lý | Đảm bảo bằng |
|---|---|
| S | mỗi class ở mục 4 có đúng một trách nhiệm ghi rõ; file lớn nhất tách theo role (nodes) hoặc theo trách nhiệm (executor) |
| O | thêm provider: đăng ký vào ProviderRegistry; thêm node/edge/prompt: sửa definition.json; thêm hành vi giữa bước: append StepGuard; thêm worker: thêm process, không sửa code; thêm chức năng: thêm một module, các module khác không đổi |
| L | interface nhỏ với hợp đồng rõ + `safe_node` đồng nhất lỗi; không có cặp class biến thể thay hành vi của nhau; test hợp đồng từng interface trong CI |
| I | ArtifactSink 16 method không còn là interface của workflow; workflow nhận đúng các interface đọc ở mục 3, mỗi role chỉ nhận những interface task của nó cần |
| D | `application` khai báo interface, `infrastructure` implement; workflow chỉ import `domain` của Entries và interface của chính nó; module không import `infrastructure` của nhau; mọi wiring nằm ở composition root; adapter không import interface (structural) |

### Design pattern

| Pattern | Chỗ dùng | Lợi ích | Trạng thái |
|---|---|---|---|
| Facade | public API của module (mục 1, quy tắc 9) | bề mặt nhỏ; module khác không biết use case và bảng bên trong | tùy chọn |
| Chain of Responsibility | danh sách `StepGuard` chạy lần lượt trước mỗi bước | thêm guard là thêm một class, không sửa `RunExecution` | đã có trong thiết kế, chưa gọi tên |
| Decorator | `ChatClient` bọc việc kiểm tra giới hạn chi phí và budget quanh mỗi call tới model | giữ nguyên interface Model client, thêm kiểm soát mà không sửa provider | đã có trong thiết kế, chưa gọi tên |
| State | `Run` có các transition và từ chối transition không hợp lệ | quy tắc chuyển trạng thái nằm trong entity, không rải ra service | đã có, mô tả là state machine |
| Factory và Registry | `ProviderRegistry` đăng ký provider thay cho `if/elif` | thêm provider không sửa code cũ | đã có |
| Adapter | adapter của Execution implement interface của workflow bằng operation của module khác | workflow không biết module nào ở phía sau | đã có |
| Builder | `StateAssembler` dựng `REState` khởi tạo hoặc state resumed từ nhiều nguồn | tách việc lắp state khỏi việc chạy | gợi ý đặt tên |
| Observer | Projects phát sự kiện "project bị xóa", mỗi module khai báo `ProjectDeletionHandler` và tự đăng ký | Projects không import 7 module chỉ để xóa dữ liệu | gợi ý; đổi lại thứ tự xử lý khó đoán hơn và lỗi của từng handler phải xử lý riêng |
| Anti-Corruption Layer | module A dùng kiểu của module B hay đổi thì có một adapter trong `infrastructure` của A dịch sang kiểu của A | thay đổi của B chỉ ảnh hưởng một class | gợi ý, khi có import domain bị đổi thường xuyên |

Repository, Unit of Work (transaction chung mà các repository tham gia, mục 1 quy tắc 7), Registry
và Anti-Corruption Layer không thuộc GoF nhưng thường đi cùng thiết kế này. Một pattern chỉ
được thêm khi giải quyết một vấn đề đang có, vì mỗi pattern thêm class và độ phức tạp.

## 7. Bảng migration (cũ -> mới)

| Hiện tại | Đích |
|---|---|
| `api/errors.py`, `api/schemas.py` (Page, Cursor), `api/deps.py` (phần chung) | `shared/types` |
| `domain/` (artifacts, items, faces, content_schemas, rules, keys, links, registry) | `modules/artifacts/domain` |
| `domain/run_config` | `modules/runs/domain` |
| `agents/requirements_engineering/` | `modules/workflow` (đổi tên), nodes.py tách thành `nodes/<role>.py` |
| `agents/shared/` (catalogs, definition schema, phần prompt dùng chung) | `modules/workflow` (`definition/`, `prompts/`) |
| `agents/assistance/` | `modules/workflow`: graph thứ hai, gồm definition và prompt của assistant; `modules/assistant` giữ phần chat và interface Project reader |
| `agents/prompts.py` | `modules/workflow` (`prompts/`) |
| `features/<t>/` | `modules/<t>/` chia `domain`, `application`, `infrastructure`; tên theo bảng mục 2 (`me` -> `accounts`; `threads`, `artifacts`, `llm` giữ tên hiện tại) |
| `features/runs/executor.py` (RunWalker, RunExecutor, UsageGate, DirectiveSink) | `modules/execution` (`RunExecution`, `StepExecution`, `GraphWalker`, `StateAssembler`, `StepGuard` list) + `RunStateStore` trong `modules/runs` |
| `features/artifacts/service.py` (SqlArtifactSink + views + validate) | repository đọc, ghi, trace trong `modules/artifacts` + `ArtifactRepository` + `ContentValidator`; adapter của interface workflow nằm ở `modules/execution` |
| `llm/factory.py` (if/elif provider) | `modules/llm` (`ProviderRegistry` + `ChatClient`) |
| `tools/research.py` | `shared/search` (adapter của Document search) |
| `platform/` (origin mixin, session, object storage) | `shared/database`, bảng về `infrastructure` của module sở hữu |
| `settings/` | `shared/settings` |
| `integrations/` (1 file chết) | xóa |

## 8. Lộ trình (không rewrite, stack sau PR #122 và #123)

1. Dời shared kernel (ApiError, Page, Cursor, deps chung) ra `shared/types`; xóa import ngược
   features -> api. Cơ khí, ít rủi ro.
2. Thêm import-linter vào CI, bắt đầu bằng các contract đã đúng ở codebase hiện tại (`shared`,
   `workflow` không import ngược); thêm contract giữa module khi từng module đã tách.
3. Dựng khung ba package cho từng module, từ module không import module nào (Accounts,
   Documents, Entries, Model access, Conversations) đến Projects và Execution theo bảng
   import ở mục 1. Mỗi module một PR.
4. Sau khi #122, #123 merge: tách executor thành `runs` và `execution` theo mục 4; đây là bước
   đụng run logic nên không làm trước.
5. Thay `SqlArtifactSink` bằng các interface đọc ở mục 3 cùng adapter trong Execution; việc
   ghi kết quả bước chuyển sang step execution.
6. Tách `nodes.py` theo role (làm khi đụng đến node, không cần một đợt riêng).
7. `ProviderRegistry` thay if/elif.
8. Nấc 2 worker (một process worker, vẫn SQLite), rồi nấc 3 (Postgres + N worker +
   StuckRunSweeper), theo `scale-worker-plan.md`.

Mỗi bước là một PR riêng, giữ nguyên hành vi ngoài, test của folder tương ứng đi kèm.
