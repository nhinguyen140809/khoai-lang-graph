# 15. Nền móng trước khi làm theo target design

- **Loại tài liệu:** đề xuất. Đã chọn: `dependency-injector` cho DI, luật lint và naming ở mục 4 và 5.
- **Nội dung:** việc cần setup trước, dependency injection, luật lint và naming, tài liệu tham khảo để thiết kế tốt hơn.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Hiện trạng của tooling](#1-hiện-trạng-của-tooling)
- [2. Thứ tự setup](#2-thứ-tự-setup)
- [3. Dependency injection](#3-dependency-injection)
- [4. Lint và kiểm tra tự động](#4-lint-và-kiểm-tra-tự-động)
- [5. Naming](#5-naming)
- [6. CONTRIBUTING cần đổi](#6-contributing-cần-đổi)
- [7. Best practice nên theo và tài liệu tham khảo](#7-best-practice-nên-theo-và-tài-liệu-tham-khảo)
- [8. Checklist](#8-checklist)

## 1. Hiện trạng của tooling

| Công cụ | Cấu hình hiện tại | Đủ cho target design không |
|---|---|---|
| Ruff | `E`, `F`, `W`, `I`, `N`, `UP`, `B`, `SIM`, `RUF`, `ASYNC`, `S`, `PL`, `PT`, `TC` và các luật ở mục 4.1; dòng 100 ký tự | Đủ |
| mypy | `strict`, plugin Pydantic, `warn_unreachable` và các mã lỗi ở mục 4.1 | Đủ |
| import-linter | Contract layers, và mỗi thư viện ngoài có một contract nêu package được import nó, gồm `langgraph` và provider | Chưa có contract theo target module (`domain`, `application`, `infrastructure`), vì code chưa chia theo module |
| pytest | CI chạy toàn bộ | Đủ; thêm test layout ([test strategy](09-test-strategy.md)), property test. Snapshot của request gửi model đã có ở `tests/model_requests/` |
| Kích thước file | Test ở `tests/architecture/` giới hạn mỗi module 400 dòng | Đủ; các file đang vượt, như `nodes.py`, `artifacts/service.py` và `executor.py`, nằm trong baseline và chỉ được giảm |
| ADR | `CONTRIBUTING.md` đã quy định `docs/adr/NNNN-title.md` theo mẫu `docs/adr/0000-template.md`; thư mục mới chỉ có file mẫu, quyết định đang nằm trong bảng của [target architecture](07-target-architecture.md) mục 16 | Cần một file cho mỗi quyết định |

## 2. Thứ tự setup

Thứ tự dựa trên hai điều kiện. Trước khi đổi cấu trúc, nhóm cần có cách biết thay đổi không làm hỏng gì (test, eval, trace), và cần luật chặn code mới vi phạm target design (contract, lint). Các luật mới áp dụng theo kiểu ratchet: vi phạm cũ được ghi thành danh sách ngoại lệ, vi phạm mới bị chặn, và danh sách chỉ được thu nhỏ.

| Thứ tự | Việc | Lý do đi trước | Ở đâu trong plan |
|---|---|---|---|
| 1 | Test infrastructure: `as_params`, `test_layout.py`, case table, pending xfail | Mọi PR sau dùng | [migration plan](08-migration-plan.md) PR 0.4 (đã làm phần lớn trong đợt này) |
| 2 | Snapshot của request gửi model cho từng role, với dữ liệu mẫu cố định | Snapshot không giữ hành vi cũ, vì hành vi cũ có thể sai; nó làm cho mọi thay đổi của prompt và context hiện ra trong diff. PR refactor phải giữ snapshot không đổi; PR đổi hành vi đổi snapshot có chủ đích và được đánh giá bằng test của target behavior và eval ([migration plan](08-migration-plan.md) nguyên tắc 8) | Mới: PR 0.5. Đã làm |
| 3 | Ratchet: contract import theo target module ở chế độ có danh sách ngoại lệ, test kích thước file có danh sách ngoại lệ, luật Ruff mới đánh dấu vi phạm cũ trên từng dòng | Code mới không đi sai hướng trong lúc migrate | [migration plan](08-migration-plan.md) PR 0.2, thêm phần của mục 4. Đã làm |
| 4 | Container DI và cách inject (mục 3) | Mọi interface mới (tracer, model client, runtime, checkpoint store) cần chỗ wiring | Mới: PR 0.6 |
| 5 | MLflow setup | Có nơi nhận trace trước khi backend ghi span | [migration plan](08-migration-plan.md) PR 1.0. Đã làm |
| 6 | ADR: mỗi quyết định A1 đến A6, M, P, D một file MADR | Quyết định có trạng thái, ngày, lý do và bị thay thế bởi ADR nào; A3 vừa đổi là ví dụ | Mới: PR 0.7. Đã có file mẫu |
| 7 | Tracing, rồi eval baseline | Đo trước khi đổi hành vi | [migration plan](08-migration-plan.md) giai đoạn 1, 2. Tracing đã làm, trừ PR 1.5; baseline chưa có |

## 3. Dependency injection

### 3.1 Có cần không

Hệ thống cần dependency injection theo nghĩa sau: class nhận dependency qua constructor dưới dạng interface, không tự tạo và không đọc global. Target design đã có nhiều interface (`ModelClient`, `WorkflowWalker`, `CheckpointStore`, `LoopTool`, các port của Artifacts), và mỗi interface có ít nhất hai implementation (thật, in-memory cho test hoặc eval). Nếu không inject, code không thay được implementation thật bằng implementation khác.

Hiện tại `RunContextFactory` của Execution tạo một `RunContext` có kiểu cho mỗi run và truyền vào graph qua runtime context của LangGraph (`context_schema`); node nhận `RunContext` làm tham số, không đọc `config["configurable"]`. `RunContext` giữ field cho những gì mọi bước đều dùng (change set, nơi nhận kết quả, model của run, nơi nhận note và directive). Các dữ liệu còn lại là element, lưu theo class: node lấy element bằng `context.element(Class)`. Mỗi element có một `RunElementFactory`, và `ProcessContainer` liệt kê các factory này; `RunContextFactory` chỉ thêm vào context những gì các factory trả về. Do đó, thêm dữ liệu mới cho node gồm một class element, một factory và một dòng trong danh sách của container, không sửa `RunContext` hay `RunContextFactory`. Trong target design, role nhận interface qua constructor ([target architecture](07-target-architecture.md) mục 12.1) và chỉ `GraphWalker` biết runtime context của LangGraph.

### 3.2 Phương án

| Phương án | Mô tả | Ưu | Nhược |
|---|---|---|---|
| D1. Wiring tay ở composition root | Mỗi entry point có hàm `build_*` tạo object theo thứ tự | Không thêm dependency | Với 12 role, interface cho tracer, model client, runtime, checkpoint store, repository và registry của từng module, 4 entry point (API, worker, eval, script) và 3 scope, composition root dài và lặp; tự quản đóng tài nguyên |
| D2. Container nhẹ (`svcs`) | Registry theo kiểu, lấy ra khi cần | Ít code | Service locator: dependency không hiện trong constructor |
| D3. `dependency-injector` | Container khai báo provider (`Singleton`, `Factory`, `Resource`); wiring bằng `@inject` và marker `Provide[...]`, hoặc chỉ dùng container ở composition root | Phổ biến nhất trong Python (khoảng 4.400 đến 4.900 star trên GitHub, so với khoảng 1.500 của `injector`); nhiều tài liệu và ví dụ FastAPI | Khi dùng `@inject`, marker của framework nằm trong chữ ký hàm của app và mypy không suy ra kiểu từ `Provide[...]`; không có scope lồng nhau, scope theo request hay theo run phải tự dựng bằng `Resource` hoặc context var; từng có giai đoạn chậm ra bản hỗ trợ Python mới |
| D4. `dishka` | Provider khai báo theo kiểu trả về; scope lồng nhau; đóng tài nguyên theo scope; tích hợp FastAPI | Constructor của class không biết framework; scope đúng với run và step; mypy đọc được kiểu | Thêm một dependency và khái niệm provider, scope |

### 3.3 Quyết định

Ngày 2026-12-15, nhóm chọn D3 (`dependency-injector`), vì đây là thư viện DI phổ biến nhất của Python, có nhiều tài liệu và ví dụ để nhóm tra cứu. D4 (`dishka`) được cân nhắc vì có sẵn scope lồng nhau; điểm này được bù bằng container con cho run và bước như dưới.

Cách dùng để tránh hai nhược điểm của D3:

- **Không dùng `@inject` và `Provide[...]` trong code của ứng dụng.** Container chỉ được đọc ở composition root và ở rìa API. Class nhận interface qua constructor, nên mypy kiểm tra được kiểu và class không biết framework.
- **Scope dựng bằng container con:**

| Container | Sống trong | Provider | Ví dụ object |
|---|---|---|---|
| `AppContainer` | Process | `Singleton`, `Resource` (đóng bằng `shutdown_resources()` khi process dừng) | Engine, `CheckpointSaverFactory`, registry, model client gốc, setting |
| `RunContainer` | Một run | `Factory`, `Singleton` trong container con; nhận `run` qua `providers.Dependency` | `RunConfig`, tracer của run, definition version của run |
| `StepContainer` | Một bước | `Resource` cho session và transaction, đóng khi bước xong | `ChangeSet`, snapshot đọc, task brief |

`RunExecution` tạo `RunContainer` từ `AppContainer` khi bắt đầu run; `StepExecution` tạo `StepContainer` cho mỗi bước và gọi `shutdown_resources()` trong `finally`. API process dùng `AppContainer` gắn vào `app.state`; route lấy service qua `Depends` của FastAPI với một hàm đọc từ container, không wiring theo module.

Code DI được tổ chức như sau:

- Mỗi module khai báo provider của mình trong `infrastructure/di.py` (một `DeclarativeContainer` con). Container của entry point ghép các container con, một file cho mỗi entry point (API, worker, eval, script).
- Test unit tạo class trực tiếp với fake; test tích hợp dùng `container.override(...)` với bản in-memory.
- Version của `dependency-injector` được ghim; nâng version qua PR riêng.

Bốn luật đi kèm:

- Không đọc `get_settings()` ngoài container; class nhận phần setting nó cần.
- Không gọi constructor của implementation hạ tầng ngoài container và test.
- Registry là `Singleton` của `AppContainer`, không singleton của module ([target architecture](07-target-architecture.md) mục 15A).
- Runtime context của LangGraph chỉ được `GraphWalker` tạo; không code nào đọc `config["configurable"]`.

### 3.4 Container của process và phần còn lại

`ProcessContainer` (`process_container.py`), `AppContainer` (`composition/container.py`) và `WorkerContainer` (`worker.py`) đã có; hai container sau kế thừa `ProcessContainer`. `RunContainer` và `StepContainer` chưa có. Bảng dưới ghi cách làm hiện tại và việc còn lại:

| Việc | Cách làm hiện tại | Khi có `RunContainer` |
|---|---|---|
| Đọc `app.state` | `app.state` chỉ giữ các phần của app; `platform/app_state.py` lấy từng phần theo `AppKey` có kiểu, và `keep_container` gán provider của container cho từng key | Giữ nguyên |
| Tạo service cho route | File `dependencies.py` của từng feature tạo service từ phần của container mà nó cần; route chỉ khai báo service | Giữ nguyên |
| Setting của model | Registry của model là `Singleton` của `ProcessContainer`, được đọc một lần cho mỗi process, và không biết workflow có những role nào; route nhận registry qua `model_catalog.ServedModels`. Luật model nào phục vụ role nào của workflow nằm ở `features/model_catalog` và phần kiểm tra model của project, account, run. `ModelClients` nhận registry và setting qua constructor; `modules/model_access/` không đọc `get_settings()` | Model client của run do `RunContainer` tạo |
| Dependency của node | `RunContextFactory` tạo `RunContext` có kiểu (sink, model của run, các element như setting của agent và của decision layer) và truyền qua runtime context của LangGraph | `RunContainer` tạo `RunContext` |
| State của request | Chỉ `platform/http/request_state.py` ghi và đọc `request.state` | Giữ nguyên |
| Kiểm tra luật | Test `settings_access` trong `tests/architecture/` đếm lần gọi `get_settings()`, lần tạo class setting tại chỗ, lần đọc `request.state` và chuỗi `configurable` ngoài chỗ được phép; danh sách vi phạm cũ không còn module nào | Giữ nguyên |

Run job nhận `RunJobDependencies` và reply job của assistant nhận `ReplyJobDependencies`, gồm đúng các nhóm setting chúng đọc và registry của model, không nhận cả `Settings`. Node vẫn lấy model client qua hàm của `modules/model_access/`, chưa qua constructor của role.

Một chỗ còn đọc giá trị toàn cục của process:

- **Workflow definition.** `definition.py` nạp definition mới nhất lúc import, và node đọc luật (`agent_roles`, `question_rules`) từ bản đó. Run lưu `workflow_version` nhưng node không đọc definition theo version này, nên một run được resume sau khi definition đổi sẽ chạy theo luật mới. Cần sửa khi có `RunContainer`: container nạp definition theo version của run và đưa vào `RunContext`.

## 4. Lint và kiểm tra tự động

### 4.1 Ruff: thêm luật

| Luật | Bắt gì | Vì sao với thiết kế này |
|---|---|---|
| `C90` (max-complexity 10) | Hàm quá nhiều nhánh | Hàm node và hàm sửa output hiện rất dài; chặn hàm mới như vậy |
| `SLF` | Truy cập thành viên private của object khác | Module không đọc bên trong module khác |
| `FBT` | Tham số boolean vị trí | Hàm nhận tham số boolean thường làm hai việc và dễ bị gọi sai |
| `ARG` | Tham số không dùng | Interface có tham số thừa mà không caller nào dùng |
| `ERA` | Code bị comment | |
| `T20` | `print` | Log qua logger; script đã được miễn |
| `RET`, `PIE` | Return và cấu trúc thừa | |
| `TRY`, `EM` | Raise và message lỗi | Lỗi có message cố định, dễ test |
| `PLR0904` (luật preview của Ruff) | Class quá nhiều method public | Dấu hiệu class nhiều trách nhiệm (`ArtifactSink` 16 method) |

Bổ sung để code dễ đọc và đúng thói quen tốt:

| Luật | Bắt gì | Vì sao |
|---|---|---|
| `D` với `convention = "google"`, chỉ `D1` cho API public | Thiếu docstring hoặc docstring sai mẫu | CONTRIBUTING đã yêu cầu docstring Google style cho phần public; hiện chưa có gì kiểm tra |
| `DTZ` | `datetime` không có múi giờ | Thời gian lưu và trả theo UTC (`API.md`) |
| `PTH` | `os.path` thay vì `pathlib` | Một cách xử lý đường dẫn |
| `G`, `LOG` | Log bằng f-string hoặc `%` thay vì event có field | CONTRIBUTING yêu cầu log là event có context |
| `BLE` | `except Exception` rộng | Lỗi phải theo bảng mã lỗi (`18-error-codes.md`), không bị bỏ qua |
| `A` | Tên trùng và ẩn builtin (`id`, `type`, `input`) | Tránh lỗi khó thấy |
| `PERF` | Vòng lặp chậm có cách viết sẵn | |
| `PGH` | `# noqa` và `# type: ignore` không ghi mã luật | Mỗi ngoại lệ phải nói rõ luật nào |
| `TD`, `FIX` | TODO không đúng mẫu | Mẫu `TODO(P0): ...`, không mã yêu cầu hay đường dẫn tài liệu |
| `TID251` (`banned-api`) | `os.getenv`, `os.environ` ngoài settings; `datetime.utcnow` | Cấu hình chỉ qua `Settings` |
| `INP` | Package thiếu `__init__.py` | import-linter cần package rõ ràng |
| `FURB` (preview) | Cách viết cũ có cách mới gọn hơn | |
| `ANN401` | `Any` trong chữ ký hàm | Giá trị đã biết hình dạng phải có kiểu có tên, để mypy kiểm tra được |
| `PLR2004` với `allow-magic-value-types = []` | So sánh với chuỗi viết tại chỗ, ví dụ `status == "draft"` | Mặc định Ruff bỏ qua chuỗi; giá trị của một tập đóng phải là member của enum hoặc hằng có tên |

Bổ sung sau khi soát các luật Ruff chưa bật:

| Luật | Bắt gì | Vì sao |
|---|---|---|
| `C4` | Comprehension thừa, ví dụ `{k: v for k, v in d.items()}` | Viết `dict(d)` ngắn và rõ hơn |
| `ISC003`, `ISC004` | Nối chuỗi bằng `+` hoặc viết liền hai chuỗi trong list không có ngoặc | Hai chuỗi viết liền trong list có thể là do thiếu dấu phẩy; có ngoặc thì người đọc biết đó là chủ ý |
| `PYI` | Kiểu trả về của `__enter__` không phải `Self`, `TypeVar` không dùng | |
| `TID252` | Import tương đối | Mọi import ghi đủ đường dẫn từ `khoailanggraph` |
| `PLR0914` (preview) | Hàm có hơn 15 biến local | Cùng nhóm với `max-branches` và `max-statements` |
| `PLC2701` (preview) | Import tên bắt đầu bằng `_` từ module khác | Tên `_` là nội bộ của module; nơi khác cần thì tên đó phải public |
| `FURB118`, `RUF052` (preview) | Lambda viết lại operator; biến `_x` vẫn được dùng | |
| `RUF029` (preview) | Hàm `async` không `await` | Hàm `async` không `await` chạy hết trên event loop, nên việc nặng trong đó chặn các request khác; hàm thường thì FastAPI và Starlette chạy trong thread. Chỗ phải `async` để khớp interface (handler lỗi, dependency, tool và check của assistant) ghi lý do trên dòng; test bỏ qua luật vì test async để dùng async fixture |
| `PLR6301` (preview) | Method không dùng `self` | Thành hàm của module hoặc `staticmethod`. Method của một Protocol ghi `noqa`; test bỏ qua luật vì fake phải khớp protocol |

Ngưỡng của Pylint trong Ruff, đặt rõ thay vì mặc định:

| Ngưỡng | Giá trị | Ghi chú |
|---|---|---|
| `max-args` | 5 | Hơn 5 tham số thì gom thành object (`StepContext`, `RoleSpec`) |
| `max-branches` | 10 | |
| `max-statements` | 40 | |
| `max-returns` | 5 | |
| `max-public-methods` | 12 | Cho `PLR0904` |

mypy thêm `warn_unreachable = true` và `enable_error_code = ["ignore-without-code", "redundant-expr", "truthy-bool", "possibly-undefined"]`. Package `khoailanggraph` bật thêm `disallow_any_explicit`; các module đang viết `Any` lúc bật luật nằm trong một override riêng, và một test bắt bỏ module khỏi override khi nó không còn `Any`. Test không bật luật này vì fake và fixture mô phỏng dữ liệu lỏng.

Ngoài lint, CI kiểm tra thêm hai việc. `scripts/audit_dependencies.sh` (`just audit`) tra các dependency trong `uv.lock` với cơ sở dữ liệu lỗ hổng bằng `uv audit`; một lỗ hổng chưa có bản vá được ghi trong script và chỉ được bỏ qua tới khi có bản vá. Model và migration lệch nhau được `tests/test_migrations.py` bắt: test so schema sau `upgrade head` với model bằng `compare_metadata`, trên SQLite và PostgreSQL, nên không cần thêm `alembic check`.

Vi phạm cũ của luật Ruff được đánh dấu trên chính dòng vi phạm bằng `# noqa: <luật> - older than the rule`, không miễn cả file, để dòng mới trong cùng file vẫn bị kiểm tra; `RUF100` báo các dấu không còn cần thiết. Các luật của `tests/architecture/` giữ vi phạm cũ trong baseline của từng luật ở `tests/architecture/baseline/`.

### 4.2 Kiểm tra bằng test

Luật về cấu trúc mà công cụ không kiểm tra được nằm ở `tests/architecture/`. Mọi luật trong bảng đã có test; vi phạm có trước luật nằm trong baseline của luật đó và chỉ được giảm:

| Luật | Ngưỡng | Ngoại lệ |
|---|---|---|
| Kích thước module | 400 dòng | Danh sách file hiện vượt, chỉ được giảm |
| Không hằng số chính sách trong module của agent | Tên `MAX_*`, `*_LIMIT`, `*_TAIL`, `HISTORY_*` | `POLICY_CONSTANTS`: không còn hằng số nào; các giới hạn nằm trong `config/app.yaml`. Chỉ tính giá trị là số viết trong code |
| Không có chỉ dẫn gửi cho model trong Python | Chuỗi trong message gửi model, viết ngoài file prompt | `MODEL_TEXTS`: không còn chỗ nào. Không bắt được chuỗi do một hàm khác trả về, như kết quả của một tool; mô tả field của output không tính, vì thuộc schema |
| Tên implementation | Kết thúc bằng từ cuối của interface, hoặc `Decorator`, hoặc `Facade` với facade của module (mục 5) | Không có vi phạm |
| Giá trị của tập đóng có kiểu có tên | Field hoặc tham số tên `status`, `kind`, `role`, `type`, `stage`, `format`, `intent`, `direction`, `code`, `priority`, `mode`, `level` không được khai báo `str` | `BARE_STR_FIELDS`, chỉ được giảm |
| Kiểu không được kiểm tra | Số `Any`, `cast`, `type: ignore` của từng module không tăng | `LOOSE_TYPES`, chỉ được giảm |
| Đọc setting và state qua chỗ được cấp | Ngoài phần lắp ráp app (`main`, `api/`, `platform/http/`, `platform/app_state.py`, file `dependencies.py` của feature): không gọi `get_settings()`, không dựng class setting tại chỗ, không đọc `request.state` ngoài `platform/http/request_state.py`, không viết chuỗi `configurable` | `AMBIENT_READS`: không còn module nào |
| Message lỗi đọc qua module | Import module `messages` và viết `messages.NAME`, không import từng hằng | Không có vi phạm |
| Tên interface | `Protocol` không có hậu tố `Port` hay tiền tố `I` (mục 5) | Không có vi phạm |
| Tên test double | Class trong test cài đặt một interface của ứng dụng (khai báo làm base hoặc có đủ method) bắt đầu bằng `Fake` hoặc `InMemory` (mục 5) | Không có vi phạm |
| File test không import file test khác | Helper, fixture và fake dùng chung nằm ở `tests/support/` | `TEST_IMPORTS` rỗng, không cho thêm |
| Cắt text qua hàm dùng chung | Không cắt text bằng slice rồi nối `...` ngoài `shared/text.py` | `TEXT_CUTS`: 1 chỗ (cắt ở từ cuối trong `nodes.py`) |
| Cột JSON đọc và ghi qua hàm dùng chung | Không gán `json.dumps(...)` vào cột `*_json`, không `json.loads` một cột `*_json`, ngoài `platform/json_bytes.py` | `JSON_COLUMN_CODECS`: 1 chỗ (response lưu lại của idempotency, có thể là object hoặc list) |
| Đánh số qua hàm dùng chung | Hàm lấy `func.max` của một cột rồi cộng 1 thì phải đưa query đó cho `next_number` hoặc `insert_numbered` của `platform/numbering.py` | `HAND_NUMBERING`: không còn chỗ nào |
| Phân trang qua hàm dùng chung | Không gọi `.offset(...)` cho query và không cắt list từ `cursor` ngoài `platform/paging.py`; query dùng `fetch_page`, list đã có trong bộ nhớ dùng `page_of` | `HAND_PAGING` rỗng |
| Giới hạn của run đọc qua config có kiểu | Không đọc `max_steps`, `max_cost_usd` từ dict bằng `.get` hay subscript ngoài `modules/runs/domain/execution_config.py`; đọc qua `ExecutionConfig` | `RUN_LIMIT_READS` rỗng |

### 4.3 import-linter: contract theo target design

| Contract | Nội dung |
|---|---|
| Layers trong module | `infrastructure` > `application` > `domain` cho mỗi module |
| Độc lập giữa module | Module chỉ import public API của module khác (`../target-design.md` mục 1) |
| Shared | `shared` không import module nào |
| LangGraph | Chỉ `execution.infrastructure` import `langgraph` |
| Provider | Chỉ `llm.infrastructure` import `langchain_openai`, `langchain_anthropic` |
| Observability | Chỉ `observability` adapter import `opentelemetry`, `mlflow` |

Contract LangGraph, Provider và Observability đã có, viết theo đường dẫn module hiện tại. Contract trong module và giữa các module được thêm khi code chia theo module (giai đoạn 8).

### 4.4 Kiểu có tên: hiện trạng và các bước tiếp

Đã làm (2026-12-17):

- Trạng thái của các bản ghi là `StrEnum` trong `domain/statuses.py`: user, project, thread, run, step, interrupt, review, export, tác giả và delivery của message. Cột dùng `StrEnumType` của `platform/db.py`: DB vẫn lưu text và không có `CHECK`; giá trị ngoài enum bị từ chối khi ghi (`ValueError`), và service chuyển input đã kiểm thành member của enum.
- Mã lỗi của run là `ErrorCode` của registry (`18-error-codes.md`); mã lạ do một node trả về được tính là `node_failed`.
- Rẽ nhiều nhánh theo một enum dùng `match` kèm `assert_never` ở nhánh cuối, để thêm member mới thì mypy chỉ ra nhánh còn thiếu. Code hiện chỉ có so sánh một nhánh, nên chưa có chỗ nào dùng. Danh sách phải phủ mọi member (ví dụ thứ tự rollup của project) có test so với enum.

Các bước tiếp theo được làm cùng giai đoạn của [migration plan](08-migration-plan.md) thay đổi đúng phần code đó:

| Bước | Nội dung | Làm cùng |
|---|---|---|
| Tập do definition sở hữu | `ItemKind`, `RoleName`, `LinkType`, `NodeName` là `NewType` trên `str`; chỉ catalog dựng từ definition tạo ra giá trị (`catalog.parse(raw)` trả `None` khi không có); một test chặn gọi thẳng `ItemKind(...)` ngoài catalog. Gỡ phần lớn `BARE_STR_FIELDS` (`kind`, `role`, `stage`) | Giai đoạn 7 |
| Output của LLM | Thay `dict[str, Any]` bằng model có kiểu; change set nhận model, không nhận dict | Giai đoạn 6 |
| Id | `RunId`, `ProjectId`, `ThreadId`, `ItemId` là `NewType` trên `UUID` ở chữ ký của service và domain (176 tham số `*_id: UUID` lúc đo); ORM row giữ `UUID` | Giai đoạn 8, khi chữ ký của từng module được viết lại |
| Vị trí của enum | Enum trạng thái chuyển từ `domain/statuses.py` vào `domain` của module sở hữu nó | Giai đoạn 8.1 |
| Schema của API | Các `Literal` trạng thái trong `features/*/schemas.py` (ba bản `RunStatus`) dùng chung enum; OpenAPI đổi từ `enum` tại chỗ sang component, nên làm cùng việc sinh client từ OpenAPI | Khi quyết định cách sinh client |

Thói quen để các danh sách thật sự giảm:

- PR sửa một module thì gỡ các dấu `# noqa: ... - older than the rule` của các dòng PR đó sửa và hạ con số của module trong `LOOSE_TYPES` (checklist ở [migration plan](08-migration-plan.md#15-checklist-cho-mỗi-pr)).
- Cuối mỗi giai đoạn, ghi ba con số vào `02-current-state-gap.md`: số entry của `BARE_STR_FIELDS`, tổng `LOOSE_TYPES`, số dấu `older than the rule`. Lúc bật luật (2026-12-17) là 201, 455 và 555; sau khi chuyển trạng thái sang enum là 187, 455 và 504.

### 4.5 Luật sẽ bật sau

Các luật dưới đây chưa bật vì code hiện tại còn vi phạm nhiều, hoặc vì phần code mà luật kiểm tra chưa có. Mỗi dòng ghi cách kiểm tra và việc phải xong trước khi bật. Khi bật một luật, chuyển dòng của nó lên bảng của mục 4.1, 4.2 hoặc 4.3.

Test trong `tests/architecture/`:

| Luật | Cách kiểm tra | Việc phải xong trước khi bật |
|---|---|---|
| Snapshot request gửi model | Mỗi loại request gửi model có một file snapshot; đổi prompt hay context thì snapshot đổi trong cùng PR | Cần một chỗ duy nhất gọi model để chụp request (bước 0.5 của [migration plan](08-migration-plan.md)) |
| Catalog `ItemKind` | Không gọi thẳng `ItemKind(...)` ngoài catalog | Giai đoạn 7, xem mục 4.4 |

import-linter:

| Contract | Việc phải xong trước khi bật |
|---|---|
| Layers trong module, độc lập giữa module, `shared` không import module | Code chia theo module (giai đoạn 8) |
| Chỉ adapter observability import `opentelemetry`, `mlflow` | Có `shared/observability/` (giai đoạn 1) |

Các mục của `backend/CONTRIBUTING.md` đánh dấu `(not in place yet)` hay `(not checked yet)` có test khi phần code của chúng được viết: routing, review và limit không đọc text không tin cậy; role chỉ ghi các kind trong `output` của nó; quote có trong nguồn đúng từng chữ; tool mạng chỉ nhận tham số có cấu trúc; run giữ version của definition lúc bắt đầu; definition mới khai báo `migrations`; state đổi field thì có upcaster.

## 5. Naming

Đã ghi vào `backend/CONTRIBUTING.md` mục Naming.

Bổ sung cho naming của CONTRIBUTING (snake_case, PascalCase, UPPER_SNAKE_CASE):

| Loại | Quy tắc | Ví dụ |
|---|---|---|
| Interface (`Protocol`) | Danh từ theo vai trò, không hậu tố `Port` hay tiền tố `I` | `CheckpointStore`, `EntryRepository`, `ModelClient` |
| Implementation | Công nghệ hoặc cách làm ở đầu, interface ở cuối | `LangGraphCheckpointStore`, `SqlEntryRepository`, `InMemoryCheckpointStore` |
| Fake trong test | `Fake*` khi có hành vi giả lập, `InMemory*` khi lưu thật trong bộ nhớ | `FakeWorkflowWalker`, `InMemoryCheckpointStore` |
| Decorator | Việc thêm vào, rồi `Decorator` | `BudgetDecorator` |
| Facade của module | Tên module, rồi `Facade`; có thể chuyển tiếp nguyên thao tác của module | `ProjectsFacade` |
| Use case trong `application` | Động từ và tân ngữ | `StartRun`, `AnswerReview`, `RestoreItem` |
| Lệnh của `ChangeSet` | Động từ và tân ngữ, không hậu tố | `AddEntry`, `Supersede` |
| Specification | Mệnh đề đúng sai | `RequirementHasStory`, `NoCycle` |
| Event của run | `snake_case`, danh từ và quá khứ phân từ hoặc trạng thái | `node_start`, `artifact_created` (đã có) |
| Span | Theo OpenTelemetry GenAI semantic conventions cho thuộc tính (`gen_ai.request.model`, `gen_ai.usage.input_tokens`); tên span `run`, `step`, `llm`, `tool` ([tracing design](05-tracing-design.md)) | |
| Key trong definition | `snake_case`, ổn định giữa các version | `memory_scope`, `budget_tokens` |
| Test | `test_<subject>.py`, `<subject>_cases.py` ([test strategy](09-test-strategy.md)) | |

## 6. CONTRIBUTING cần đổi

Đã làm: phần backend tách ra `backend/CONTRIBUTING.md` (như `frontend/CONTRIBUTING.md`), có luật lint, naming, DI, prompt, prompt injection, version và mã lỗi; `CONTRIBUTING.md` gốc giữ phần chung và trỏ tới. Các câu dưới đây đã được sửa trong file mới.


| Câu hiện tại | Vấn đề | Đổi thành |
|---|---|---|
| "Prompts live in files/constants, not inline" | Cho phép prompt trong hằng số Python, trái `prompts.py` và [role spec](14-role-spec-as-data.md) | Prompt chỉ ở file `.md` có version |
| "inject the implementation at run time (LangGraph runtime context or `config["configurable"]`)" | Target design dùng constructor injection; chỉ `GraphWalker` biết `configurable` | Theo mục 3.3 |
| "One graph per package ... `state.py`, `nodes.py`, `graph.py`, `prompts.py`" | Target design tách node theo role và dựng graph từ definition | Theo `../target-design.md` mục 2 và [target architecture](07-target-architecture.md) mục 13 |
| "Ports only where things change" | Đúng; giữ | Thêm: interface có hai implementation trở lên, kể cả implementation cho test hoặc eval |

## 7. Best practice nên theo và tài liệu tham khảo

### 7.1 Kiến trúc ứng dụng

| Tài liệu | Dùng cho phần nào | Điều nên lấy |
|---|---|---|
| Percival và Gregory, *Architecture Patterns with Python* (cosmicpython.com) | Module, `domain`/`application`/`infrastructure`, `ChangeSet` | Repository, Unit of Work, service layer, composition root và test với fake, viết bằng Python |
| Cockburn, *Hexagonal Architecture* | Interface và adapter | Port do phía ứng dụng định nghĩa |
| Modular monolith (Kamil Grzybek, *modular-monolith-with-ddd*) | Ranh giới module, public API, transaction chung | Kiểm tra ranh giới bằng test kiến trúc |
| MADR | ADR | Mẫu: context, drivers, options, outcome, consequences |

### 7.2 Agent và LLM

| Tài liệu | Dùng cho phần nào | Điều nên lấy |
|---|---|---|
| Anthropic, *Building effective agents* | A1 | Workflow trước, agent chỉ ở bước cần |
| Anthropic, *Effective context engineering for AI agents* | [context design](04-context-design.md), [agent memory](13-agent-memory.md) | Context là tài nguyên có hạn; compaction, ghi chú có cấu trúc, agent con |
| Anthropic, *Writing effective tools for agents* | [tools design](03-tools-design.md) | Tool ít mà rõ, kết quả gọn, lỗi có hướng dẫn sửa |
| HumanLayer, *12-factor agents* | Toàn bộ | Đối chiếu từng factor: tự giữ prompt, tự giữ context window, lỗi gọn trong context, agent nhỏ tập trung, pause và resume qua API đơn giản; factor "unify execution state and business state" nên đọc cùng A3 |
| LangGraph docs: persistence, durable execution, human-in-the-loop | A3 (S4) | Durability mode, side effect phải idempotent khi node chạy lại, `interrupt()` |
| OpenTelemetry GenAI semantic conventions | [tracing design](05-tracing-design.md) | Tên thuộc tính của span LLM, để MLflow và công cụ khác hiểu |
| OWASP Top 10 for LLM Applications | Material từ web và upload | Prompt injection: tài liệu ngoài là dữ liệu, đặt trong tag dữ liệu, không cho nó gọi tool ghi |

### 7.3 Kiểm thử

| Công cụ | Dùng cho | Ghi chú |
|---|---|---|
| Snapshot test (`syrupy` hoặc file golden tự viết) | Request gửi model của từng role | Thêm dependency nếu chọn `syrupy` |
| Property test (`hypothesis`) | Bất biến của `ChangeSet`: không vòng link, `supersedes` không trỏ ngược, version tăng | Thêm dependency |
| Ghi và phát lại lời gọi model | Test tích hợp không gọi model thật | Mở rộng `fake_llm` hiện có, đọc từ payload của trace |

### 7.4 Chỗ trong thiết kế nên làm chặt hơn

| Chỗ | Thiết kế |
|---|---|
| Prompt injection từ tài liệu web và upload | `16-prompt-injection.md` |
| Definition, prompt hoặc schema đổi khi run đang dở | `17-version-changes.md` |
| Mã lỗi chung cho HTTP, run, bước, tool | `18-error-codes.md` |
| Hủy giữa một lời gọi model dài | Timeout theo role trong definition (`execution.timeout_seconds`, [role spec](14-role-spec-as-data.md)); lời gọi model nhận tín hiệu hủy; mã lỗi `timeout` và `cancelled` theo [error codes](18-error-codes.md) |

## 8. Checklist

- [x] Snapshot request của mọi role có trước giai đoạn 4.
- [x] Ratchet: contract, kích thước file, luật Ruff mới; mỗi loại có danh sách ngoại lệ chỉ được giảm.
- [ ] Composition root theo scope app, run, step; không đọc setting ngoài composition root.
- [ ] ADR cho từng quyết định.
- [x] `backend/CONTRIBUTING.md` tách từ `CONTRIBUTING.md` gốc, có naming, DI, lint, prompt injection, version, mã lỗi.
- [ ] Thiết kế ở [prompt injection](16-prompt-injection.md), [version changes](17-version-changes.md), [error codes](18-error-codes.md) được duyệt.
