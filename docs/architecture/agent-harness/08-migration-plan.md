# Lộ trình migrate backend tới target architecture

- **Loại tài liệu:** kế hoạch, bản nháp chưa duyệt chung.
- **Nội dung:** các giai đoạn migrate, danh sách việc, cách gom việc thành PR, issue theo giai đoạn, cách tách PR #122 và #123, rủi ro.
- **Mục tiêu của lộ trình:** [target architecture](07-target-architecture.md) cho phần harness và `../target-design.md` cho phần module. Lộ trình này thay mục 8 của `../target-design.md` bằng một thứ tự gộp cả hai phần; các bước của mục 8 đó vẫn có mặt, ở giai đoạn 0 và 8.
- **Cách đọc mã:** mỗi việc có mã `<giai đoạn>.<số>` (ví dụ 4.3) kèm tên ngắn, riêng việc của comment có mã CM.1 đến CM.5 (mục 7A); mỗi PR gom có mã G1 đến G34 (mục 2A). Các mã quyết định (A, D, P, M) có nghĩa trong bảng mã ở [README](README.md#mã-viết-tắt).
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Nguyên tắc](#1-nguyên-tắc)
- [2. Tổng quan các giai đoạn](#2-tổng-quan-các-giai-đoạn)
- [2A. Gom PR](#2a-gom-pr)
- [3. Giai đoạn 0: chuẩn bị](#3-giai-đoạn-0-chuẩn-bị)
- [4. Giai đoạn 1: tracing](#4-giai-đoạn-1-tracing)
- [5. Giai đoạn 2: baseline](#5-giai-đoạn-2-baseline)
- [6. Giai đoạn 3: model gateway](#6-giai-đoạn-3-model-gateway)
- [7. Giai đoạn 4: context, chỉ thị và độ mới của dữ liệu](#7-giai-đoạn-4-context-chỉ-thị-và-độ-mới-của-dữ-liệu)
- [7A. Comment của người dùng](#7a-comment-của-người-dùng)
- [8. Giai đoạn 5: agent loop và read tool](#8-giai-đoạn-5-agent-loop-và-read-tool)
- [9. Giai đoạn 6: change set và role dạng loop](#9-giai-đoạn-6-change-set-và-role-dạng-loop)
- [10. Giai đoạn 7: workflow điều khiển bằng definition](#10-giai-đoạn-7-workflow-điều-khiển-bằng-definition)
- [11. Giai đoạn 8: module, execution và worker](#11-giai-đoạn-8-module-execution-và-worker)
- [12. Issue theo giai đoạn](#12-issue-theo-giai-đoạn)
- [13. Tách PR #122 và #123](#13-tách-pr-122-và-123)
- [14. Rủi ro](#14-rủi-ro)
- [15. Checklist cho mỗi PR](#15-checklist-cho-mỗi-pr)

---

## 1. Nguyên tắc

1. **Ghi trace trước, đo sau, đổi hành vi cuối cùng.** Tracing (giai đoạn 1) và baseline (giai đoạn 2) đi trước mọi thay đổi hành vi của agent. Không đổi hành vi của agent khi chưa đo được tác động.
2. **Không rewrite.** Mỗi PR giữ nguyên hành vi ngoài, trừ PR ghi rõ là đổi hành vi; PR đổi hành vi của agent kèm bảng so sánh eval (`06-evaluation-loop.md` mục 5).
3. **Code mới đặt đúng vị trí theo target design ngay khi có thể.** Phần trừu tượng mới đi thẳng vào `shared/` (package mới, không xung đột). Phần business mới đặt cạnh nơi ở hiện tại của nó (`agents/`, `features/`, `domain/`) và được chuyển cùng đợt tách module ở giai đoạn 8 bằng `git mv`. Như vậy việc dời file lớn không chặn việc sửa chất lượng.
4. **Mỗi bước bỏ một phần cũ.** PR thay một cơ chế thì xóa cơ chế cũ trong cùng PR hoặc PR kế tiếp (ví dụ hàm `_normalize_*` bị xóa khi role của nó dùng change set). Không để hai cơ chế song song lâu.
5. **Luật import đi trước code.** Contract mới của import-linter được thêm ngay khi package mới được tạo, để code mới không vi phạm luật ngay từ đầu.
6. **Test trước code.** Mỗi PR đổi hành vi bắt đầu bằng test của target behavior, đánh dấu pending, rồi mới sửa code (`09-test-strategy.md` mục 8). Case của test cũ được giữ, kết quả mong đợi được xét lại theo `10-test-audit.md`.
7. **Một PR một chủ đề, theo bảng gom ở mục 2A.** PR nhỏ cùng loại (fix, refactor, docs) gom lại, mỗi việc một commit; PR đổi hành vi của agent không gộp với refactor.
8. **Hành vi hiện tại không phải chuẩn.** Snapshot request (PR 0.5) chỉ để thấy được prompt và context thay đổi, không để giữ hành vi cũ. PR refactor giữ snapshot không đổi, vì refactor không được đổi hành vi một cách vô tình. PR đổi hành vi cập nhật snapshot có chủ đích, và được đánh giá bằng test của target behavior (case lấy từ report và `10-test-audit.md`) và bảng eval, không bằng việc giống hành vi cũ. Khi hành vi hiện tại sai, PR sửa nó là PR đổi hành vi, tách khỏi PR refactor.

## 2. Tổng quan các giai đoạn

| Giai đoạn | Việc | Đổi hành vi của agent | Phụ thuộc | Cỡ ước lượng |
|---|---|---|---|---|
| 0 | Tài liệu, contract import, shared kernel | Không | | S |
| 1 | Tracing | Không | 0 | M |
| 2 | Evaluation harness tối thiểu và baseline | Không | 1 | M |
| 3 | Model gateway: registry, decorator, cache, retry có phản hồi lỗi | Có (cache, retry) | 1, 2 | M |
| 4 | Context builder, task brief, đọc dữ liệu mới | Có (#136, #139) | 2 | M |
| 5 | Agent loop, tool registry, read tool dùng chung | Không (chỉ chuyển corpus builder và assistant) | 1, 3 | M |
| 6 | Change set; role dạng loop theo thứ tự | Có | 4, 5 | L |
| 7 | Graph dựng từ definition, giới hạn vòng | Có (#130) | 2 | M |
| 8 | Tách module, Runs và Execution, worker, Postgres | Không | 6 hoặc làm song song từng module | L |

Phần frontend của việc bỏ sửa tay (#148) đi trước backend: PR FE-1 đến FE-4 ở `12-frontend-impact.md` mục 5.

PR 1.0 không phụ thuộc giai đoạn 0 và làm được ngay, vì nó chỉ thêm một service và một biến môi trường dùng khi phát triển.

Phần comment (mục 7A) có hai nửa: ghi và đọc comment làm được sau giai đoạn 0, còn phần agent xử lý comment đứng sau giai đoạn 4.

Giai đoạn 7 độc lập với 3 đến 6 và có thể làm song song. Giai đoạn 8 có thể bắt đầu với các module không liên quan đến run (Accounts, Documents, Exports) bất cứ lúc nào sau giai đoạn 0.

## 2A. Gom PR

Các bảng của từng giai đoạn liệt kê việc ở mức nhỏ để dễ theo dõi. Khi mở PR, gom các việc theo bảng dưới. Luật gom:

- Một PR một chủ đề mà người review hiểu được trong một lần đọc; khoảng 300 đến 800 dòng thay đổi, không tính test, migration sinh ra và file generated.
- Refactor (không đổi hành vi) và đổi hành vi của agent không chung PR.
- Fix nhỏ độc lập gom một PR, mỗi fix một commit.
- PR đổi hành vi của agent kèm bảng eval; PR nào cần eval thì đứng sau G7.

| PR gom | Gồm việc | Loại | Phụ thuộc |
|---|---|---|---|
| G1 docs và ADR | 0.1 docs, 0.7 ADR, `backend/CONTRIBUTING.md` | docs | |
| G2 test và snapshot | 0.4 test infrastructure, 0.5 snapshot của request | test | |
| G3 lint và contract | 0.2 import contracts, luật Ruff và mypy mới, luật trong `test_layout.py` ([foundations](15-foundations.md) mục 4), cùng danh sách ngoại lệ | build | G2. Đã làm, trừ luật về hằng số chính sách, chỉ dẫn viết trong Python và tên implementation |
| G4 shared kernel và container DI | 0.3 shared kernel, 0.6 container DI | refactor | G3 |
| G5 MLflow | 1.0 MLflow | build | Đã làm |
| G6 tracing lõi | 1.1 phần dùng chung, 1.2 span run và step, 1.3 span llm, 1.4 span tool | feat | Đã làm trước, không cần G4 |
| G7 eval baseline | 2.1 runner của eval, 2.2 task và grader, 2.3 baseline | feat | G6 |
| G8 fix từ PR #122 | T1 các lỗi còn trên `main`, T2 research không hỏng run, T5 trạng thái validation, T8 review rỗng không dừng run; một PR, mỗi lỗi một commit, test đỏ vào trước | fix | G2 |
| G9 tracing đầy đủ | 1.5 event repair | feat | G6 |
| G10 model gateway | 3.1 ProviderRegistry, 3.2 ChatClient, 3.3 retry lỗi tạm thời | refactor | G6 |
| G11 hành vi của model gateway | 3.4 retry khi lỗi parse, 3.5 prompt cache, T3 model Claude 5.5, T4 dừng câu trả lời lặp | đổi hành vi | G7, G10 |
| G12 chỉ thị và độ mới | 4.1 task brief, 4.2 bỏ bản sao item trong state, T9 input tới đúng bước | đổi hành vi (#136, #139) | G7 |
| G13 context builder | 4.3 ContextBuilder, 4.4 công thức context | refactor | G12 |
| G14 ngân sách và compaction | 4.5 ngân sách context, 4.6 memory, 4.7 compaction cho thread | đổi hành vi | G13 |
| G15 recap của bước và tóm tắt phỏng vấn | 4.8 recap của bước, 4.9 tóm tắt phỏng vấn | đổi hành vi | G14 |
| G16 agent loop | 5.1 AgentLoop, 5.4 mô tả tool có version | refactor | G10 |
| G17 read tool và corpus builder | 5.2 corpus builder dạng loop, 5.3 read tool, T11 bỏ fallback của research | đổi hành vi nhỏ | G16 |
| G18 change set | 6.1 ChangeSet, 6.2 đường lưu mới, T6 step thất bại không để lại gì | refactor | G16. Đã làm, trừ adapter `single` đổi output thành change set (node vẫn ghi từng thay đổi qua `StepChanges`) |
| G19 pilot analyst | 6.3 analyst dạng loop | đổi hành vi, điểm quyết định D-T1 | G18 |
| G20 engineer và backlog | 6.4 engineer dạng loop, 6.5 backlog dạng loop, T10 trace theo item thay thế | đổi hành vi | G19. 6.4 và 6.5 đã làm, chưa chạy eval |
| G21 validator | 6.6 validator dạng loop, T13 checklist của validator | đổi hành vi | G20 |
| G22 miner và persona generator | 6.7 miner dạng loop, 6.8 persona generator dạng loop | đổi hành vi | G19 |
| G23 role spec | 7.a, 7.c, 7.d | refactor | G13 |
| G24 graph từ definition | Các bước của `../definition-driven-graph.md` mục 4, T12 epic | refactor, rồi đổi hành vi ở phần giới hạn vòng (#130) | G23 |
| G25 material từ definition và open point | 7.b, 7.e, T14 open point | đổi hành vi | G21, G24 |
| G26 module | 8.1 khung module, chia theo nhóm 2 đến 3 module, mỗi nhóm một PR | refactor | G18 |
| G27 execution và commit idempotent | 8.2 tách executor, 8.2a commit idempotent | refactor | G26 |
| G28 checkpointer | 8.2b checkpointer, 8.2c node safe_point | refactor | G27, G24 |
| G29 tách node | 8.3 tách nodes.py | refactor | G22 |
| G30 worker | 8.4 worker | feat | Đã làm trước, không cần G28 |
| G31 eval trên execution | 8.5 eval trên execution | refactor | G27 |
| G32 dữ liệu và API của comment | CM.1 dữ liệu của comment, CM.2 endpoint và quyền | feat | G2, G4 |
| G33 giao diện comment | CM.3 giao diện comment | feat | G32, FE-1 |
| G34 agent xử lý comment | CM.4 comment thành chỉ thị, CM.5 bước trả lời comment | đổi hành vi (#133) | G12, G32 |
| FE-1 bỏ sửa tay | FE-1 của [frontend impact](12-frontend-impact.md) | refactor | |
| FE-2 lịch sử và restore | FE-2, FE-3 của [frontend impact](12-frontend-impact.md) | feat | backend trả `inputs` |
| FE-3 tên item | FE-4 của [frontend impact](12-frontend-impact.md) | feat | backend trả `title`, `mentions` |

Bảng chống prompt injection (`16-prompt-injection.md`), đổi version khi run đang dở (`17-version-changes.md`) và mã lỗi (`18-error-codes.md`) có PR riêng ghi trong từng tài liệu đó; chúng gắn vào các PR gom ở trên như ghi ở mục kế hoạch của mỗi tài liệu.

## 3. Giai đoạn 0: chuẩn bị

| PR | Nội dung | Xong khi |
|---|---|---|
| 0.1 docs | Thư mục `docs/architecture/agent-harness/`; sửa mục 4 của `docs/architecture/README.md` theo code hiện tại | Đã làm trong đợt này, chờ review |
| 0.2 import contracts | Mỗi thư viện ngoài chỉ được import ở phần code làm adapter cho nó, viết theo đích của target design: cấm `langgraph` ở mọi package, ngoại lệ `agents.requirements_engineering.graph` và `.routing` cho tới khi có `GraphWalker`; cấm package của provider ngoài `llm.factory` (ngoại lệ `typesafe_sdk` trong `decisions.py`); giới hạn chỗ import `langchain_core`, `fastapi`, `sqlalchemy`, `pydantic_settings`; `domain` và `shared` không import thư viện hạ tầng. Ngoại lệ nằm trong `ignore_imports` và chỉ được giảm | `uv run lint-imports` qua trên code hiện tại. Đã làm ngày 2026-12-18 |
| 0.3 shared kernel | Bước 1 của `../target-design.md` mục 8: dời `ApiError`, `Page`, `Cursor`, phần chung của `deps` ra `shared/types`; bỏ 31 dòng `ignore_imports` của contract layers | Contract layers không còn ngoại lệ. Đã làm: error ở `shared/types`, phần cần FastAPI (`Page`, `Cursor`, dependency của request, idempotency) ở `platform/http/` |
| 0.4 test infrastructure | `support/params.py`, `test_layout.py`, luật link theo bảng case, test pending của vòng link trên đường ghi của agent (`09-test-strategy.md` mục 9); sửa các test sai của `10-test-audit.md` mục 3.3, 3.4 và đánh dấu pending | Suite xanh; `pytest -rx` liệt kê các case pending với issue. Đã có `support/params.py`, `test_layout.py` và bảng case của luật link |
| 0.5 snapshot của request | Snapshot request gửi model của từng role với dữ liệu mẫu cố định (`15-foundations.md` mục 2); snapshot ghi lại hiện trạng, không khẳng định hiện trạng đúng (nguyên tắc 8) | Mọi role có snapshot; đổi prompt hay context thì snapshot đổi trong cùng PR. Đã làm ở `backend/tests/model_requests/`: request đầu tiên của mỗi loại, gồm cả các bước hỏi trước khi viết và assistant |
| 0.6 container DI | `dependency-injector`: `AppContainer`, `RunContainer`, `StepContainer`; luật không đọc setting ngoài container ([foundations](15-foundations.md) mục 3) | Contract import và test layout kiểm tra luật; container kiểm tra graph phụ thuộc khi tạo. Đã làm phần container của process: `AppContainer` cho API, `WorkerContainer` cho worker, registry của model là `Singleton`, route `/models` ở `features/model_catalog`, contract chỉ cho composition root import thư viện. `RunContainer` và `StepContainer` làm cùng 8.2 |
| 0.7 ADR | Thư mục `docs/adr/` với mẫu `0000-template.md` mà `CONTRIBUTING.md` đã quy định; một file cho mỗi quyết định A1 đến A6 và các quyết định đã chốt | Bảng [target architecture](07-target-architecture.md) mục 16 trỏ tới file ADR. Đã có thư mục và file mẫu; chưa có file của từng quyết định |

## 4. Giai đoạn 1: tracing

Thiết kế chi tiết ở [tracing design](05-tracing-design.md).

| PR | Nội dung | Xong khi |
|---|---|---|
| 1.0 setup | Service `mlflow` trong `infra/docker-compose.yml` có volume riêng và khởi động trước API và worker; hướng dẫn trong `backend/README.md` | `docker compose up -d --wait mlflow` mở được giao diện MLflow. Đã làm |
| 1.1 phần dùng chung | `shared/observability/` cấu hình SDK của OTel và có các hàm mở span, ghi event, cắt payload, truyền context qua thread. Settings gồm `OTEL_EXPORTER_OTLP_ENDPOINT`, `OTEL_EXPORTER_OTLP_HEADERS` và `TRACE_PAYLOADS`. API và worker gọi `configure_tracing` khi khởi động. Tracing của LangSmith bị tắt | Test unit qua; luật import chỉ cho `shared/observability` import `opentelemetry`; key giả không có trong payload (TR-9). Đã làm |
| 1.2 span run và step | `RunWalker` mở một trace cho mỗi lần thực thi, với `khoai.run_id` và id của thread, và một span cho mỗi bước | Test với `InMemorySpanExporter` (TR-10); một run demo hiện cây span trong MLflow và tìm được theo `khoai.run_id`. Đã làm |
| 1.3 span llm | Factory của Model access gắn một callback vào model; callback mở một span cho mỗi lần gọi, ghi messages, câu trả lời, usage, chi phí và lỗi. Dòng log từ mức `INFO` trở thành event của span đang mở | TR-1, TR-3, TR-6 qua với `fake_llm`. Đã làm |
| 1.4 span tool | Span `tool` ở nơi chạy tool của run và trong `run_tool` của assistant: tham số, kết quả, lỗi; truyền context qua `ThreadPoolExecutor` | TR-2 qua. Đã làm |
| 1.5 ghi log khi sửa output | Các hàm sửa output và fallback của corpus builder chưa ghi log thì ghi một dòng log với `function`, `field`, `before`, `after`; dòng log tự thành event của bước | TR-5 qua: số event khớp số lần sửa trong test. Đã làm một phần: giá trị được trả lại cho model để sửa đã có event; các chỗ code tự sửa chưa ghi đủ |

Sau giai đoạn này, nhóm chạy lại một run demo, đọc trace và cập nhật `02-current-state-gap.md` bằng số liệu thật (số repair, số retry theo role).

## 5. Giai đoạn 2: baseline

Thiết kế chi tiết ở [evaluation loop](06-evaluation-loop.md) mục 6.

| PR | Nội dung | Xong khi |
|---|---|---|
| 2.1 runner của eval | `research/evals/`: mỗi run là một process mở ứng dụng trên SQLite riêng và gọi API, trả lời review theo case, ghi kết quả và trace JSONL | `smoke` chạy được với `--fake-models` và với model thật. Đã làm |
| 2.2 task và grader | 2 case `smoke`, 6 case `dev`, 4 case `rework`; grader code (mục 6 của [evaluation loop](06-evaluation-loop.md) ghi phần chưa có); bảng kết quả markdown và lệnh `compare` | Bảng có trung bình và độ lệch chuẩn qua 3 trial. Đã làm |
| 2.3 baseline | Chạy và lưu baseline với model đã chốt (D-E3) | Baseline lưu trong `research/evals/experiments/<ngày>-baseline/`. Đã chạy ngày 2026-12-21: 10 case, mỗi case 3 lần; kết quả thô được giữ ngoài repo |

## 6. Giai đoạn 3: model gateway

Thiết kế chi tiết ở [target architecture](07-target-architecture.md) mục 10.2.

| PR | Nội dung | Đổi hành vi | Xong khi |
|---|---|---|---|
| 3.1 ProviderRegistry | `ProviderRegistry` thay if/elif trong `modules/model_access/factory.py` (bước 7 của target-design). Đã làm: mỗi provider là một class trong `modules/model_access/providers/`, bảng `PROVIDERS` tìm class theo tên | Không | Test factory qua |
| 3.2 ChatClient | `ChatClient` với decorator Budget (từ `RunCallHooks.before_call`), Tracing (chuyển span `llm` từ 1.3 vào đây); `_invoke`, `_chat_turn` gọi qua `ChatClient` | Không | Test workflow qua; trace không đổi |
| 3.3 retry lỗi tạm thời | `TransientRetryDecorator`; tắt `max_retries` của client LangChain để không chồng retry. Đã làm trước phần phân loại lỗi (`modules/model_access/failures.py`, [error codes](18-error-codes.md) mục 6): lỗi chắc chắn lặp lại không được gọi lại, và mỗi loại lỗi có mã riêng | Có: số lần gọi khi provider lỗi | Test với fake lỗi 429 |
| 3.4 retry khi lỗi parse | Lỗi parse: lần thử sau gửi kèm thông báo lỗi validation, thay vì gửi lại cùng messages. Làm luôn phần chung của [tools design](03-tools-design.md) mục 4.7 (`Vocabulary`, `ValidationIssue`, `describe_issues`, lượt sửa nhận check từ ngoài). Đã làm trước G7 và G10, gồm `ModelClient` là cổng gọi model duy nhất; phần đo bằng eval còn lại | Có | `smoke` và `dev`: tỷ lệ retry do parse giảm, metric khác không giảm |
| 3.5 prompt cache | `CacheDecorator`: `cache_control` cho Anthropic (#126) | Có: chi phí | Test request có `cache_control`; một run với model Anthropic có `cache_read_tokens` lớn hơn 0 |

## 7. Giai đoạn 4: context, chỉ thị và độ mới của dữ liệu

Thiết kế chi tiết ở [context design](04-context-design.md).

| PR | Nội dung | Đổi hành vi | Xong khi |
|---|---|---|---|
| 4.1 task brief | Bảng `directives` thêm `source`, `consumed_by_step_id`; mọi nơi tạo chỉ thị ghi `Directive`; `TaskBriefBuilder`; thay `_directive_for`, `_decisions_of`, `validation_directive`; `StepContext` thêm `brief`, `project_id` và `run_config`, để node không đọc chúng từ state và `RunContext` nữa. Đã làm; chỉ thị bước đã nhận nằm ở phần riêng tới 4.8 ([context design](04-context-design.md) mục 3.2) | Có (#136) | Test review có feedback rồi message; task `rework` của eval không giảm |
| 4.2 bỏ bản sao item trong state | Bỏ danh sách tham chiếu item khỏi state (`personas`, các list `ItemRef`); đọc qua `EntryReader` của bước khi node chạy. Con trỏ phỏng vấn giữ key của các persona đã phỏng vấn trong vòng (`heard_personas`) thay cho vị trí trong danh sách (`active_persona_index`). Sửa `state_schema` của definition v2 tại chỗ. Đã làm | Có (#139) | Test thêm và xóa persona trong lúc review |
| 4.3 ContextBuilder | `shared/agents/context.py`: `ContextBuilder`, `Section`, `SectionRecord`; test ngân sách và overflow | Không | Test unit. Đã làm ([context design](04-context-design.md) mục 2) |
| 4.4 công thức context | Công thức context cho từng role ở chế độ `single`; node gọi `ContextBuilder` thay cho tự ghép `prompt_values`; span `context` | Không (ngân sách đặt đủ lớn để không cắt) | Snapshot test: messages giống hệt trước khi đổi. Đã làm ([context design](04-context-design.md) mục 6): công thức khai báo section và độ ổn định, chưa có ngân sách; `context` là event của span đang mở, theo [tracing design](05-tracing-design.md) mục 3.2; text của section vẫn do node viết, chuyển sang nguồn material ở 7.b |
| 4.5 ngân sách context | Đặt ngân sách theo [context design](04-context-design.md) mục 6 | Có khi project lớn | `dev`: không giảm metric; trace ghi chỗ bị cắt |
| 4.6 memory | `shared/agents/memory.py`: đuôi theo token, tóm tắt tăng dần, dựng lại từ nguồn; bảng `memory_summaries` (`13-agent-memory.md`) | Không | Test unit của [agent memory](13-agent-memory.md) mục 9 |
| 4.7 compaction cho thread | Compaction cho thread của assistant và intent_router; bỏ `runs.message_history.max_messages`, `runs.message_history.max_message_chars` | Có | Thread dài hơn ngân sách vẫn trả lời đúng điều đã nói ở đầu thread |
| 4.8 recap của bước | Nhật ký bước (`recap_json`, `notes` có cấu trúc), phần "Việc bạn đã làm" trong task brief, `memory.recap_scope` theo role trong definition | Có | Eval: rework không làm ngược điều đã quyết |
| 4.9 tóm tắt phỏng vấn | Tóm tắt cuộc phỏng vấn bằng cùng cơ chế | Có | Eval: số câu hỏi lặp và câu trả lời mâu thuẫn giảm |

## 7A. Comment của người dùng

Comment là một trong ba input mà người dùng dùng để yêu cầu thay đổi, cùng với quyết định review và message ([data shape](../../DATA_SHAPE.md#changes-come-from-inputs-of-the-user)). Phần này chưa có code nào: không có bảng, endpoint hay giao diện. Phần comment không thuộc một giai đoạn của mục 2. Nó chia làm hai nửa. Nửa đầu chỉ ghi và đọc comment (#132), không đổi hành vi của agent và làm được bất cứ lúc nào sau giai đoạn 0. Nửa sau cho agent xử lý comment (#133) và đứng sau task brief của giai đoạn 4 (G12), vì comment đi vào bước bằng cùng đường với message.

Các tài liệu đã mô tả phần này ở mức thiết kế, và các PR dưới đây cài đặt đúng thiết kế đó:

- `../../DATA_SHAPE.md` có entity Comment (Later); `../database.dbml` có bảng `comments`; `../../API.md` liệt kê endpoint của comment trong nhóm Later phase.
- `../target-design.md` có module Comments với `CommentService`, `CommentRepository` và required interface `Comment reader` của Execution.
- [Context design](04-context-design.md) mục 3 cho comment thành một `Directive` có `source=comment`. [Target architecture](07-target-architecture.md) mục 12 có `comment_answers` trong `StepResult`. [Agent memory](13-agent-memory.md) ghi comment đã trả lời vào recap của bước. [Role spec as data](14-role-spec-as-data.md) mục 4 khai báo `comments` và `deny` cho từng role.
- [Frontend impact](12-frontend-impact.md) thay nút sửa bằng hành động "Comment" trên item, và cho lịch sử version hiện input gây ra từng version.

| PR | Nội dung | Đổi hành vi | Xong khi |
|---|---|---|---|
| CM.1 dữ liệu của comment | Bảng `comments` theo `../database.dbml`, thêm các trường mà #132 yêu cầu: key đọc được; vị trí của đoạn được comment (field, chỉ số trong field dạng list, đoạn trích cùng phần chữ trước và sau, theo TextQuoteSelector của W3C Web Annotation); `status` (`open`, `pending`, `addressed`, `resolved`) thay cho chỉ `resolved_at`; tác giả có thể là agent để bước trả lời được. `CommentService` và `CommentRepository` đặt ở `features/comments/` và chuyển sang `modules/comments/` ở 8.1. Sửa `DATA_SHAPE.md`, `database.dbml` và `API.md` trong cùng PR, kể cả luật comment trên version cũ ở đoạn dưới bảng | Không | Test của 11 FR `comment-*` ([test audit](10-test-audit.md) mục 5) có mặt, test chưa qua đánh dấu pending với issue; test domain của trạng thái và của đoạn trích qua |
| CM.2 endpoint và quyền | Các endpoint comment của artifact và item trong `API.md`; owner viết, viewer chỉ đọc; người dùng sửa hoặc xóa comment của mình khi chưa có bước nào trả lời nó; comment trên một đoạn chỉ nhận khi đoạn chọn nằm trọn trong giá trị của một field; đoạn trích chuẩn hóa NFC khi lưu và khi tìm | Không | Comment lưu được trong lúc run ghi cùng artifact, không bên nào bị từ chối hay mất dữ liệu; test có chữ tiếng Việt |
| CM.3 giao diện comment | Hành động "Comment" trên item và trên artifact; danh sách comment của project kèm trạng thái; tô sáng đoạn được comment trong reader; đánh dấu comment có đoạn trích không còn | Không | Test e2e: viết, trả lời, sửa, xóa comment; comment của item đã xóa vẫn có trong danh sách |
| CM.4 comment thành chỉ thị | Hành động yêu cầu xử lý các comment đã chọn hoặc mọi comment đang mở (endpoint mới, ghi vào `API.md`); router cũng nhận yêu cầu này qua message. Mỗi comment được chọn thành một `Directive` có `source=comment`, giao cho bước sớm nhất ghi artifact của nó; workflow quay về bước đó tại safe point. Quay về phỏng vấn cần người dùng xác nhận trước. Lần quay về do người dùng yêu cầu không tính vào giới hạn vòng tự động, nhưng vẫn trong giới hạn chi phí và số bước. Comment thêm vào trong lúc đang xử lý được nhận vào cùng lượt khi bước của nó chưa chạy, nếu không thì workflow quay về bước đó sau bước hiện tại | Có (#133) | Test với fake model: quay về bước sớm nhất, comment thêm giữa lượt, run thất bại rồi retry; task `comment` mới của eval |
| CM.5 bước trả lời comment | Bước nhận đầy đủ các comment được giao và danh sách các comment chưa giải quyết khác trên artifact mà nó đọc hoặc ghi, với tool chỉ đọc để mở một comment; số lần đọc comment có giới hạn. Bước trả lời mỗi comment được giao bằng một thay đổi, một lý do từ chối hoặc một câu hỏi; comment chuyển sang `addressed` hoặc `pending` và chờ người dùng giải quyết hay mở lại. Không agent nào giải quyết hay xóa comment. Version ghi vì một comment có `inputs` trỏ tới comment đó; recap của bước ghi `answered_comment_ids`. Run thất bại, bị hủy hoặc chạm giới hạn trước khi trả lời thì comment mở lại. Persona agent và validator không nhận comment; interviewer chỉ nhận comment được giao | Có (#133) | Bước không được giao comment không đổi item nào vì comment đó, kiểm tra trên run mẫu; test ràng buộc material của [role spec as data](14-role-spec-as-data.md) mục 4 qua; eval `comment` và `rework` không giảm |

Trước G18, câu trả lời của bước đi theo đường lưu hiện tại; từ PR 6.2, nó là `comment_answers` của `StepResult` và được lưu cùng change set trong một transaction. Tool đọc comment cần `AgentLoop` (5.1); role kiểu `single` nhận comment trong task brief và trả lời trong output có cấu trúc.

Luật comment trên version cũ (đã chốt, ngày 2026-12-21):

1. Comment giữ `item_id` và `version` lúc viết; không bước nào chuyển comment sang item khác.
2. Khi item có version mới cùng key (đổi trường lifecycle, restore), comment vẫn hiện trên item, kèm số version lúc viết.
3. Khi item bị thay bằng item mới qua `supersedes`, reader hiện comment trên item mới nhất của chuỗi `supersedes`, ghi rõ comment viết trên item cũ. Đoạn trích được tìm lại trong nội dung mới; không thấy thì comment được đánh dấu là đoạn trích không còn và giữ đoạn trích cũ.
4. Việc thay item không đổi trạng thái của comment. Comment đang mở vẫn mở tới khi người dùng giải quyết; nếu chính bước thay item là bước trả lời comment thì comment chuyển sang `addressed`.
5. Chỉ thị của một comment trên item đã bị thay đi tới bước ghi item mới nhất của chuỗi. Task brief đưa đoạn trích cũ và dấu đoạn trích không còn, để bước quyết định từ nội dung hiện tại nên đổi, từ chối hay hỏi.
6. Item bị xóa vẫn giữ comment của nó trong danh sách comment của project.

Thiết kế trong #132 viết trước #148 và còn câu cho sửa item tại review; phần đó không còn đúng, vì kết quả chỉ đổi qua input của người dùng.

## 8. Giai đoạn 5: agent loop và read tool

Thiết kế chi tiết ở [tools design](03-tools-design.md) mục 3 và 8, [target architecture](07-target-architecture.md) mục 7.

| PR | Nội dung | Đổi hành vi | Xong khi |
|---|---|---|---|
| 5.1 AgentLoop | `shared/agents/`: `Tool`, `ToolError`, `AgentLoop`, `LoopLimits`, `ModelClient`; `fake_llm` hỗ trợ kịch bản gọi tool | Không | Test unit: tool lỗi quay về model; giới hạn; cancel. Đã làm ([tools design](03-tools-design.md) mục 3), gồm cả việc chuyển vòng tìm của corpus builder sang loop này; kịch bản gọi tool nằm trong test của loop. Ngày 2026-12-28, `AgentLoop` chuyển sang `create_agent` của LangChain với middleware riêng, `Tool` thành `AgentTool` khai báo bằng decorator `read_tool`, `write_tool`, `ask_tool`, và việc giữ lời gọi cho lần chạy lại thành middleware `Replay` ([target architecture](07-target-architecture.md) mục 7) |
| 5.2 corpus builder dạng loop | Đã làm: definition v2 cho corpus builder chạy `tool_loop` với prompt version 5 và các tool `web_search`, `sources_select`, `step_submit`; `web_search` trả `hit_id` cho mỗi trang, `sources_select` giữ trang theo id thay cho chọn bằng URL | Có, nhỏ | `smoke`: số tài liệu được chọn không giảm |
| 5.2b assistant dạng loop | Đã làm: assistant chạy `AgentLoop` với read tool của nó và tool nộp `answer_submit`; prompt version 6 của assistance bỏ input `tools`; bỏ schema `AssistantStep` và lượt gọi xin lời riêng | Có, nhỏ | Test của assistant qua; snapshot request của assistant đổi trong cùng thay đổi |
| 5.3 read tool | Operation đọc của Artifacts (list, read, search, trace, coverage, read artifact) trong `features/artifacts/`, bản sync và async; read tool của assistant dùng chúng; `entries_read_artifact` (#137) | Có (#137) | Test của assistant qua; tool mới có test |
| 5.4 mô tả tool | Mô tả tool (`tools/<tool>.md`) và khai báo tool của role trong definition | Không | Test schema của definition. Đã làm; ngày 2026-12-28 bỏ version của mô tả tool, mỗi tool có một mô tả mà mọi role dùng chung ([tools design](03-tools-design.md) mục 7) |
| 5.5 note của loop | Câu model viết cạnh các call của một lượt thành note `doing`; mỗi call thành công thành note `tool` với subject của nó; bài nộp của loop chỉ còn finding | Có | Test của `Narration`, của note do tool ghi tạo và của finding khi nộp. Đã làm: mục `tools` của definition có tiêu đề và câu chữ cho mọi tool đọc và ghi, nên journal giữ note của chúng |

## 9. Giai đoạn 6: change set và role dạng loop

Thiết kế chi tiết ở [tools design](03-tools-design.md) mục 4 đến 6, [target architecture](07-target-architecture.md) mục 5 và 11.

| PR | Nội dung | Đổi hành vi | Xong khi |
|---|---|---|---|
| 6.1 ChangeSet | `domain/change_set.py`: `ChangeSet`, `EntryLookup`; dùng `validate_content`, `check_link`, `check_quote`, `has_cycle` | Không | Test unit, dùng lại `quote_cases.py`. Đã làm, gồm cả di chuyển item, viết lại item bằng item mới và luật chỉ đổi trường lifecycle tại chỗ; test ở `test_change_set.py`, `test_change_set_places.py` và `test_change_set_links.py`, file cuối dùng lại `quote_cases.py` |
| 6.2 đường lưu mới | Đường lưu mới: node trả `StepResult` có change set; `RunWalker` lưu change set cùng state trong một transaction; adapter `single` cho từng role đổi output thành change set. `ArtifactSink` chỉ còn phần đọc (role chỉ đọc thì không nhận interface có thao tác ghi) | Không | Test workflow qua không đổi; trace `save` có số item. Đã làm: lưu trong một transaction, trace `save`, node trao `StepResult` cho `RunWalker` ([target architecture](07-target-architecture.md) mục 12), `ArtifactSink` được thay bằng `EntryReader` và `StepChanges`, node chỉ đọc nhận `ReadingStep`. Chưa làm: adapter `single` đổi structured output thành change set; node vẫn gọi từng thao tác của `StepChanges` |
| 6.3 analyst dạng loop | Pilot: analyst dạng `loop` với tool của [tools design](03-tools-design.md) mục 6; xóa 5 hàm `_normalize_*` của analyst | Có | Eval `dev` và `rework` so với baseline; quyết định D-T1 |
| 6.4 engineer dạng loop | requirement_engineer dạng loop; xóa `_normalize_engineer_*` | Có | Như 6.3. Sau 8.2b: requirement engineer hỏi bằng `ask_user` trong loop và đọc sổ quyết định bằng `decisions_overview`, `decisions_read`; node `ask_spec` và `ask_analysis` đã bỏ, analyst ghi conflict mà người dùng phải chốt thành câu hỏi mở. `review_checkpoints` nhận thêm node của agent có `ask_user`; khi node không có trong danh sách, `ask_user` trả giá trị mặc định mà không dừng. Chưa chạy eval |
| 6.5 backlog dạng loop | backlog_manager dạng loop | Có | Như 6.3 |
| 6.6 validator dạng loop | validator dạng loop với `entries_coverage`; xóa `_fail_on_untestable`, `_normalized_check` | Có | Như 6.3. Đã làm: validator đọc spec và backlog bằng `entries_list`, `entries_trace`, `entries_coverage`, ghi issue bằng `change_add_validation_issue`; `step_submit` bị từ chối khi requirement không kiểm thử được chưa có issue, hoặc khi verdict `pass` có issue severity `high`. `_fail_on_untestable` và `_normalized_check` còn cho definition v1 |
| 6.7 miner dạng loop | stakeholder_miner dạng loop theo đoạn tài liệu với `sources_find_quote`; xóa `_salvage_observations`; dừng có thông báo khi không có statement (#129) | Có (#129) | Như 6.3; test của #129. Đã làm: mỗi tài liệu một loop, đọc từng trang bằng `sources_read`; observation có trích dẫn sai bị từ chối kèm câu gần nhất; run dừng có thông báo khi không tài liệu nào có observation, test ở `test_research_gates_fail_the_run_at_the_lying_node`. `_salvage_observations` còn cho definition v1 |
| 6.8 persona generator dạng loop | persona_generator dạng loop | Có | Như 6.3. Đã làm: observation đọc bằng `entries_list` thay vì nằm trong prompt; model chỉ ghi key trong `grounded_in`, code điền `evidence` từ observation đã lưu |

Nếu pilot 6.3 không đạt ngưỡng (D-E1), nhóm dừng ở 6.2. Đường lưu mới và adapter `single` vẫn có giá trị (role không ghi DB, lỗi được trace), và các role giữ kiểu `single` với phản hồi lỗi parse của 3.4.

Trong cùng giai đoạn này, `dict[str, Any]` của output LLM được thay bằng model có kiểu ([foundations](15-foundations.md) mục 4.4).

## 10. Giai đoạn 7: workflow điều khiển bằng definition

Theo đúng thứ tự 5 bước của `../definition-driven-graph.md` mục 4: schema và definition mới có `condition` và `limit`; `next_node` và danh mục điều kiện; chuyển builder; thực thi giới hạn (vòng analyst về phỏng vấn, #130); xóa `routing.py`. Ngoài năm bước đó, giai đoạn này còn gồm:

- Chỉ thị `rework` của analyst có `addressed_to`; orchestrator chỉ mở lại phỏng vấn với các persona này (#130).
- Role spec là data (`14-role-spec-as-data.md`): PR 7.a đến 7.e, đưa material, giới hạn, ký ức và ràng buộc của report vào definition.
- Tóm tắt phỏng vấn đã chuyển sang PR 4.9 (`13-agent-memory.md`).
- Trước khi làm, nhóm đo lại trên `main`, vì tài liệu đó đo trên `feat/epic-kind` với `definition.v3.json`.

Trong cùng giai đoạn này, `ItemKind`, `RoleName`, `LinkType`, `NodeName` trở thành `NewType` do catalog của definition tạo ([foundations](15-foundations.md) mục 4.4).

## 11. Giai đoạn 8: module, execution và worker

Theo `../target-design.md` mục 8, bước 3 đến 8:

| Bước | Nội dung | Ghi chú với harness |
|---|---|---|
| 8.1 khung module | Khung `domain`, `application`, `infrastructure` cho từng module, từ module không import module nào. Mã lỗi mang nghĩa nghiệp vụ chuyển từ `shared/types/errors.py` về module sở hữu nó ([error codes](18-error-codes.md) mục 3.5) | `ChangeSet` chuyển vào `modules/artifacts/domain` |
| 8.2 tách executor | Tách `executor.py` thành Runs và Execution: `RunExecution`, `StepExecution`, `GraphWalker`, `StepGuard`. `StepExecution` tạo một change set riêng cho mỗi bước và gọi role, nhận `StepResult` làm giá trị trả về; bỏ `RunContext.changes` và `RunContext.keep_result`, hiện các bước của một lần đi qua run dùng chung một change set và `StepExecution` làm rỗng nó sau mỗi bước. Test in-memory cần một `EntryLookup` in-memory biết lưu change set của bước trước | `StepExecution` đã có hình dạng từ 6.2; chỉ dời và đổi tên. Đã làm phần dời: `executor.py` tách thành `RunExecution`, `StepExecution`, `GraphWalker`, các guard (`CancelGuard`, `MessageGuard`, `StepLimitGuard`), `StartingState` và `RunCallHooks`; `RunWalk` giữ các row và chi phí của một lần walk cho tới khi có `DatabaseStateStore`. Đã làm change set riêng cho mỗi bước: `RunContext.changes` đổi thành `RunContext.open_changes`, bước mở change set của mình khi bắt đầu, nộp nó cùng `StepResult`, và `StepExecution` lưu nó khi bước thành công hoặc bỏ đi khi bước lỗi; phần walk làm ngoài bước, như duyệt artifact ở review, cũng mở change set riêng. `RunContext.keep_result` giữ lại: LangGraph chỉ nhận state update từ node, nên phần còn lại của `StepResult` (change set, report, note, recap, summary) đi ra qua context. Test in-memory giữ một change set cho cả run, vì không có gì được lưu |
| 8.2a commit idempotent | Commit idempotent của bước: khóa (`run_id`, `step_seq`), `run_steps` lưu `state_update`; chạy lại một node đã `succeeded` trả kết quả đã lưu (`07-target-architecture.md` mục 6.1) | Làm trước khi bật checkpointer; test dừng ở ba điểm của mục 6.1. Đã làm: state có kênh `step_seq`, adapter của graph trong Execution tăng nó sau mỗi node; `run_steps` có cột `step_seq` và `state_update_json`, cùng unique index trên (`run_id`, `step_seq`) cho các bước `succeeded`; `StepExecution.begin` tìm bước đã thành công theo khóa và đưa update đã lưu qua phần tử `StepBoundary`, nên node không chạy lại và không ghi gì thêm. Test hiện kiểm tra adapter, store và index; test dừng ở ba điểm cần checkpointer nên nằm ở 8.2b |
| 8.2b checkpointer | Interface `WorkflowWalker`, `CheckpointStore` và implementation LangGraph ([target architecture](07-target-architecture.md) mục 6.1); bật checkpointer (`SqliteSaver`, sau đó `PostgresSaver`) cho state điều khiển; review bằng `interrupt()` và `Command(resume=...)`; retry chép checkpoint sang thread mới; bỏ `_resumed_state`, `_retried_state`, `start_at` và cột `state_json`, thêm `checkpoint_id` | Test pause, resume, retry, hủy hiện có phải qua không đổi; `runtime.md` cập nhật phần chạy tiếp của chế độ `background`. Đã làm: mỗi lần đi graph stream trong thread `run_id` với durability `sync`; saver theo database của ứng dụng (`PostgresSaver` trên Postgres, `SqliteSaver` trong file `<tên>.checkpoints.db` bên cạnh file SQLite, `InMemorySaver` cho database in-memory), `CHECKPOINT_BACKEND` ghi đè. Adapter của node ghi bước (qua `StepBoundary.record`) trước khi LangGraph ghi checkpoint, nên ba điểm dừng của mục 6.1 có test. Chạy tiếp sau khi process dừng đi từ checkpoint mới nhất. Review dừng bằng `interrupt()` bên trong node: bước review chuyển sang trạng thái `waiting`, run chuyển sang `interrupted`; resume gửi `Command(resume=<id của quyết định>)`, node chạy lại, đọc quyết định qua port `UserDecisions` của Workflow rồi tự áp quyết định vào state (outcome, feedback, duyệt artifact, directive làm lại). Hủy run khi một bước đang `waiting` kết thúc bước đó là `failed`. Retry chép checkpoint trước bước sang thread của run mới bằng `update_state`, ghi như thể node đứng trước bước đó vừa chạy, nên graph chạy lại đúng bước đó; state không còn `start_at`, edge `__start__` của version 1 dùng điều kiện `first_run`. Mỗi bước ghi `checkpoint_id` của state mà graph lưu sau nó; `GET /runs/{run_id}/state` và `GET /runs/{run_id}/steps/{step_id}/state` đọc checkpoint đó qua port `KeptRunStates` của Runs; cột `state_json` đã bỏ. `CheckpointStore` có `latest`, `get`, `history`, `fork`. Có test state cũ (còn trường đã bỏ, thiếu trường mới) vẫn đọc được. Port `WorkflowWalker` (`start`, `resume`, `continue_after_stop`) ở `application` của Execution trả về các event `NodeStarting`, `StateKept`, `UserAsked`; `GraphWalker`, `LangGraphCheckpointStore` và `CheckpointSaverFactory` ở `infrastructure`; `InMemoryCheckpointStore` và `FakeWorkflowWalker` ở `tests/support`, với contract test chạy chung cho hai store. `Checkpoint` có id, state, các node chạy kế và thời điểm lưu; `history` theo thứ tự thời điểm, mới nhất trước. `FakeScriptedWalkGraphs` thay `WalkGraphs` của app trong test qua API, nên vòng đời của run (dừng chờ người dùng, trả lời, hủy, giới hạn bước, retry) có test không cần LangGraph. Các điểm khác bản phác thảo đầu (không có `deliver_messages`, các module LangGraph thêm trong `infrastructure/walk`, `history` trả `Checkpoint`, chữ ký của `fork`) đã ghi vào mục 6.1 của target architecture cùng lý do |
| 8.2c node safe_point | Node `safe_point` dựng từ definition thay cho việc dừng stream rồi chạy lại từ `intent_router` | Sau giai đoạn 7. Đã làm: blueprint thêm một node `safe_point` (không phải bước của run, không vào `trail`) sau mọi node có edge; node đi tiếp theo edge của node vừa chạy (`trail[-1]`), hoặc sang `intent_router` khi state có `waiting_messages`. `MessageGuard` và `Verdict.REDIRECT` đã bỏ. Khác với thiết kế: id của message đang chờ vào state qua update của chính node `safe_point`, node đọc chúng qua `RunContext.waiting_message_ids`, không qua `update_state` từ bên ngoài, vì `update_state` không chạy được giữa hai node của một stream đang chạy; một graph chỉ có một node `safe_point` dùng chung |
| 8.3 tách nodes.py | `nodes.py` tách theo role, theo bảng hàm ở `../target-design.md` mục 7.1. Role trả report và note trong `StepResult` thay vì ghi vào `StepContext`, để `StepContext` chỉ còn dữ liệu đọc và change set | Sau giai đoạn 6, node đã nhỏ lại vì phần sửa output và ghi DB đã đi. Ngoại lệ ở đoạn dưới bảng. Đã làm phần dời: `nodes.py` tách thành `nodes/<role>.py` và các file dùng chung (`model_calls`, `asking`, `links`, `interviews`, `interview_coverage`), không đổi hành vi. Chưa làm: role trả report và note trong `StepResult`, và các hàm đi tới đích ở bảng mục 7.1 |
| 8.4 worker | Nhiều worker trên Postgres (#143, [target design](../target-design.md) mục 5, [kế hoạch worker](../scale-worker-plan.md)). Đã làm trước 8.2a và 8.2b | Run tự chạy tiếp nhờ hoàn tác bước bị mất rồi chạy lại từ state đã lưu, nên không cần checkpointer. Khi 8.2a và 8.2b xong, phần hoàn tác trong `features/runs/recovery.py` được xem lại |
| 8.5 eval trên execution | Evaluation harness dùng `RunExecution` với adapter in-memory; bỏ SQLite tạm của 2.1 | Trace JSONL không đổi định dạng |

Ngoại lệ của 8.3: các hàm thuần của `nodes.py` mà giai đoạn 6 không xóa (hàng `workflow/context/` ở `../target-design.md` mục 7.1) và phần tính toán của `traceability.py` được chuyển trước giai đoạn 8, mỗi nhóm một PR chỉ chuyển code. Lý do là `nodes.py` đang ở đúng giới hạn số dòng của test kiến trúc, nên mỗi thay đổi thêm dòng đều phải bớt dòng ở chỗ khác trong cùng PR. Các hàm sửa output và ghi DB không chuyển sớm, vì giai đoạn 6 sẽ thay chúng.

Trong cùng giai đoạn này, id trở thành `NewType` ở chữ ký của service và domain; enum trạng thái chuyển vào `domain` của module sở hữu ([foundations](15-foundations.md) mục 4.4).

## 12. Issue theo giai đoạn

| Issue | Giai đoạn | PR |
|---|---|---|
| #126 cache với Anthropic | 3 | 3.5 |
| #129 fallback thay bằng chứng | 5, 6 | 5.2, 6.7 |
| #130 vòng về phỏng vấn | 4, 7 | 4.1 (`addressed_to`), giai đoạn 7 |
| #131 persistence tự viết | 8 | ghi quyết định A3 (S4) vào issue; đóng khi xong PR 8.2b |
| #132 ghi và đọc comment | bất kỳ sau 0 | CM.1, CM.2, CM.3 (mục 7A) |
| #133 agent xử lý comment | sau 4 | CM.4, CM.5 (mục 7A) |
| #134 yêu cầu của người dùng được ghi là requested | sau 4 | dùng `Directive` với `source` và `origin` của item; chờ chốt câu hỏi mở của issue |
| Điều ghi rõ trong ý tưởng bị mất (chưa có issue) | cùng PR với #134 | Requirement được phép lấy ý tưởng làm nguồn, với trích dẫn từ ý tưởng; không cần persona xác nhận. Khi persona phản đối, hệ thống ghi một conflict. Đo bằng các kỳ vọng của case trong `research/evals/` |
| #136 feedback cũ được dùng thay cho chỉ thị mới | 4 | 4.1 |
| #137 assistant đọc nội dung artifact | 5 | 5.3 |
| #139 persona cũ sau review | 4 | 4.2 |
| #143 run trên thread của API | 8 | 8.4 |
| #127 validator theo ISO 29148 và INVEST | sau 6.6 | prompt và rubric mới, đo bằng eval |
| #144 coverage của backend test | bất kỳ | không phụ thuộc |

Các issue chức năng khác (#124, #135, #138, #140, #141, #142, #145 đến #149) không phụ thuộc harness; nên làm sau giai đoạn 1 để có trace khi kiểm tra.

## 13. Tách PR #122 và #123

### 13.1 Hiện trạng

- PR #122 (`feat/re-open-points-decided`): 12 commit, 169 file, +25.982/-3.140 dòng, gồm cả frontend. `nodes.py` tăng 5.451 dòng (lên 8.407 dòng). Thêm 8 module mới trong `agents/requirements_engineering/` (`decided.py`, `hand.py`, `ledger.py`, `points.py`, `rounds.py`, `scale.py`, `validation.py`, `withdrawal.py`), definition v3, prompt mới cho 7 role, 3 migration.
- PR #123 (`fix/re-live-run-defects`): nằm trên PR #122, 36 file, +2.301/-665 dòng, chỉ backend và tài liệu.
- Lý do chưa merge được: một PR gồm nhiều thay đổi hành vi không tách được để đo; frontend lẫn với backend; chính sách của workflow viết thành hằng số trong code của agent thay vì dữ liệu của definition, ví dụ `AFTER_INTERVIEW_STEPS = 14`, `SPEC_REPAIR_STEPS = 6`, `OPEN_ISSUE_STEPS = 10`, `MAX_FIX_ROUNDS = 2`, `MAX_REWORK_QUESTIONS = 6`, `BIG_REWORK_SHARE = 0.2`; 73 dòng thêm mới chứa tên role dạng chuỗi (`"validator"`, `"analyst"`, ...) mà definition đã là nguồn.
- Phần giá trị nhất của hai PR là 243 case test viết từ lỗi của run thật (`10-test-audit.md` mục 6).
- Ngày 2026-12-11, cả hai PR đã merge `main` vào branch của mình. PR #151 (đã merge vào `main`) làm một phần việc của PR #122: bỏ quote, link không hợp lệ thay vì làm hỏng step; retry giữ settings của run gốc; tag `limit_reached` rỗng không còn bị đọc là đã hết lượt.
- Ngày 2026-12-17, các lỗi ở T1 được kiểm tra trên `origin/main` (`d0c526f83`) bằng hai cách: chạy test của PR trên một bản sao của `main`, hoặc đọc code ở chỗ PR sửa. Cột "Nguồn" của T1 ghi cách kiểm tra từng lỗi.
- Cùng ngày, T1 được sửa trên branch `fix/backend/run-defects` (chưa merge), mỗi lỗi một commit, test đỏ trước khi sửa. Trong lúc sửa, nhóm tìm thêm hai nguyên nhân mà PR không có: trong run đầu tiên, `first_run` giữ giá trị đúng suốt run nên message gửi giữa run không thành directive (thuộc (d)); `SqlArtifactSink.add_link` không ghi `created_by_step_id`, nên retry và restart không bỏ link của step bị lấy lại (commit riêng, đi cùng (h)).

### 13.2 Nguyên tắc tách

1. Mỗi PR nhỏ cắt từ `main`, lấy code bằng cách viết lại hoặc `git checkout <commit> -- <file>` cho file độc lập, không cherry-pick commit lớn.
2. Test của PR gốc vào trước, chạy với `--runxfail`, giữ case đỏ đúng lý do (`09-test-strategy.md` mục 8).
3. Hằng số chính sách của workflow chuyển vào definition (giai đoạn 7) hoặc settings; không thêm vào `nodes.py`.
4. Phần sửa `nodes.py` chờ target design của giai đoạn tương ứng; không thêm logic vào `nodes.py` trong khi đang tách nó.
5. Frontend tách sang PR frontend riêng (các điểm còn mở của phần này được ghi trong mô tả của PR đó).

### 13.3 Các PR nhỏ đề xuất

| PR | Nội dung | Nguồn | Test lấy từ PR gốc | Giai đoạn | Ghi chú |
|---|---|---|---|---|---|
| T1 các lỗi còn trên `main` | Một PR, mỗi lỗi một commit: (a) `transcript_lines` sort key message theo chuỗi (`#10` trước `#2`) rồi đánh số lại từ 1, nên với 12 message dòng `PER-001#2` mang lời của message 10 và quote của analyst kiểm tra vào sai message; (b) `answers` của một decision được lưu và trả về đúng như client gửi, thiếu `choice_keys`, `text` hoặc `number`; (c) ghi lại item với nội dung không đổi vẫn tăng version, thêm revision và bump artifact; (d) input của người dùng bị mất ở bốn chỗ: `_directive_for` trả feedback của review cũ trước directive mới, chỉ đọc directive cuối, run tiếp theo chỉ đọc message đầu tiên (`.limit(1)`), retry một bước `intent_router` giữa run không còn message để đọc; (e) analyst chạy lại sau review không đọc câu trả lời ở `ask_analysis`; (f) agent ghi được vòng link; (g) idempotency key dùng lại với body khác vẫn trả response đầu; (h) restart không lấy lại những gì step đang chạy đã ghi | (a) chạy hàm trên `main`; (b) đọc `runs/service.py` và schema zod của frontend, sửa ở PR #123 commit `628daf3af`; (c), (d), (e) đọc code; (f), (g), (h) test của PR đỏ trên `main`; commit `04eda5bea`, `c3c1305a0`, migration `d7f1b3c5e924` | (a) case mới; (b) case mới, kiểm tra cả request và response; (c) `test_the_same_words_written_again_are_no_new_version`; (d) 4 case của `test_user_input_takes_effect.py` (case của validator thuộc T9); (e) `test_a_new_analysis_reads_what_the_user_answered_about_it`; (f) case `pending` có sẵn `test_an_agent_cannot_close_a_loop_of_an_acyclic_link_type`; (g) `test_a_key_sent_again_with_another_body_is_refused`, kiểm tra cả việc gửi lại cùng body; (h) `test_a_step_lost_at_a_restart_leaves_none_of_its_writes` | bất kỳ | (b) đặt kiểu cho answer ở cả input và output thay vì chỉ chuẩn hóa output như PR; (f) gọi `has_cycle` trong `SqlArtifactSink.add_link` như `editing.py`; (g) viết lại migration với `down_revision` là head hiện tại của `main`; (d) và (e) chỉ sửa nguyên nhân, mô hình `TaskBrief` vẫn ở T9 |
| T2 research không hỏng run | Research không làm hỏng run khi request lỗi (`OSError`, `HTTPException`) | commit `da3a1f692`, `tools/research.py` | test của commit này trong `test_research_tool.py` | bất kỳ | Độc lập với `nodes.py` |
| T3 model Claude 5.5 | Model Claude 5.5 trong `config/models.yaml`; `ANTHROPIC_WORKSPACE_ID`; không gửi temperature; `max_tokens` từ setting | commit `c37861cc5`, `modules/model_access/factory.py`, `.env.example` | test của `test_llm_factory.py` trên branch PR | 3 (cùng model gateway) | Streaming đặt chung với giai đoạn 1 để span ghi được token |
| T4 dừng câu trả lời lặp | Dừng câu trả lời lặp khi đang stream | `test_runaway_reply.py`, phần tương ứng của `modules/model_access/usage.py` | 5 case của `test_runaway_reply.py` | 3 | Đặt trong model gateway (decorator), không trong node |
| T5 trạng thái validation | Trạng thái validation của run (run `succeeded` nhưng validation thất bại) | commit `04eda5bea`, migration `c5e9a1d3f720`, `features/runs/models.py`, `schemas.py` | `test_a_run_says_whether_its_document_passed_the_validation` | bất kỳ | Tính năng, không phải lỗi: `main` đã kết thúc run `succeeded` khi hết vòng sửa và report vẫn liệt kê vấn đề còn lại (FR `revision`); cần thêm vào `API.md` và `DATA_SHAPE.md` |
| T6 step thất bại không để lại gì | Step thất bại không để lại item và link; khôi phục mang theo link | commit `41636b695`, `c3c1305a0`, `features/runs/restore.py`, `executor.py` | `test_the_links_a_failed_step_wrote_go_with_its_items`, `test_a_link_a_later_step_removed_comes_back_with_the_documents` | 6 hoặc 8 | Case đầu đã đạt trên `main`, giữ làm regression test; phần restart chuyển sang T1 (h). Trong target design, change set lưu trong một transaction nên phần còn lại tự đạt; lấy test trước, code theo giai đoạn 6. Đã đạt với change set: `test_a_step_that_fails_midway_leaves_none_of_its_writes` |
| T8 review rỗng không dừng run | Một review không có gì để xem thì không dừng run; message đến lúc chờ được giao sau câu trả lời | `test_run_machinery.py` | `test_a_review_of_a_document_that_does_not_exist_does_not_pause`, `test_a_message_sent_while_the_run_waits_is_delivered_after_the_answer` | 4 | |
| T9 input tới đúng bước | Input của người dùng tới đúng bước | commit `95ee15575`, `c83c3017f` | case của `test_request_ledger.py`, `test_step_requests.py` theo `10-test-audit.md` mục 6.1 | 4 (PR 4.1) | Các nguyên nhân cụ thể đã sửa ở T1 (d), (e); T9 là mô hình `TaskBrief` và `consumed_by_step_id`, không phải code của PR. Validator chưa đọc quyết định nào của người dùng (run Q8 của PR) cũng thuộc T9 |
| T10 trace theo item thay thế | Trace theo item thay thế; answer được tính là nguồn | commit `b6d779fb8`, `features/artifacts/traceability.py` | 8 case của `test_trace_bookkeeping.py` | 6 | |
| T11 bỏ fallback của research | Bỏ fallback của research sang trang không được chọn | commit `f12984798` | case liên quan của commit | 5, 6 (#129) | Trùng với case đã xóa ở `10-test-audit.md` mục 3.4 |
| T12 epic | Epic là kind riêng, story thuộc epic qua `parent_item_id` | commit `633136fe0`, definition v3 | case của `test_backlog_epics.py` theo `10-test-audit.md` mục 6.1 | 7 (definition) | Branch `feat/epic-kind` đã làm phần frontend. Report chỉ yêu cầu "epics and user stories" (FR `backlog`), không quy định cơ chế; `parent_item_id` hay một loại link cần so sánh trước khi chọn |
| T13 checklist của validator | Checklist cố định của validator; check do code làm; issue chưa giải quyết mang sang vòng sau | commit `c3c1305a0`, `validation.py` | case của `test_validation_rules.py` theo `10-test-audit.md` mục 6.1 | sau 6 (#127) | Danh sách check đặt trong definition, không trong code |
| T14 open point | Open point theo `11-open-points-review.md` mục 4 và 5: trạng thái là trường lifecycle của issue, `pass_condition` chỉ cho validator, vòng sửa theo T1 | Không lấy code, chỉ lấy case | Case "lấy" và "sửa" của `10-test-audit.md` mục 6.1 trong 6 file của nhóm open point | 7 (definition), sau T13 | Phần tuyệt đối không lấy ở `10-test-audit.md` mục 6.2 |

T7 (chặn vòng link) đã gộp vào T1 (f); mã T7 không dùng lại.

### 13.4 Phần chờ quyết định hoặc không lấy

| Phần | Lý do | Việc cần làm |
|---|---|---|
| Code của open point, pass condition, review round (`points.py`, `rounds.py`, `decided.py`) | Mô hình đã chốt khác PR (`11-open-points-review.md` mục 4) | Không lấy code; case lấy theo T14; danh sách tuyệt đối không lấy ở `10-test-audit.md` mục 6.2 |
| Giữ thay đổi tay của người dùng (`hand.py`, 11 case) | Dựa trên sửa trực tiếp, trái #148 | Đổi thành "thay đổi do input của người dùng được giữ" sau khi #148 xong |
| Rút requirement (`withdrawal.py`, 7 case) | Report chương 5: agent không xóa entry | Mô hình bằng trường lifecycle hoặc `supersedes` (`10-test-audit.md` mục 7, M3) |
| Bỏ quote và link sai rồi báo, thay vì làm hỏng bước (commit `41636b695`) | Theo target design (A2), hệ thống trả lỗi cho model để sửa | PR #151 đã đưa cách "bỏ và báo" vào `main`; giai đoạn 6 thay bằng lỗi trả về model |
| Ghi requirement lần hai trong một bước không làm hỏng run | Hệ quả của việc agent cập nhật item tại chỗ, trái report chương 5 (M2) | Đã giải quyết: agent viết lại item bằng item mới và `supersedes` trong change set |
| Kích thước research do người dùng đặt (`scale.py`, 12 case) | Report không có yêu cầu | Đề xuất thành FR mới nếu nhóm muốn |
| Prompt v3, v4, v5 của 7 role | Đổi nhiều biến cùng lúc | Mỗi role một PR có bảng eval (giai đoạn 2 trước) |

## 14. Rủi ro

| Rủi ro | Dấu hiệu | Giảm thiểu |
|---|---|---|
| Loop tốn hơn một lần gọi | chi phí mỗi bước của eval tăng quá ngưỡng | pilot một role; giới hạn lượt; dừng ở 6.2 nếu không đạt |
| Model của nhóm gọi tool kém | tỷ lệ tool call lỗi tham số cao | thử trước ở 5.1 với model thật (D-T4); chọn model khác cho role loop |
| Ghi span làm chậm SQLite | TR-8 không đạt | gom span theo lượt; ưu tiên Postgres ở 8.4 |
| Trace lớn | volume của MLflow tăng nhanh | Đặt `TRACE_PAYLOADS=truncated`; xóa volume khi không cần trace cũ |
| Đổi nhiều biến cùng lúc | không giải thích được metric | quy trình [evaluation loop](06-evaluation-loop.md) mục 5; PR đổi hành vi đứng riêng |
| Xung đột với việc tách file lớn | merge conflict ở `nodes.py`, `executor.py` | nguyên tắc 3: dời file ở giai đoạn 8, sau khi phần lớn logic đã rời các file này |
| Chi phí eval | vượt ngân sách của nhóm | `smoke` thường xuyên, `dev` khi sẵn sàng merge; `max_total_cost_usd` |

## 15. Checklist cho mỗi PR

- [ ] PR làm một việc; tiêu đề theo conventional commit.
- [ ] Test của target behavior có trước code, trong commit riêng; case pending đã qua được xóa `pending`.
- [ ] Lint và format các file đã đổi; test của các folder bị thay đổi; `uv run lint-imports`; mypy khi đổi kiểu.
- [ ] PR đổi hành vi của agent: bảng so sánh `smoke` (và `dev` nếu sẵn sàng merge) với baseline, đường dẫn thư mục experiment.
- [ ] PR thay một cơ chế: cơ chế cũ bị xóa, hoặc có PR kế tiếp ghi rõ.
- [ ] Tài liệu bị ảnh hưởng (`02-current-state-gap.md`, `../README.md`, `../../DATA_SHAPE.md`, `../../API.md`) được cập nhật.
- [ ] Comment trong code không chứa mã yêu cầu hay đường dẫn tài liệu.
- [ ] Module bị thay đổi không thêm `Any`, `cast`, `type: ignore` hay field `str` cho tập đóng; dấu `older than the rule` của dòng đã sửa được gỡ, con số trong `LOOSE_TYPES` và `BARE_STR_FIELDS` được hạ ([foundations](15-foundations.md) mục 4.4).
