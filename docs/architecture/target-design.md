# Thiết kế kiến trúc đích (target design)

Ngày 2026-12-04, cập nhật 2026-12-20. Bản thiết kế toàn diện dựa trên chức năng hiện có của
codebase (hiện trạng của phần harness ở
[current state gap](agent-harness/02-current-state-gap.md)). Thiết kế KHÁC
implementation một cách có ý định: implementation chỉ là nguồn cho biết đang có gì và chỗ nào
không ổn.
Phong cách: modular monolith cắt theo chức năng (package-by-feature). Bên trong mỗi module,
code chia ba package `domain`, `application`, `infrastructure` theo các vòng của Clean
Architecture. Hexagonal (port và adapter) áp ở những seam có thay đổi thật, worker theo kế
hoạch nấc 3 (mục 5).
Mục 1, mục 2 và bảng import giữa module đồng bộ với mục "Structure of the Code" của chương 5
(System Design) trong report. Tài liệu này là bản nháp thiết kế của nhóm, chưa duyệt chung.
Bản bung chi tiết từng file lớn (trách nhiệm thật bên trong và interface của đơn vị mới) nằm
ở mục 4 và mục 7.1; vị trí class trong ba package của từng module nằm ở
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
   `application` được import là public API của module: package của module chỉ export phần này
   và không import framework nào. Adapter của module (store trên session, router, dependency,
   settings) nằm trong `adapters.py`, chỉ `infrastructure` và entry point được import.
3. **Không có vòng**: không module nào import module đang import nó. Module cần một module như
   vậy thì khai báo interface riêng cho module kia implement (cách phá vòng của Acyclic
   Dependencies Principle). Interface chỉ do module ở dưới khai báo; hai module không khai báo
   interface cho nhau.
4. **Shared code** không import module nào. Chỉ `infrastructure` của module và entry point
   được import shared code, trừ shared types mà mọi package được import.
5. **Entry point** (API application, worker, evaluation harness) tạo implementation mà
   chương trình của nó cần rồi đưa cho các module (composition root).
6. **Workflow** chỉ import `domain` của Artifacts. Mọi thứ khác nó cần thì khai báo interface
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
10. **Implementation khai báo interface mà nó implement** bằng cách kế thừa Protocol
    (`class SqlItemCounts(ItemCounts)`), giống `implements` của Java; fake trong test cũng vậy.
    Type checker kiểm tra class ngay tại chỗ khai báo, và import của class cho thấy chiều phụ
    thuộc; vì interface nằm ở module ở dưới (luật 3), import này cùng chiều với import giữa hai
    module. Module khác lấy adapter qua một hàm của package trả về interface (`item_directory(db)`,
    như `projects_facade(db)`), không qua class trong `infrastructure`. Adapter cho interface của
    một module mà Workflow cung cấp dữ liệu nằm ở Execution hoặc composition root, vì Workflow
    không import module (luật 6). Class của shared code đã có đúng các method của interface của
    một module không khai báo được interface đó, vì shared code không import module (luật 4);
    `infrastructure` của module kế thừa class đó và khai báo thêm interface
    (`class OpaqueSessionTokens(OpaqueTokens, SessionTokens)`). Repository tách thành phần đọc và
    phần ghi (`UserReadRepository`, `UserWriteRepository`), và bên gọi chỉ phụ thuộc vào phần nó
    dùng. Chỉ những gì không có class của dự án giữ structural: hàm (`Endpoint` của route,
    `GraphNode` của node trong graph) và class của thư viện (`UploadedFile` của web framework).

Import một module được phép thực hiện từ module khác (mọi import khác bị chặn):

| Module | Được import | Khai báo để module khác implement | Lý do |
|---|---|---|---|
| Projects | Accounts | số run chưa xong, trạng thái tổng hợp của run và có run chưa xong không (Runs, port `RunOverview` cho danh sách và `UnfinishedRuns` cho việc xóa); số item theo kind (Artifacts, port `ItemCounts`) | dữ liệu của các module khác thuộc về một project, nên các module đó import Projects, không theo chiều ngược lại |
| Conversations | Projects | run đang chạy và trạng thái run mới nhất của một trang thread (Runs, port `ThreadRunOverview`); có run chưa xong không, khi xóa thread (Runs, port `UnfinishedThreadRuns`) | conversation thuộc một project |
| Documents | Projects | không | document thuộc một project |
| Artifacts | Projects | project có run đang `queued` hoặc `running` không, để chặn restore và xóa item của user (Runs, port `ProjectRuns`); đọc và ghi trace link trong transaction của thay đổi item (Trace links, port `TraceLinkStore`); kind, value list và rule của document trong workflow đang dùng (Workflow, port `WorkflowDocuments`) | artifact thuộc một project |
| Trace links | Projects, Artifacts | link type của workflow đang dùng (Workflow, port `WorkflowLinkTypes`) | link nối hai item, nên Trace links import Artifacts: đọc item và artifact còn sống, title của item qua `ItemDirectory` và kiểm tra user mở được item hay artifact qua `ItemAccess`, hai interface mà Artifacts cung cấp. Artifacts ghi link qua port `TraceLinkStore` mà Trace links implement, nên Artifacts không import Trace links |
| Model access | không | không | |
| Model catalog | không | danh sách model mà app phục vụ (Model access, port `OfferedModels`); tên các agent role của workflow đang dùng (Workflow, port `WorkflowRoleNames`) | ghép registry với role của workflow, nên Model access không cần biết role nào tồn tại |
| Usage | không | không | |
| Comments | Artifacts, Projects | yêu cầu run xử lý comment (Runs) | comment gắn với entry |
| Workflow | `domain` của Artifacts | các interface của workflow chính (Execution) | cùng một rule áp dụng cho ghi từ bước chạy và ghi từ request, nên không lệch nhau |
| Assistant | Workflow, Artifacts, Usage | interface của assistant (Execution) | Workflow: chưa ghi; nhóm bổ sung. Artifacts: các tool đọc của assistant đọc artifact, item và tìm item theo từ khóa qua facade và các hàm của `adapters` mà Artifacts cung cấp (`project_artifact_reads`, `item_directory`, `project_item_search`), nên cách tìm của assistant giống cách tìm của route HTTP. Usage: ghi chi phí của reply, đọc budget còn lại cho tool `budget_left` |
| Exports | Artifacts, Trace links, Comments, Conversations, Documents, Projects | không | đọc dữ liệu để render ra định dạng xuất |
| Runs | Conversations, Comments, Artifacts, Projects, Usage | không | run thuộc conversation. Các kiểu mà Runs và Workflow cùng dùng (tên stage, id node, trạng thái step, nguồn và loại directive, loại câu hỏi, giới hạn step mặc định) nằm trong `shared/kernel`; cấu trúc workflow Runs đọc qua port mà infrastructure của Runs nối với Workflow. Usage: kiểm tra budget trước khi nhận message và trước khi tạo run, đọc usage của run cho view của run |
| Execution | Runs, Conversations, Documents, Artifacts, Comments, Model access, Workflow, Assistant, Projects, Usage | không | gom các module mà một bước dùng; đặt tên cho project chưa có tên |

Projects không import module nào ngoài Accounts. Các module có dữ liệu thuộc về một project
import Projects để kiểm tra quyền sở hữu project; khi Projects cần đọc dữ liệu của chúng, Projects
khai báo port và module đó implement, composition root nối hai bên. Xóa project là xóa hẳn:
Projects khai báo port `ProjectDataEraser`, mỗi module có dữ liệu của project implement và đăng ký
với composition root, nên Projects vẫn không import module nào. Chi phí đã dùng không bị xóa theo
project: Usage ghi chi phí vào ledger không gắn khóa ngoại với project, nên budget của tháng không
giảm khi user xóa project. Xóa project là xóa hẳn: các eraser chạy theo thứ tự `composition/project_data_erasers.py`
(module có dòng tham chiếu dòng của module khác chạy trước), trong một transaction, rồi mới xóa dòng
project. File của document và export không bị xóa trong transaction: eraser ghi một job xóa file
trong cùng transaction, và worker xóa file sau khi commit, nên file chỉ mất khi các dòng đã mất. Execution gom các module mà một bước dùng.

Đóng băng bằng import-linter, mỗi luật một contract:

1. Trong mỗi module: `infrastructure` -> `application` -> `domain` (không đi ngược).
2. Giữa các module: chỉ các import trong bảng trên; không import `infrastructure`, bảng hay
   repository interface của module khác.
3. Không vòng giữa các module.
4. `shared` không import module nào, `shared/types` không import gì ngoài chính nó, và phần còn lại của `shared` không import `shared/kernel`, nơi giữ các kiểu business mà nhiều module cùng dùng.
5. `workflow` chỉ import `domain` của `artifacts`; không import `api`, `worker`.
6. Package `khoailanggraph` không import evaluation harness (`khoailanggraph_evals`); chiều ngược lại được phép, vì harness dùng backend như một thư viện.

## 2. Cây thư mục đích

```
backend/src/khoailanggraph/
├── shared/                    # shared code, không import module nào
│   ├── types/                 # ApiError, Page, Cursor, clock, ids, blob serialize;
│   │                          # mọi package được import
│   ├── database/              # engine, session, transaction dùng chung
│   ├── security/              # hash mật khẩu, mã hóa key, giới hạn tốc độ request
│   ├── search/                # công cụ tìm web và bài báo (từ tools/)
│   └── settings/              # đọc setting một lần lúc khởi động, truyền explicitly
├── modules/                   # từng chức năng một module (từ features/)
│   ├── accounts/
│   ├── projects/
│   ├── threads/
│   ├── documents/
│   ├── artifacts/             # gồm rule của entry, content schema (từ domain/)
│   ├── trace_links/           # trace link, matrix, coverage, trace hai chiều
│   ├── comments/              # mới
│   ├── exports/
│   ├── runs/                  # run và bảng của nó, event log, queue, cấu hình
│   ├── usage/                 # ledger chi phí, budget theo kỳ, kiểm tra budget, báo cáo
│   ├── execution/             # thực thi run; không có bảng
│   ├── modules/model_access/                   # gọi provider (model access)
│   ├── workflow/              # definition, prompt, node, graph (từ agents/)
│   └── assistant/
├── api/                       # rìa HTTP: router gắn endpoint của các module, format lỗi,
│                              # schema của API, version, guard của mọi request
├── composition/               # composition root: container, đăng ký bảng của mọi module,
│   └── adapters/              # adapter điền port của một module bằng thứ module khác cung cấp
└── worker/                    # entry point của worker (nấc 2/3)
```

Evaluation harness không nằm trong `backend/`. Harness đo mỗi thay đổi nằm ở `research/evals/`, cạnh `backend/` và `frontend/`, và chạy workflow qua API của ứng dụng trong cùng process ([README](../../research/evals/README.md)). Phần còn lại của thiết kế ở [experiments](experiments.md) chưa làm.

Mỗi module có cấu trúc giống nhau:

```
modules/<tên>/
├── domain/           # rule và kiểu dữ liệu; chỉ import shared/types và shared/kernel
├── application/      # operation (use case) và interface cần dùng
└── infrastructure/   # implement interface (bảng, adapter dịch vụ ngoài), endpoint
```

Ví dụ module runs, theo hình class của `execution-classes.md`:

```
modules/runs/
├── domain/           # Run (các transition và việc từ chối transition không hợp lệ),
│                     # RunConfig
├── application/      # RunService, RunConfigResolver; interface
│                     # RunStateStore
└── infrastructure/   # bảng runs và event log, DatabaseStateStore, router
```

Tên package dùng tên kỹ thuật đã có trong code (`threads`, `artifacts`) hoặc tên của module (`model_access`); tên trong cột
đầu là tên của module trong report. Các module ở bảng sau, kèm package hiện tại mà code đi ra:

| Module (tên trong report) | Package đích | Từ hiện tại | Nội dung chính |
|---|---|---|---|
| Accounts | `accounts` | `features/me` | tài khoản, đăng nhập, session |
| Projects | `projects` | `features/projects` | project, idea, setting, membership, quyền mở project |
| Conversations | `threads` | `features/threads` | thread và message |
| Documents | `documents` | `features/documents` | upload, lưu, đọc document của project |
| Artifacts | `artifacts` | `features/artifacts`, `domain/` | artifact, item, rule toàn vẹn, version |
| Trace links | `trace_links` | `features/artifacts` (trace_links.py, traceability.py, route của trace link và traceability) | trace link giữa các item, matrix, coverage, trace hai chiều |
| Comments | `comments` | mới (issue #132, #133) | comment của user trên entry |
| Exports | `exports` | `features/exports` | render artifact ra định dạng xuất |
| Runs | `runs` | `features/runs` (service, config, router) | run, event log, queue, cấu hình run |
| Usage | `usage` | `features/runs/usage.py`, `features/runs/monthly_usage.py`, bảng `assistant_turns`, cột `users.monthly_budget_usd` | chi phí của từng call tới model, budget theo kỳ, kiểm tra budget, báo cáo usage |
| Execution | `execution` | `features/runs/executor.py` | thực thi run, guard, giữ state |
| Model access | `llm`, đã chuyển sang `modules/model_access/` | `modules/model_access/` | provider, model profile, key mã hóa, giới hạn chi phí; không lưu usage |
| Model catalog | `model_catalog` | `features/model_catalog` | danh sách model mà user được chọn, kèm các agent role mà từng model phục vụ |
| Workflow | `workflow` | `agents/` | definition, prompt, node, chọn node kế tiếp (`next_node`), interface cần từ ngoài |
| Assistant | `assistant` | `features/assistant` | chat trợ giúp; khai báo interface Project reader |

Execution không có bảng. Runs giữ run và bảng của nó, nên request chỉ đọc hoặc đổi run không
phụ thuộc các module mà việc thực thi một bước dùng. Model access không lưu usage: nó nhận
giới hạn chi phí và budget từ bên gọi dưới dạng số, rồi trả usage của từng call; Execution
hỏi Usage số tiền còn lại, gọi Model access, rồi ghi chi phí của call vào Usage trong một
transaction ngắn riêng, nên chi phí của một lần thử bị ngắt vẫn được ghi.

## 3. Các interface mà workflow cần từ ngoài

Nguyên tắc: interface sống cùng consumer (workflow cần gì thì workflow khai báo), adapter khai
báo interface mà nó implement bằng cách kế thừa Protocol (mục 1, luật 10). Mỗi role nhận đúng
những interface mà task của nó cần. Execution implement từng interface bằng cách gọi module ghi
ở cột cuối.

| Interface | Dùng để | Implement bằng |
|---|---|---|
| Entry reader | đọc entry hiện tại của project, kèm version và link | Artifacts |
| Progress sink | báo event cho thấy tiến độ của bước; adapter gom text đang stream thành từng đoạn trước khi ghi, nên role không giữ buffer | event log của Runs |
| Model client | gọi model của một role trong giới hạn chi phí và budget | Model access |
| Answer confidence | lấy độ tin cậy mà một model riêng gán cho câu trả lời, khi được bật | Model access |
| Document search | tìm web và bài báo | `shared/search` |
| Upload reader | đọc document user đã upload | Documents |
| Message reader | đọc message đang chờ | Conversations |
| Comment reader | đọc comment mà bước phải xử lý và các comment chưa giải quyết khác | Comments |
| Project reader (do Assistant khai báo) | đọc kết quả, comment, run và budget còn lại của user, không sửa gì | Artifacts, Comments, Runs, Usage |

Workflow không ghi entry hay state. Khi một bước kết thúc, step execution (Execution) kiểm
tra kết quả bằng domain rule của Artifacts rồi lưu cùng state của run trong một transaction
ngắn. So với bản trước của tài liệu này, các port `ArtifactWriter`, `TraceWriter`,
`DirectiveSink`, `RunStateStore` và `BudgetGate` không còn là port của workflow: chúng thành
interface bên trong Runs và Execution.

Phía chương trình (entry point), thêm 2 port cho scale, nằm trong Runs:

| Port | Method | Adapter | Ai dùng |
|---|---|---|---|
| `RunStarter` | start(run_id, config) | `InlineStarter` (nấc 1, thread như hiện tại), `QueuedStarter` (nấc 2/3) | endpoint tạo run |
| `JobQueue` | enqueue(kind, payload), claim, renew, complete, release | `SqlJobQueue` (bảng `jobs` riêng, dùng chung cho SQLite và Postgres) | Worker; QueuedStarter |

## 4. Class theo module (mỗi class đúng một trách nhiệm)

Vị trí chính xác của từng class trong ba package của module được chốt khi tách; luật ở mục 1
áp dụng cho mọi vị trí.

### workflow

| Class/file | Trách nhiệm |
|---|---|
| `definition/loader.py` | đọc definition.v*.json, validate bằng pydantic schema, trả object typed |
| `prompts/PromptRegistry` | trả prompt text của (role, version), từ file .md |
| `outputs/*` | pydantic model output theo role (từ outputs.py, tách file theo role); chọn version theo definition |
| `nodes/<role>.py` | mỗi file chứa node của một role: planner, corpus_builder, stakeholder_miner, persona_generator, interviewer, persona_agent, analyst, rework_elicitation, requirement_engineer, backlog_manager, validator, intent_router. Node của review point (checkpoint_personas/analysis/spec) ở `checkpoints.py`; agent hỏi người dùng bằng tool `ask_user` trong loop, nên không có node hỏi riêng. Đã tách; các node vẫn là hàm |
| `nodes/model_calls.py`, `nodes/asking.py`, `nodes/links.py`, `nodes/interviews.py`, `nodes/interview_coverage.py` | phần dùng chung của các node: gọi model theo prompt và context recipe của role (`invoke`); review brief mà agent để lại cho checkpoint sau nó; link và quote; transcript và trạng thái của interview; phần của plan mà interview còn phải hỏi. `safe_node` ở `step.py`. Phần link/quote chuyển sang dùng domain của Artifacts, phần interview chuyển sang `context/` |
| `context/` | công thức context của từng role và các hàm thuần dựng chữ cho section: chủ đề và dữ liệu cần thu thập của plan, phần đã thu thập được, kiến thức của persona, transcript. Interviewer và persona agent dùng chung các hàm này. Hàm nhận dữ liệu đã đọc, không tự đọc, nên test được mà không cần DB |
| `next_node` | hàm thuần chọn node kế tiếp từ definition và state (đã thay các hàm của `routing.py`); không import LangGraph |

### runs

| Class | Trách nhiệm |
|---|---|
| `Run` | entity; mỗi operation là một transition, từ chối transition không hợp lệ |
| `RunService` | CRUD, list, chi tiết run (từ service.py); các operation `resume`, `retry`, `cancel`. Hiện phần kiểm tra, ghi bảng và tạo job của chúng nằm trong hàm endpoint của `router.py`; endpoint chỉ còn đọc request, gọi operation và trả response |
| `RunConfigResolver` | resolve config theo thứ tự request -> project -> setting rồi freeze (từ config.py) |
| `ResumeRules` | validate câu trả lời của interrupt (từ resume.py) |
| `RunViews` | DTO mapper run/message/interrupt/step (từ các hàm `*_output` trong service.py) |
| `RunEventReader` | đọc event của run từ một sequence cho trước, trong bảng `run_events`. Endpoint stream chỉ đổi event sang định dạng SSE và gửi heartbeat. Stream không đọc từ graph đang chạy, vì run có thể chạy ở process worker |
| `RunJobHandler` | nhận job của một run từ worker (mục 5) và chạy run đó từ đầu hoặc từ bước bị mất; mỗi write của run chỉ được nhận từ worker còn giữ claim |

### usage

Usage giữ chi phí của mọi call tới model và budget của user. Trước khi tách module này, phần
này chia cho ba module: Runs cộng usage vào `usage_json` của run và của step, Assistant ghi
`assistant_turns` cho mỗi reply, Accounts giữ `users.monthly_budget_usd`. Báo cáo usage và việc
kiểm tra budget đọc cả ba nơi. Cách chia đó có ba lỗi, đã kiểm tra trên code:

1. Chi phí của một run được tính vào tháng của `created_at` của run, không phải tháng mà call
   diễn ra; run bắt đầu cuối tháng và chạy sang tháng sau tính toàn bộ vào tháng trước.
2. Executor đọc số tiền user đã tiêu ở các run khác một lần lúc run bắt đầu (`spent_beside`),
   nên hai run chạy cùng lúc của một user không thấy chi phí của nhau và cùng vượt budget.
3. Mỗi lần kiểm tra budget đọc mọi run và mọi reply của tháng rồi giải mã `usage_json` trong
   Python, thay vì một phép `SUM` trên index.

Thêm một kỳ budget mới (ví dụ theo tuần) theo cách chia cũ cần sửa cả ba module. Usage gom
phần này về một nơi theo mô hình phổ biến của usage metering: một ledger chỉ ghi thêm, và
budget kiểm tra trên tổng của ledger trong kỳ.

Domain:

| Class | Trách nhiệm |
|---|---|
| `CostEntry` | một dòng của ledger, ứng với một call tới model: user, project, nguồn và id của nguồn, agent role, model id, token (input, output, cache read, cache write), `cost_usd`, `duration_ms`, thời điểm call kết thúc. Chỉ thêm, không sửa, không xóa |
| `CostSource` | tập đóng các nguồn chi phí, bao gồm: `run_step` (id là step của run), `assistant_reply` (id là reply), `memory_summary` (id là bản tóm tắt của thread, vì lần gọi đó không thuộc step nào) |
| `BudgetPeriod` | tập đóng các kỳ của budget, bao gồm: `month` (tháng theo lịch UTC). (mở rộng, optional) có thể bổ sung: `week` (tuần ISO bắt đầu từ thứ Hai, UTC) |
| `Budget` | hạn mức của một user cho một kỳ, tính bằng US dollar. User không đặt budget cho một kỳ thì dùng mặc định của setting cho kỳ đó; mặc định không đặt thì kỳ đó không giới hạn |
| `BudgetStatus` | số đã tiêu và số còn lại của một budget trong kỳ hiện tại; `is_spent()` là hàm thuần |
| `CostLedger`, `BudgetRepository` | repository interface, nằm trong `domain` như ở Accounts |

Application:

| Class | Trách nhiệm |
|---|---|
| `CostRecording` | ghi một `CostEntry`, trong transaction của bên gọi. Execution gọi sau mỗi call của run, Assistant gọi sau mỗi call của reply |
| `BudgetCheck` | `BudgetStatus` của mọi budget của user tại thời điểm hiện tại; từ chối bằng lỗi `budget_exceeded` khi một budget đã hết. Runs gọi trước khi nhận message và trước khi tạo run, Execution gọi trước mỗi call của run |
| `UsageReport` | tổng usage của một kỳ và các nhóm theo ngày, project, agent role hoặc model (`GET /me/usage`) |
| `UsageFacade` | public API: `record_cost`, `ensure_budget_left`, `budget_statuses`, `usage_of_runs` (usage của một list run, theo run và theo step) |

Infrastructure: bảng `cost_entries` (index `(user_id, occurred_at)` cho tổng của kỳ và
`(source, source_id)` cho usage của run), bảng `budgets` (`user_id`, `period`, `limit_usd`,
unique theo user và kỳ), SQL repository, và endpoint `GET /me/usage` giữ nguyên path,
operation id và response.

Các quyết định:

- Một dòng ledger cho mỗi call, không phải mỗi step: báo cáo nhóm được theo model và role, và
  chi phí của call trong một step bị ngắt vẫn được ghi, như `after_call` của executor hiện tại.
- Ledger là nguồn duy nhất của usage. Runs bỏ `usage_json` của run và step; view của run đọc
  usage qua `usage_of_runs`, một query cho cả trang. Đổi lại, Runs import Usage.
- Budget là giới hạn mềm: `BudgetCheck` đọc tổng đã tiêu trước mỗi call, nên các call chạy
  song song có thể vượt budget tối đa bằng chi phí của chính chúng. Giới hạn cứng cần giữ
  trước (reservation) chi phí ước tính rồi quyết toán sau call; chưa làm vì chưa có yêu cầu.
- Giới hạn chi phí của một run (`max_cost_usd` trong cấu hình run) không phải budget: nó vẫn
  thuộc Runs và Execution, chỉ đọc usage của run từ Usage.
- Xóa project không xóa dòng ledger nào, vì tiền đã tiêu vẫn tính vào budget; `project_id`
  của ledger không có foreign key. Tương tự, user đã xóa tài khoản vẫn giữ các dòng ledger.
- Usage không import module nào, nên mọi module cần nó đều import được mà không tạo vòng.
  Model access vẫn không lưu usage.
- User đặt budget của tháng bằng `PUT /me/budget`; giá trị null xóa budget của user để mặc định
  của server áp dụng. Budget áp dụng cho tháng nằm trong `GET /me/usage` (`budget_usd`).
- `GET /me` không còn trả `monthly_budget_usd`, nên Accounts không còn phụ thuộc Usage.
- Quy tắc "budget của user, nếu không có thì mặc định của server" nằm một chỗ trong domain của
  Usage (`effective_budget_usd`); `BudgetCheck` và việc kiểm tra budget trước mỗi call model của
  Execution cùng dùng nó.

Hiện trạng: module `usage` đã có ledger, bảng `budgets`, `BudgetCheck` và `UsageReport`, và
các quyết định trên đều đã áp dụng. Phần public API khác với thiết kế ở hai điểm. Thứ nhất,
chưa có class `UsageFacade` và `CostRecording`: package `usage` export trực tiếp port
`CostLedger` và `BudgetRepository` (bản async và bản sync) cùng các hàm dựng adapter trên session
của bên gọi (`cost_ledger`, `budget_repository`), và bên gọi ghi một `CostEntry` bằng
`record`. Adapter chỉ flush, không commit, nên dòng ledger nằm trong transaction của bên gọi.
Thứ hai, `usage_of_runs` nằm ở Runs (`run_usage.py`): Runs lấy id các step của run rồi đọc tổng
theo nguồn qua `usage_of_sources` của ledger, một query cho cả trang. Assistant ghi chi phí của
reply với nguồn `run_step` theo step của run reply; nguồn `assistant_reply` chỉ còn ở dữ liệu cũ
được chép sang. Mặc định của budget là setting `usage.default_monthly_budget_usd` thuộc
`UsageSettings`.

Nguồn tham khảo, đều là blog của công ty bán sản phẩm billing nên chỉ là thực hành phổ biến,
không phải chuẩn: [Encore](https://encore.dev/articles/saas-usage-metering-backend),
[Schematic](https://schematichq.com/blog/usage-spend-controls),
[Stigg](https://www.stigg.io/blog-posts/your-ai-billing-works-your-usage-control-doesnt-heres-why-thats-the-next-engineering-problem),
[Atlassian](https://www.atlassian.com/blog/atlassian-engineering/engineering-the-forge-billing-platform-for-reliability-and-scale).

### execution (tách từ executor.py 1.089 dòng)

| Class | Trách nhiệm |
|---|---|
| `StateAssembler` | dựng REState khởi tạo (project refs, artifact refs) và state resumed từ interrupt (từ `_started_state`, `_resumed_state`, `_project_refs`) |
| `RunExecution` | điều phối MỘT run: nhận state, walk graph, lưu state qua `RunStateStore`, chạy guard giữa các bước (từ RunWalker, không còn biết DB) |
| `StepExecution` | thực thi một bước, kiểm tra kết quả bằng domain rule và lưu kết quả cùng state trong một transaction ngắn |
| `StepGuard` (port nội bộ) | kiểm tra giữa hai bước; các guard: `CancelGuard`, `StepLimitGuard`; message user gửi giữa chừng đi qua node `safe_point` sau mỗi node của graph; thêm hành vi = append guard, không sửa RunExecution |
| `GraphWalker` | duy nhất import langgraph; dựng `StateGraph` từ definition (thay `build_re_graph` của `graph.py`), gắn conditional edge vào `next_node` của Workflow; invoke graph theo node, đọc stream events, đẩy notes sang Progress sink |
| `DocumentRestorer` | đưa documents về điểm retry bắt đầu (từ restore.py) |
| `ReplyingJob` | message của thread -> run assistance (từ replying.py) |
| adapter của interface workflow | implement các interface ở mục 3 bằng operation của module trong cột "Implement bằng" |

### artifacts

| Class | Trách nhiệm |
|---|---|
| `domain/` | content schema, rule toàn vẹn của artifact, item và trace link, key generation, domain exception (từ `domain/` cũ) |
| `ArtifactRepository` | truy vấn: outline, nested outline, item view, matches (từ nửa đọc của service.py) |
| `SqlArtifactReader` / `SqlArtifactWriter` | repository đọc, ghi (từ `SqlArtifactSink`); tham gia transaction do bên gọi mở. Trace link đọc và ghi qua port `TraceLinkStore`, Trace links implement trên cùng session |
| `ArtifactUnitOfWork` | Unit of Work của một thay đổi trên session đồng bộ: gom session, `TraceLinkStore` và `WorkflowDocuments`, tạo change set rỗng theo rule của workflow, lưu các thay đổi của change set cùng trace link trong transaction của session. Bên sở hữu session commit. Bước của run dùng nó |
| `SqlItemDirectory` | implement `ItemDirectory` và `ItemAccess`, hai interface mà Artifacts cung cấp cho Trace links, trên session của request: item và artifact còn sống, key và title của item, kiểm tra user mở được item hay artifact |
| `UserVersions` | restore version cũ và xóa item của user, chỉ khi không có run `queued` hoặc `running` trong project và từ version user đã đọc (`If-Match`) (`user_versions.py`, rule ở `application/user_changes.py`) |
| `RevisionPolicy` | khi nào tạo version mới, origin của thay đổi (từ bump_artifact, item_revision_row) |

### trace_links

| Class | Trách nhiệm |
|---|---|
| `domain/traceability` | graph của trace link và các phép tính trên nó: chuỗi kind, matrix, coverage, trace hai chiều (từ traceability.py, vốn là hàm thuần). Nằm ở `domain` để tool `entries_trace`, `entries_coverage` và check của validator dùng cùng phép tính với API |
| `SqlTraceLinkStore` | implement port `TraceLinkStore` của Artifacts trên session đồng bộ của bên gọi: đọc link theo source hoặc theo loại, thêm link (link cùng loại giữa hai item đó bị xóa mềm), cập nhật version mà link theo khi item có version mới mà nội dung không đổi; bỏ các link do các bước được chạy lại tạo ra khi retry |
| `domain/trace_link` | `TraceLink`, bộ lọc link, và cách giữ link có hai đầu còn sống theo thứ tự key nguồn, loại, key đích |
| `Traceability` (application) | đọc item qua `ItemDirectory` của Artifacts, link qua port `TraceLinkReadRepository`, link type qua port `WorkflowLinkTypes`; dựng graph rồi gọi `domain/traceability` cho danh sách link, matrix, coverage, trace của item và của artifact (từ `_graph_of` và các hàm trace của service.py) |
| `SqlTraceLinkReadRepository` | implement port `TraceLinkReadRepository`: đọc link hiện tại của project theo bộ lọc |

### Các module còn lại

| Module | Class chính | Trách nhiệm |
|---|---|---|
| documents | `Documents`, `DocumentQueries`, `DocumentAccess`, `TextReading`, `QueuedTexts`, `TextExtractor`, `DocumentsFacade`, `SyncDocumentsFacade` | upload document mới hoặc version mới cùng định dạng với document, và xóa mềm (`Documents`); danh sách và một document kèm các version (`DocumentQueries`); `DocumentAccess` trả document còn sống trong project mà user được mở, qua port `IsProjectOpen`, và trả cùng một lỗi 404 của document cho mọi trường hợp khác. Mỗi định dạng có một `TextExtractor` riêng (`TEXT_EXTRACTORS`): extractor kiểm tra bytes có đúng là file của định dạng đó không, rồi đọc tối đa số ký tự mà document giữ (file hỏng trả lỗi 422), nên thêm định dạng là thêm một giá trị của `DocumentFormat` và một extractor. `TextReading` đọc text ngay lúc upload, trong một thread để event loop không bị chặn; với các định dạng mà port `TextQueue` nhận, version được lưu với `text_status` là `pending` và worker đọc text sau qua `QueuedTexts`. Khi không có worker thì không có queue, và mọi text được đọc lúc upload. Bytes của file lưu qua port `DocumentFileStorage` (`save`, `delete`); khi version không lưu được thì bytes vừa lưu bị xóa. Số của version mới lấy sau số lớn nhất đã lưu và thử lại khi hai upload cùng lúc. `DocumentsFacade` trả `UploadedDocumentSummary` thay cho entity, nên module khác chỉ phụ thuộc vào những gì documents công bố. Facade sync trả text mới nhất đã đọc xong của mỗi document cho run; runs tự đổi text đó thành search hit |
| exports | `ExportCreation`, `ExportRequestRules`, `ExportContentReader`, `ExportFileWriter`, `ExportQueries`, `ExportAccess`, `ExportRenderers` | `ExportRequestRules` kiểm tra template có trong workflow (đọc qua port `ExportTemplates`), format nằm trong các format mà template liệt kê, và có renderer cho format đó; mỗi lỗi là 422 tại field `template` hoặc `format`. `ExportContentReader` đọc document của project ở version hiện tại qua port `ProjectDocuments` (Artifacts implement bằng `CurrentDocuments`, hai query cho cả file), bỏ item đã bị thay thế rồi đánh số outline trong domain (`ExportDocument`), và chỉ đọc traceability matrix qua port `TraceabilityMatrices` khi template hiển thị matrix. `ExportFileWriter` render qua port `ExportRenderers` rồi lưu bytes qua port `ExportFileStorage`. `ExportCreation` ghép các bước trên, trả 409 khi project chưa có document nào của template, và tạo `Export` ở trạng thái `ready` kèm version chính xác của từng artifact trong file. `ExportAccess` trả export trong project mà user được mở, qua port `IsProjectOpen`, và 404 cho mọi trường hợp khác; file chỉ tải được khi export `ready` và file còn trong store. Renderer làm việc trên giá trị có kiểu của domain (`ExportContent`), không đọc database |
| projects | `Projects`, `ProjectChangeRules`, `ProjectSummaries`, `ProjectAccess`, `InitialMessages`, `FirstRunNaming`, `ProjectsFacade`, `SyncProjectsFacade` | tạo, sửa, xóa project (`Projects`), kiểm tra thay đổi bằng rule của workflow qua port (`ProjectChangeRules`); danh sách project kèm số liệu (`ProjectSummaries`); `ProjectAccess` trả project mà user được mở (404 cho mọi trường hợp khác); số liệu của run và item đọc qua port `RunOverview`, `UnfinishedRuns`, `ItemCounts`, mỗi lần đọc nhận nhiều project nên một danh sách tốn một query cho mỗi loại số liệu; message bắt đầu run đầu tiên (`record_initial_message`) và tên lấy từ ý tưởng (`name_from_idea`, từ `RunWalker._name_project`), có facade sync cho bước chạy không dùng `await`. Facade trả `ProjectSnapshot`, bản chỉ đọc của project, nên module khác chỉ đổi project qua thao tác của projects |
| runs | `Run`, `Interrupt`, `RunAccess`, `RunCancellation`, `RunRetry`, `RunResumption`, `RunRepository`, `InterruptRepository` | `Run` và `Interrupt` chỉ đổi trạng thái qua method của chính chúng: bảng `RUN_TRANSITIONS` liệt kê các trạng thái mà run được chuyển sang từ mỗi trạng thái, run đã xong không đổi nữa, và bước chuyển không có trong bảng trả 409 `invalid_state`; interrupt `pending` chỉ được resolve hoặc cancel một lần. `RunAccess` trả run trong project mà user được mở, qua port `ProjectAccessCheck`, và 404 cho mọi trường hợp khác. `RunCancellation` lấy lock của thread trước, cancel run cùng interrupt đang chờ, ghi stage vào thread và trả các message đang chờ về `undelivered` qua port `ThreadOfRun`. `RunRetry` tạo run mới từ stage của một step, cùng version của workflow, với settings resolve lại từ lựa chọn của người gửi qua port `RetrySettingsResolution`; project còn run chưa xong, kể cả run do request khác tạo cùng lúc, trả `run_already_active`. `RunResumption` kiểm tra câu trả lời theo option và câu hỏi của interrupt, rồi lưu `ReviewDecision`, resolve interrupt và cho run chạy tiếp; budget kiểm tra qua port `MonthlyBudget` ở cả retry và resume. View của run, step, event, directive và state vẫn đọc bảng trong `infrastructure`; state và purpose của interrupt đọc theo version của definition mà run đã chốt |
| threads (Conversations) | `Threads`, `ThreadSummaries`, `ThreadAccess`, `ThreadsFacade` | tạo, sửa tiêu đề và trạng thái, xóa mềm thread (`Threads`); khi xóa, lấy lock của thread trước rồi mới kiểm tra run chưa xong, nên message gửi cùng lúc không tạo được run trong thread vừa xóa. Danh sách thread kèm run đang chạy và trạng thái run mới nhất, đọc theo lô cho cả trang qua port của Runs (`ThreadSummaries`). `ThreadAccess` trả thread còn sống trong project mà user được mở, qua port `IsProjectOpen`, và 404 cho mọi trường hợp khác. Module khác nhận `ThreadSnapshot` (id, project) qua `ThreadsFacade`. Bảng message, việc đánh số (`sequence.py`), lock của thread, lịch sử message và việc trả message về hàng chờ vẫn do Runs và Assistant gọi trực tiếp, liệt kê trong `ignore_imports`, cho đến khi hai module này chuyển và đọc message qua facade |
| accounts | `SignIn`, `SignInMethod`, `PasswordSignInMethod`, `AccountCreation`, `PasswordRegistration`, `PasswordVerifier`, `PasswordChange`, `UserSessions`, `SessionAuthentication`, `Profiles`, `UserSettingsService`, `AccountsFacade` | đăng nhập qua interface `SignInMethod`, mật khẩu là một implementation; mở và đóng session không phụ thuộc cách đăng nhập. `AccountCreation` tạo account cho mọi cách đăng nhập, `PasswordVerifier` (domain service) là nơi duy nhất kiểm tra mật khẩu. Cách đăng nhập mới (passkey, identity provider ngoài) là một class mới của interface, kèm bảng identity (issuer, subject) bên cạnh `users`; `users.password_hash` giữ nguyên cho đến khi có cách thứ hai. Hash và token nằm trong infrastructure của accounts (`password_hashing`, `opaque_tokens`), vì chỉ accounts dùng chúng |
| assistant | `AssistantService`, `AssistantRecorder`, `ReadTools` | chat trợ giúp, ghi cuộc trò chuyện, tool chỉ đọc (reads.py giữ) |
| comments | `CommentService`, `CommentRepository` | comment của user trên entry; chưa có code |
| model_catalog | `ModelCatalog`, `OfferedModel`, `CatalogEntry` | danh sách model sắp theo id; model không nêu role nào thì phục vụ mọi role của workflow. Model đọc từ registry qua port `OfferedModels`, tên role đọc qua port `WorkflowRoleNames`; khả năng của model là enum `ModelCapability` trong shared types |

### model_access (Model access)

| Class | Trách nhiệm |
|---|---|
| `ModelProfiles` | đọc models.yaml, profile của model id; là `Singleton` của container của process |
| `ProviderRegistry` | map provider -> hàm dựng client; `register("openai", ...)`; thêm provider = đăng ký, không sửa if/elif (sửa OCP) |
| `CheckedModelClient` | implement Model client qua port `ChatModel`; cache model theo role, lazy import provider, kiểm tra giới hạn chi phí và budget trước mỗi call, trả usage của call (từ RunCallHooks + _chat_turn) |

Interface Answer confidence (từ `decisions.py`) chia theo cùng cách: mỗi provider (`MockDecisionModel`,
`LLMDecisionModel`, `JevDecisionModel`) một file trong `infrastructure` của Model access, chọn theo
setting ở composition root. Ngưỡng áp dụng câu trả lời (`ConfidencePolicy`, `apply_confidence_policy`)
là rule của workflow nên ở lại Workflow; provider chỉ trả câu trả lời kèm độ tin cậy.

### shared/database và migrations

| Thành phần | Trách nhiệm |
|---|---|
| `models/` | bảng SQLAlchemy nằm trong `infrastructure` của module sở hữu (từ các models.py rải rác); mỗi module chỉ đọc bảng của mình |
| `migrations/` | alembic (giữ) |
| `engine.py` | tạo engine theo settings (sqlite hoặc postgres, một nơi duy nhất) |

### worker.py và shared/jobs (nấc 3, đã có)

| Class/file | Trách nhiệm |
|---|---|
| `worker.py` | entry point: dựng composition root kiểu worker (không web), chạy `Worker.run()` |
| `Worker` | vòng lặp: claim job từ `JobQueue`, gọi handler của loại job đó, complete; không biết về run; khi hàng rỗng thì chờ một khoảng cố định là setting; chạy nhiều job cùng lúc, số lượng tối đa của mỗi loại job là setting |

### api/ (API application)

| Thành phần | Trách nhiệm |
|---|---|
| `api/` | tạo app, gắn endpoint của các module dưới `/api/v1`, kiểm tra session và membership của project, trả lỗi theo một format; KHÔNG tự dựng executor |
| dependency của request | DB session, kiểm tra origin, idempotency nằm ở shared code (`shared/http/`); current user (`CurrentUser`, chỉ gồm id của user và của session) nằm ở `shared/http`, đọc session qua port `SessionReader` do `accounts` implement và composition root nối vào; nhờ vậy module khác không import `accounts` chỉ để biết ai đã đăng nhập |

Composition root là nơi DUY NHẤT biết mọi implementation: mỗi entry point (API application,
worker, evaluation harness) tạo implementation mà chương trình của nó cần rồi đưa cho các
module. Chọn `RunStarter` theo config (inline hay queue). Composition root nằm ở package
`composition/`, tách khỏi `api/`, vì worker và evaluation harness cũng dựng từ đó. Adapter điền
port của một module bằng thứ module khác cung cấp nằm ở `composition/adapters/` và chỉ ủy quyền:
kiến thức mà nó trả về thuộc module cung cấp.

### Đặt tên cho project chưa có tên

Người dùng tạo project mà không cần đặt tên; run đầu tiên đặt tên từ ý tưởng của họ.

- **Rule ở Projects.** `name_from_idea(project_id, idea)` gộp khoảng trắng, cắt ở độ dài tối đa của
  tên, và chỉ ghi khi project chưa có tên, nên không bao giờ đè tên người dùng đã đặt. Operation trả
  tên vừa đặt, hoặc không trả gì.
- **Thời điểm ở Execution.** `RunExecution` gọi operation ở bước đầu của run, trong cùng transaction
  với việc ghi bước đó. Khi có tên mới, Execution báo event `project_named` qua event log của Runs.
- **Không đặt ở Runs hay Workflow.** Đặt tên là việc của một bước chạy nên thuộc Execution; Runs
  chỉ giữ run và event log. Workflow không cần biết tên project để làm việc này.

## 5. Worker (nấc 3) trong thiết kế này

Phần này đã có trong code, ở `shared/jobs`, `modules/execution/infrastructure/walk/run_jobs.py` và `worker.py`.

Luồng: API ghi run (status queued) và một job trong cùng transaction, rồi trả response ngay.
`Worker` claim job bằng UPDATE có điều kiện (không hai worker nhận cùng job) và gia hạn lease
trong lúc chạy. `RunJobHandler` dựng phần thực thi với cùng graph như nấc 1, mỗi bước commit state.
Chết giữa chừng: lease hết hạn, worker khác claim lại job, hoàn tác bước bị mất rồi chạy lại bước
đó từ state đã lưu. Không cần một process quét riêng.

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
| D | `application` khai báo interface, `infrastructure` implement; workflow chỉ import `domain` của Artifacts và interface của chính nó; module không import `infrastructure` của nhau; mọi wiring nằm ở composition root; adapter kế thừa interface mà nó implement |

### Design pattern

| Pattern | Chỗ dùng | Lợi ích | Trạng thái |
|---|---|---|---|
| Facade | public API của module (mục 1, quy tắc 9) | bề mặt nhỏ; module khác không biết use case và bảng bên trong | tùy chọn |
| Chain of Responsibility | danh sách `StepGuard` chạy lần lượt trước mỗi bước | thêm guard là thêm một class, không sửa `RunExecution` | đã có trong thiết kế, chưa gọi tên |
| Decorator | `CheckedModelClient` bọc việc kiểm tra giới hạn chi phí và budget quanh mỗi call tới model | giữ nguyên interface Model client, thêm kiểm soát mà không sửa provider | đã có trong thiết kế, chưa gọi tên |
| State | `Run` có các transition và từ chối transition không hợp lệ | quy tắc chuyển trạng thái nằm trong entity, không rải ra service | đã có, mô tả là state machine |
| Factory và Registry | `ProviderRegistry` đăng ký provider thay cho `if/elif` | thêm provider không sửa code cũ | đã có |
| Adapter | adapter của Execution implement interface của workflow bằng operation của module khác | workflow không biết module nào ở phía sau | đã có |
| Builder | `StateAssembler` dựng `REState` khởi tạo hoặc state resumed từ nhiều nguồn | tách việc lắp state khỏi việc chạy | gợi ý đặt tên |
| Observer | Projects khai báo port `ProjectDataEraser`, mỗi module implement và đăng ký với composition root | Projects không import module nào chỉ để xóa dữ liệu | đã làm; chi phí phải còn lại khi project bị xóa nên ledger của Usage không có erasers. Mọi eraser chạy trong cùng transaction, nên lỗi ở một eraser hủy cả lần xóa |
| Anti-Corruption Layer | module A dùng kiểu của module B hay đổi thì có một adapter trong `infrastructure` của A dịch sang kiểu của A | thay đổi của B chỉ ảnh hưởng một class | gợi ý, khi có import domain bị đổi thường xuyên |

Repository, Unit of Work (transaction chung mà các repository tham gia, mục 1 quy tắc 7), Registry
và Anti-Corruption Layer không thuộc GoF nhưng thường đi cùng thiết kế này. Một pattern chỉ
được thêm khi giải quyết một vấn đề đang có, vì mỗi pattern thêm class và độ phức tạp.

Pattern của phần harness (runtime và checkpoint, context, ký ức, role spec, change set, tracing) ở
[agent-harness/07-target-architecture.md mục 15A](agent-harness/07-target-architecture.md#15a-design-pattern-của-harness).

## 7. Bảng migration (cũ -> mới)

| Hiện tại | Đích |
|---|---|
| `api/errors.py`, `platform/http/` (dependency của request, Page, Cursor, idempotency, rate limit) | Phần error đã ở `shared/types`. `platform/http/` chuyển thành một package của `shared/`, không vào `shared/types` vì nó dùng FastAPI và SQLAlchemy. Đã chuyển sang `shared/http/` |
| `domain/` (artifacts, items, faces, content_schemas, rules, keys, links, registry) | `modules/artifacts/domain`; content model, content schema và faces của từng kind nằm trong `content/`. Đã chuyển |
| `domain/run_config` | `RunParameters` và `RunConfig` vào `modules/workflow/domain` (`DEFAULT_MAX_STEPS` vào `shared/kernel/run_defaults`), vì Workflow đọc tham số của run và chỉ được import `domain` của Artifacts; `ExecutionConfig` (giới hạn mà Execution đọc) vào `modules/runs/domain`. Đã chuyển |
| `agents/requirements_engineering/` | `modules/workflow` (đổi tên), nodes.py tách thành `nodes/<role>.py`. Đã chuyển sang `modules/workflow/requirements_graph/` (tên cuối là `requirements_graph`, không gộp vào gốc của module vì module còn `domain`, `application`, `infrastructure` và graph thứ hai `assistance/`), tách `nodes.py`, và chia thành các folder `definition/`, `decisions/`, `outputs/`, `research/`, `personas/`, `step/`, `entries/`, `elicitation/`, `context/`, `node_calls/`, `nodes/` |
| `agents/shared/` (catalogs, definition schema, phần prompt dùng chung) | `modules/workflow` (`definition/`, `prompts/`). Đã chia: catalogs, definition schema và guide vào `modules/workflow/definition/`, phần prompt dùng chung và bộ nạp prompt vào `modules/workflow/prompts/`; prompt của từng role vẫn nằm cạnh graph của nó (`requirements_graph/prompts/`, `assistance/prompts/`) |
| `agents/assistance/` | `modules/workflow`: graph thứ hai, gồm definition và prompt của assistant; `modules/assistant` giữ phần chat và interface Project reader. Đã chuyển thư mục sang `modules/workflow/assistance/` |
| `agents/prompts.py` | `modules/workflow` (`prompts/`). Đã chuyển sang `modules/workflow/prompts/prompt_registry.py` |
| `features/<t>/` | `modules/<t>/` chia `domain`, `application`, `infrastructure`; tên theo bảng mục 2 (`me` -> `accounts`, `llm` -> `model_access`; `threads`, `artifacts` giữ tên hiện tại). Đã chuyển hết; package `features/` không còn |
| `features/runs/executor.py` (RunWalker, RunExecutor, RunCallHooks, DirectiveSink) | `modules/execution` (`RunExecution`, `StepExecution`, `GraphWalker`, `StateAssembler`, `StepGuard` list) + `RunStateStore` trong `modules/runs`. Đã làm, khác tên ở hai chỗ: `StateAssembler` là `StartingState`; `RunStateStore` chia thành các port của Runs theo nhóm thao tác (`RunStore`, `RunStepStore`, `InterruptStore`, `RunEventLog`, `RunDirectiveSink`), mỗi port có hàm dựng adapter trên session của bên gọi. `RunExecutor` còn là entry point của job, `RunCallHooks` giữ các guard của từng call |
| `features/runs/` (service, config, router, review, locking, event log) | `modules/runs`: entity `Run`, `Interrupt`, `ReviewDecision`, các thao tác ở mục 4 (bảng các module còn lại), repository và adapter của port. Message của thread và route gửi message nằm ở `modules/execution`, vì gửi message là bắt đầu hoặc tiếp tục một lần chạy. Đã làm |
| `features/runs/usage.py`, `features/runs/monthly_usage.py`, `features/runs/usage_schemas.py`, route `GET /me/usage` | `modules/usage` (`UsageReport`, `BudgetCheck`, router). Đã chuyển |
| `ReplyCostRow` (`usage_json` của bảng `assistant_turns`), `record_reply_cost` | `cost_entries` với nguồn `assistant_reply`; `assistant_turns` giữ kind và model của reply. Đã làm: migration chép chi phí cũ sang ledger với nguồn `assistant_reply` rồi bỏ cột; chi phí mới ghi với nguồn `run_step`; row đổi tên thành `HandedOnMessageRow`, tên bảng giữ nguyên |
| `usage_json` của `runs` và `run_steps` | `cost_entries` với nguồn `run_step`. Đã làm: migration chép rồi bỏ hai cột |
| `users.monthly_budget_usd`, setting `runs.defaults.monthly_budget_usd` | bảng `budgets` (kỳ `month`); setting thành mặc định của Usage. Đã làm: setting đổi thành `usage.default_monthly_budget_usd`, biến môi trường giữ tên `DEFAULT_MONTHLY_BUDGET_USD` |
| phần budget của `RunCallHooks` và `spent_beside` | adapter Model client trong Execution: gọi `BudgetCheck` trước mỗi call, `CostRecording` sau call. Đã làm một phần: guard budget của walk đọc tổng đã tiêu từ ledger, và mỗi call của step ghi một `CostEntry` qua `StepExecution`; adapter Model client chưa có |
| `features/artifacts/service.py` (SqlArtifactSink + views) | repository đọc, ghi, trace trong `modules/artifacts` + `ArtifactRepository`; adapter của interface workflow nằm ở `modules/execution` |
| `features/artifacts/trace_links.py`, `traceability.py`, `trace_link_router.py`, các route traceability và trace | `modules/trace_links`: bảng `trace_links`, domain `traceability`, route danh sách link, matrix, coverage, trace của item và của artifact dưới tag `traceability`; Artifacts ghi link qua port `TraceLinkStore`, Trace links đọc item qua port `ItemDirectory`. Đã làm |
| `features/exports/` (route tạo, đọc, tải export) | `modules/exports`: bảng `exports`, entity `Export`, renderer trên `ExportContent`; đọc document qua `CurrentDocuments` của Artifacts, matrix qua `Traceability` của Trace links, template qua port `ExportTemplates` do composition root nối. Đã làm |
| `modules/model_access/infrastructure/factory.py` (if/elif provider) | `modules/model_access` (`ProviderRegistry` + `CheckedModelClient`) |
| `features/model_catalog/` (route `/models`, ghép registry của model với agent role của workflow) | `modules/model_catalog`, đọc registry và role qua port do composition root nối; `llm` chỉ giữ registry, không biết role nào tồn tại. Đã làm |
| `tools/document_search.py` | Đã có: các nguồn và cách kết hợp chúng nằm ở `shared/search`; file này chỉ dựng search từ settings và chuyển về composition root của `modules/execution`. Đã chuyển: phần dựng search nằm ở `composition/document_search.py` và đi vào run qua `RunJobDependencies`, các kind của document nằm ở `modules/workflow`, `language_of` nằm ở `shared/search`; package `tools/` không còn |
| `platform/` (origin mixin, session, object storage) | `shared/database`, bảng về `infrastructure` của module sở hữu. Đã chuyển: `shared/database` (engine, session, origin, cột JSON, paging, numbering), `shared/files/file_storage.py` (file lưu trên đĩa, không phải bảng), `shared/http` (thêm state của app, serialization, idempotency key), `shared/security` (rate limit), `shared/jobs`, `shared/time/system_clock.py`, `shared/ids/random_ids.py`; package `platform/` không còn |
| `settings/` | `shared/settings` giữ phần đọc environment và config file cùng settings của platform (`PlatformSettings`); class settings của từng module nằm trong module đó; `Settings` đầy đủ nằm ở `composition/settings.py`. Route đọc settings của platform qua `CurrentPlatformSettings` và settings của module qua key của module; job nhận settings qua dependency của job. Đã chuyển |
| `integrations/` (1 file chết) | xóa. Đã xóa |

### 7.1 Hàm của `nodes.py` và `service.py` đi về đâu

Bảng này bổ sung bảng trên ở mức hàm, để khi tách không bỏ sót phần dùng chung. Số phận "bỏ" nghĩa
là trách nhiệm đã có chỗ khác trong thiết kế, không chuyển hàm đi.

| Hàm hiện tại | Đích | Số phận |
|---|---|---|
| `_configurable`, `sink_of`, `_directive_sink`, `_run_id`, `_language` | dữ liệu của `StepContext` và interface nhận qua constructor của role | bỏ |
| `_invoke`, `_chat_turn`, `_reply_tail` | `ModelClient` và các decorator của nó | chuyển |
| `safe_node`, `_agent_role_of_node` | `StepExecution` | chuyển |
| `_key_of`, `_quotes_of`, `_held_quote`, `_add_link`, `_link_each`, `_evidence_links`, `DraftWriter`, `_close_resolved` | thao tác và rule của `ChangeSet` (`domain` của Artifacts) | thay thế |
| `_directive_for`, `_decisions_of`, `validation_directive` | `TaskBriefBuilder` | thay thế |
| `match_plan_value`, `_plan_term`, `_content_words`, `_group_name`, `_plan_types_only`, `kind_of_source` | `Vocabulary` và các check riêng, theo [tools design](agent-harness/03-tools-design.md) mục 4.7 | thay thế |
| `_normalize_*`, `_keep_valid`, `_normalized_check`, `_fail_on_untestable`, `_salvage_observations` | adapter `single` của role đó, rồi xóa khi role dùng loop | tạm giữ, rồi bỏ |
| `untestable_issues` | check do code làm của validator (`CheckSpec`) | chuyển |
| `plan_data_items`, `data_items_of`, `coverage_lines`, `_covers_of`, `_coverage_of`, `plan_lines_of`, `persona_aspect_list`, `aspect_lines`, `open_assumptions_lines`, `_persona_knowledge`, `_transcript_of`, `_project_overview` | `workflow/context/` | chuyển, phần đọc tách khỏi phần dựng chữ |
| `make_checkpoint` và các hàm của nó | `ReviewRole` | đã tách ra `checkpoints.py` |
| `artifact_kinds_response`, `content_schema_at`, `_with_value_lists` (`service.py`) | `infrastructure` của Artifacts (`kind_schemas.py`); phần definition đọc qua port `WorkflowDocuments` do composition root nối, nên Artifacts không import Workflow; schema gốc lấy từ `domain` của Artifacts | giữ ở Artifacts |

## 8. Lộ trình (không rewrite)

Lộ trình gộp với phần agent harness (tracing, evaluation, tool, context) nằm ở `agent-harness/08-migration-plan.md`; các bước dưới đây là giai đoạn 0 và 8 của lộ trình đó.

1. Dời shared kernel (ApiError, Page, Cursor, deps chung) ra `shared/types`; xóa import ngược
   features -> api. Cơ khí, ít rủi ro. Đã làm: import ngược không còn, phần dùng chung của router
   nằm ở `shared/http/`.
2. Thêm import-linter vào CI, bắt đầu bằng các contract đã đúng ở codebase hiện tại (`shared`,
   `workflow` không import ngược); thêm contract giữa module khi từng module đã tách. Đã làm:
   CI chạy `lint-imports` với contract giữa các layer và contract cho mỗi thư viện ngoài (chỉ
   code làm adapter cho thư viện đó được import nó); contract giữa module chờ bước 3.
3. Dựng khung ba package cho từng module, từ module không import module nào (Accounts,
   Projects, Model access) đến Documents, Artifacts, Conversations và Execution theo bảng
   import ở mục 1. Mỗi module một PR.
4. Tách executor thành `runs` và `execution` theo mục 4; đây là bước đụng run logic nên làm sau
   các module khác. PR #122 và #123 không merge, nên bước này không chờ hai PR đó. Đang làm: file
   của runs và của execution đã nằm ở `modules/runs` và `modules/execution`; Runs có domain,
   application và repository (bảng các module còn lại ở mục 4). Đã làm: executor tách thành
   các class của Execution, và Execution đọc, ghi run, step, interrupt, event và directive chỉ
   qua các port mà package `runs` export.
5. Thay `SqlArtifactSink` bằng các interface đọc ở mục 3 cùng adapter trong Execution; việc
   ghi kết quả bước chuyển sang step execution. Đã làm: `SqlArtifactSink` không còn, kết quả
   của bước được lưu một lần qua `ChangeSet`, và Execution, Runs, Assistant đọc document và
   item qua package `artifacts`.
6. Tách `nodes.py` theo role, theo bảng ở mục 7.1. Thời điểm theo việc 8.3 của `agent-harness/08-migration-plan.md`. Đã dời code: mỗi role một file và các file dùng chung; các hàm chưa đi tới đích của mục 7.1.
7. `ProviderRegistry` thay if/elif.
8. Nhiều worker trên Postgres với `RunJobHandler`, theo `scale-worker-plan.md`. Bước này đã làm.
9. Tách module Usage theo mục 4, sau bước 4, khi executor đã dùng session async. Migration
   tạo `cost_entries` và `budgets`, rồi chép dữ liệu cũ: mỗi step và mỗi reply cũ thành một
   dòng, vì dữ liệu cũ không giữ từng call. Bên ghi và bên đọc chuyển sang Usage trong cùng
   PR; các cột cũ bị bỏ ở PR sau, khi dữ liệu đã chép được kiểm tra. Bước này đã làm trên hai
   commit: commit đầu thêm ledger và chép dữ liệu cũ, commit sau thêm `budgets` và bỏ các cột
   cũ.

Mỗi bước là một PR riêng, giữ nguyên hành vi ngoài, test của folder tương ứng đi kèm.
