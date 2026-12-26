# 18. Bảng mã lỗi chung

- **Loại tài liệu:** thiết kế, đề xuất.
- **Nội dung:** một registry mã lỗi cho HTTP, run, bước, tool và lời gọi model, thay cho các bảng đang lệch nhau.
- **Ngày:** 2026-12-15; bổ sung 2026-12-17 (helper theo mã, URI theo mã, tên luật, một chỗ render).

## Mục lục

- [1. Hiện trạng](#1-hiện-trạng)
- [2. Nguyên tắc](#2-nguyên-tắc)
- [3. Registry](#3-registry)
  - [3.1 Helper theo mã](#31-helper-theo-mã)
  - [3.2 URI theo mã](#32-uri-theo-mã)
  - [3.3 Tên luật của `Violation`](#33-tên-luật-của-violation)
  - [3.4 Một chỗ render](#34-một-chỗ-render)
  - [3.5 Nơi khai báo mã](#35-nơi-khai-báo-mã)
- [4. Bảng mã](#4-bảng-mã)
- [5. Lỗi trả cho model qua tool](#5-lỗi-trả-cho-model-qua-tool)
- [6. Phân loại lỗi của lời gọi model](#6-phân-loại-lỗi-của-lời-gọi-model)
- [7. Kiểm thử](#7-kiểm-thử)
- [8. Kế hoạch](#8-kế-hoạch)

## 1. Hiện trạng

Bảng này ghi hiện trạng ngày 2026-12-15, trước khi có registry. Phần đã làm được đánh dấu ở mục 8.

| Chỗ | Mã | Lệch |
|---|---|---|
| `API.md` mục Errors, bảng HTTP | 15 mã | Thiếu `conflict` mà code trả khi link đã có |
| `API.md`, bảng `run.error.code` | `node_failed`, `provider_error`, `step_limit_exceeded`, `cost_limit_exceeded`, `budget_exceeded`, `timeout`, `server_restarted` | Thiếu `item_conflict`, `assistant_failed` |
| `runtime.md` mục Failures | Như trên, có `item_conflict`, không có `node_failed` | Thiếu `node_failed`, `assistant_failed` |
| Code | `runs.error_code` là chuỗi tự do; `RunLimitError("timeout")`, `"assistant_failed"` trong `features/assistant/recorder.py`, mặc định `"node_failed"` trong `executor.py` | Không có danh sách duy nhất; mã mới thêm được mà không ai biết |
| Lỗi của tool trả cho model | Chuỗi tự do theo từng tool | Không có mã |
| Chỗ tạo lỗi HTTP | 81 lời gọi `ApiError(status, code, title, ...)` trong 20 file; mỗi lời gọi viết lại cả status, mã và title, ví dụ `ApiError(404, "not_found", "Not found", ...)` lặp 41 lần | Status và title của một mã có thể lệch giữa các chỗ |
| Field problem | 37 dict `{"field": ..., "message": ...}` viết tay | Không có kiểu |
| Tầng của lỗi | Service của feature raise `ApiError` của tầng `api`; contract layers phải liệt kê các import `features.* -> api.errors` làm ngoại lệ | Service biết HTTP |
| `type` của Problem Details | Luôn là `about:blank` | Client không phân biệt được loại lỗi qua `type` |
| `internal_error` (500) | Có trong `API.md` và client | Không handler nào tạo ra; lỗi không bắt được trả về dạng mặc định của framework |
| `idempotency_conflict` | `API.md` ghi `409`; client có mã này | Code trả `422 validation_failed` khi key dùng lại với body khác |
| Tên luật của `Violation` | 17 chuỗi tự do như `"no cycle"`, `"tree"`, `"quote"`; `"no cycle"` viết ở hai chỗ | Test và `errors[].field` so theo chuỗi |

## 2. Nguyên tắc

- Mỗi mã có một định nghĩa duy nhất trong code; tài liệu sinh từ đó hoặc được test so với nó.
- Mã là `snake_case`, ổn định; client xử lý theo mã, không theo message.
- Mỗi mã khai báo: tầng xuất hiện, có thử lại được không, key của message cho người dùng. HTTP status của mã ở tầng HTTP do tầng `api` khai báo.
- Message cho người dùng nằm trong bảng message, không trong code.
- Exception mang mã; ánh xạ sang HTTP hay sang `run.error` ở một chỗ (exception handler, `StepGuard`).
- Chỗ tạo lỗi chỉ ghi mã và phần riêng của lần lỗi đó (`detail`, field problem); title lấy từ registry, status và URI do tầng `api` gán khi trả response.
- Service raise lỗi theo mã, không raise lỗi của tầng HTTP.

## 3. Registry

```python
class ErrorCode(StrEnum):
    NOT_FOUND = "not_found"
    VERSION_CONFLICT = "version_conflict"
    ...

@dataclass(frozen=True)
class ErrorSpec:
    layers: frozenset[Layer]          # run, step; rỗng với mã chỉ request gặp
    title: str

ERRORS: Mapping[ErrorCode, ErrorSpec]

class FieldProblem(TypedDict):
    field: str
    message: str

class AppError(Exception):
    code: ErrorCode
    detail: str | None
    errors: list[FieldProblem]
```

Đặt ở `shared/types/errors.py`: `shared/types` không import gì ngoài chính nó, và mọi package được import nó ([target design](../target-design.md) mục 1), nên `domain` dùng được. `DomainError` thành lớp con của `AppError`: `IntegrityError` mang `validation_failed` và một field problem cho mỗi vi phạm, `NotNumberedError` mang `invalid_state`. `ApiError` bị bỏ; chỗ đang raise `ApiError` raise `AppError`. `runs.error_code` đọc và ghi qua `ErrorCode`; giá trị lạ khi đọc dữ liệu cũ được giữ nguyên dạng chuỗi và báo trong log.

HTTP status của mỗi mã nằm ở `api/error_statuses.py` (`HTTP_STATUSES: Mapping[ErrorCode, HTTPStatus]`), không nằm trong `ErrorSpec`: `domain` và `application` import registry nhưng không biết đến HTTP. Chỉ tầng `api` đọc bảng này, khi trả Problem Details và khi liệt kê response lỗi trong OpenAPI.

`FieldProblem` là `TypedDict` vì body của response là đúng dict đó; các hàm kiểm tra field hiện trả `list[FieldProblem]` mà không phải đổi kiểu.

`retryable` và `message_key` được thêm vào `ErrorSpec` cùng lúc với nơi đầu tiên đọc chúng: phân loại lỗi của lời gọi model (mục 6, G10) và bảng message cho người dùng. Cột "Thử lại" của mục 4 là đặc tả cho lúc đó.

### 3.1 Helper theo mã

Mỗi mã được tạo ở từ hai chỗ trở lên có một hàm tạo lỗi riêng, mang tên của mã; chỗ gọi chỉ ghi phần riêng của lần lỗi:

```python
def not_found(detail: str) -> AppError: ...
def validation_failed(detail: str | None = None, errors: Sequence[FieldProblem] = ()) -> AppError: ...
def fields_invalid(problems: Sequence[FieldProblem]) -> AppError: ...   # validation_failed của các field
def field_invalid(*, field: str, message: str) -> AppError: ...         # validation_failed của một field
def invalid_state(detail: str) -> AppError: ...
def invalid_request(detail: str) -> AppError: ...
def version_conflict(detail: str) -> AppError: ...
def forbidden(detail: str) -> AppError: ...
def unauthenticated() -> AppError: ...
def run_already_active(detail: str) -> AppError: ...
def idempotency_conflict(detail: str) -> AppError: ...   # kèm field problem ở Idempotency-Key
```

Mã chỉ được tạo ở một chỗ dùng thẳng `AppError(ErrorCode.X, detail)`; khi có chỗ thứ hai thì thêm helper. Helper nằm cạnh registry, trong `shared/types/errors.py`.

`detail` và message của field problem là chữ cho người dùng, nên không viết tại chỗ raise: mỗi feature có `messages.py` chứa các câu đó dưới dạng hằng (`ITEM_NOT_FOUND = "The item does not exist."`), tầng `api` có `api/messages.py`. Câu có giá trị lúc chạy gán vào biến `msg` trước khi raise. Nơi dùng import cả module và viết `messages.ITEM_NOT_FOUND` thay vì import từng hằng, để danh sách import không dài theo số message được dùng. Cách này cũng đáp ứng luật `EM101`, `TRY003` của Ruff mà không cần ngoại lệ. Bảng message có `message_key` và bản dịch (mục 2) thay các hằng này khi làm.

### 3.2 URI theo mã

`type` của Problem Details (RFC 9457 mục 3.1.1) là URI của loại lỗi, mỗi mã một URI: `<base><code>`, ví dụ `https://docs.example/problems/not_found`. `base` là setting `PROBLEM_TYPE_BASE_URL` vì nó khác theo môi trường triển khai. Khi setting để trống, `type` là `about:blank` như hiện tại; RFC 9457 mục 4.2.1 cho phép giá trị này, và client vẫn phân biệt lỗi bằng `code`.

- URI là absolute: RFC 9457 khuyên không dùng relative URI vì client xử lý không đồng nhất.
- URI là định danh ổn định; client không tự động gọi tới URI đó (RFC 9457 mục 3.1.1). Trang mô tả tại URI là tùy chọn; nếu có, nội dung lấy từ registry.
- Draft Idempotency-Key của IETF dùng URI loại lỗi để client phân biệt các lỗi cùng status, ví dụ `422` của key dùng lại với body khác so với `422` của field sai.

### 3.3 Tên luật của `Violation`

`RuleName(StrEnum)` trong `modules/artifacts/domain/errors.py` liệt kê tên luật (`no cycle`, `tree`, `quote`, `link type`, ...). `Violation` nhận `RuleName`; giá trị chuỗi giữ nguyên nên `errors[].field` (khi vi phạm không có path) và test hiện có không đổi.

### 3.4 Một chỗ render

`api/errors.py` có ba handler, cả ba dựng body từ registry:

| Exception | Mã |
|---|---|
| `AppError` (gồm `DomainError`) | Mã của lỗi |
| `RequestValidationError` của framework | `validation_failed`, một field problem cho mỗi lỗi |
| Mọi exception khác | `internal_error`, không có `detail`; lỗi được ghi log |

### 3.5 Nơi khai báo mã

Hiện tại mọi mã nằm chung trong `shared/types/errors.py`, kể cả mã mang nghĩa nghiệp vụ như `item_conflict`, `run_already_active` và `assistant_failed`. Việc này trái luật shared code không nhắc đến đối tượng nghiệp vụ. Khi code chia theo module ([migration plan](08-migration-plan.md) PR 8.1), mã được chia như sau:

| Nơi | Giữ gì |
|---|---|
| `shared/types/` | `AppError`, `ErrorSpec`, `Layer`, `FieldProblem` và các mã chung của HTTP: `unauthenticated`, `forbidden`, `not_found`, `conflict`, `version_conflict`, `invalid_state`, `idempotency_conflict`, `validation_failed`, `rate_limited`, `internal_error` |
| `domain` của từng module | Mã của module đó và `ErrorSpec` của mã, ví dụ Runs giữ các mã của run và hàm `run_code_of`, Model access giữ `provider_error`, `output_invalid`, `refused`, `context_overflow` |
| Composition root | Ghép các bảng thành một registry; hai module khai báo cùng một mã là lỗi khi khởi động |

`ErrorCode` đang là một enum duy nhất nên chưa chia được ngay: mỗi module có enum riêng, và cột `runs.error_code` nhận giá trị của registry đã ghép. Mã trả cho client không đổi. Đây là đề xuất, chưa được nhóm duyệt.

## 4. Bảng mã

Cột "Thử lại" có bốn giá trị: `không`, `ngay` (gửi lại cùng request), `sau` (chờ `Retry-After`), `người dùng` (cần người dùng quyết, ví dụ retry run).

### 4.1 HTTP

Giữ các mã của `API.md`, sửa và thêm:

| Status | Mã | Khi nào | Thử lại |
|---|---|---|---|
| 409 | `conflict` | Tài nguyên đã có, ví dụ link cùng loại giữa cùng hai item. Code đã trả mã này nhưng `API.md` và client chưa có | không |
| 422 (trước là 409) | `idempotency_conflict` | Key dùng lại cho method, path hoặc body khác. Draft Idempotency-Key của IETF dùng 422 cho trường hợp này và để 409 cho request trùng key khi request đầu còn đang xử lý | không; gửi với key mới |
| 409 | `step_running` | Restore hoặc delete khi project có run đang chạy một bước ([frontend impact](12-frontend-impact.md) mục 2.4) | sau |

### 4.2 Run (`run.error.code`, event `error`)

| Mã | Khi nào | Thử lại | Nguồn |
|---|---|---|---|
| `node_failed` | Node raise lỗi không thuộc các mã dưới | người dùng | Có |
| `provider_error` | Provider lỗi sau retry và fallback của role | người dùng | Có |
| `step_limit_exceeded` | Đủ số bước tối đa | người dùng | Có |
| `cost_limit_exceeded` | Lời gọi kế tiếp vượt giới hạn chi phí của run | người dùng | Có |
| `budget_exceeded` | Lời gọi kế tiếp vượt ngân sách tháng | người dùng, sau khi có ngân sách | Có |
| `timeout` | Node hoặc tool quá thời gian | người dùng | Có |
| `server_restarted` | Process dừng khi run đang ở một bước | người dùng; tự động khi có commit idempotent ([migration plan](08-migration-plan.md) PR 8.2a) | Có |
| `item_conflict` | Ghi item xung đột với run khác sau số lần thử lại | người dùng | Có trong `runtime.md` |
| `assistant_failed` | Lượt của assistant thất bại | người dùng | Có trong code |
| `output_invalid` | Output của model sai schema sau số lần thử parse | người dùng | Có, tách khỏi `node_failed` |
| `context_overflow` | Context vượt cửa sổ sau mọi chiến lược overflow ([context design](04-context-design.md)) | người dùng | Có |
| `definition_unsupported` | Version definition của run ngoài cửa sổ hỗ trợ ([version changes](17-version-changes.md)) | không; người dùng hủy run và bắt đầu run mới | Mới |
| `state_incompatible` | Checkpoint không upcast được | không | Mới |
| `refused` | Model từ chối trả lời và không có fallback | người dùng | Có |

`cancelled` là trạng thái của run, không phải mã lỗi.

### 4.3 Bước (`run_steps.error`)

Bước dùng cùng mã với run. Bước thất bại mà run vẫn đi tiếp (ví dụ thử lại `item_conflict`) ghi mã ở bước, không ở run.

## 5. Lỗi trả cho model qua tool

Lỗi của tool không làm run thất bại; harness trả lỗi về cho model dưới dạng tool result có mã và hướng sửa ([tools design](03-tools-design.md)):

| Mã | Khi nào | Hướng sửa gửi kèm |
|---|---|---|
| `invalid_argument` | Tham số sai schema hoặc sai giá trị | Field sai và giá trị hợp lệ |
| `not_found` | Tên tool, key hoặc id không có | Các tool hiện có, hoặc gợi ý dùng tool list hoặc search |
| `not_allowed` | Ngoài phạm vi của role ([prompt injection](16-prompt-injection.md) PI4) | Các kind mà role được ghi |
| `conflict` | Version đã đổi | Đọc lại rồi ghi |
| `rule_violation` | Vi phạm luật của `ChangeSet` (vòng link, thiếu câu trích), hoặc luật nộp bài của loop (nộp khi call khác của cùng lượt còn lỗi, nộp lần thứ hai) | Luật bị vi phạm |
| `limit_reached` | Hết số lần gọi tool của vòng | Kết thúc bằng tool `finish` |
| `unavailable` | Dịch vụ bên ngoài gặp lỗi tạm thời | Thử lại sau, hoặc bỏ qua nguồn |

Tool result lỗi có dạng `{ "error": { "code": "...", "message": "...", "hint": "..." } }`; `hint` được bỏ khi không có. Message và hint lấy từ file mô tả tool có version, không viết trong code.

Đã làm trong `AgentLoop` (`shared/agents/loop.py`): `ToolErrorCode` là tập mã của bảng trên, `ToolError` mang mã, message và hint, và loop tự gán mã cho lỗi của chính nó (tham số sai hoặc không phải JSON là `invalid_argument`, tên tool không có là `not_found`, hết lượt gọi là `limit_reached`, nộp bài bị từ chối là `rule_violation`). Mã được ghi vào attribute `error.type` của span `execute_tool`. Hiện chỉ vòng tìm tài liệu dùng loop, và tool của nó chưa ném `ToolError`; ba mã `not_allowed`, `conflict`, `unavailable` chờ các tool ghi và tool gọi dịch vụ ngoài.

## 6. Phân loại lỗi của lời gọi model

Việc đổi lỗi gồm hai phần, để thêm provider mà không sửa phần phân loại:

- **Adapter của provider** (`modules/model_access/infrastructure/providers/`): mỗi provider là một class implement `ModelProvider`. Class này tạo client và cho biết câu trả lời kết thúc sớm vì lý do nào (`EarlyFinish`: bị từ chối hoặc bị cắt), đọc từ lỗi riêng của thư viện hoặc từ metadata của câu trả lời. Provider dùng giao thức của OpenAI ở địa chỉ riêng dùng chung một adapter.
- **Phần phân loại**: `modules/model_access/infrastructure/library_errors.py` đổi lỗi chung của `langchain_core` thành lỗi có mã; `modules/model_access/domain/call_failures.py` giữ các mã đó, `EarlyFinish` và quy tắc lỗi nào còn đáng thử lại. `ModelClient` dựa vào kết quả để quyết định có thử lại hay không.

Đã làm: cả bốn mã ở cột cuối dành cho lỗi của lời gọi, và việc không thử lại khi lỗi chắc chắn lặp lại (từ chối, quá dài, sai key, sai model). Chưa làm: fallback sang model khác, chiến lược overflow, và nhận ra câu trả lời kết thúc sớm trong lượt hội thoại có tool (`ModelClient.turn`), nơi câu trả lời đó vẫn được trả về như bình thường. Với provider dùng giao thức của OpenAI, lỗi quá dài được thư viện nhận ra qua nội dung thông báo; thông báo viết khác thành `provider_error`.

| Loại | Ví dụ | Xử lý | Mã khi hết cách |
|---|---|---|---|
| Tạm thời | 429, 5xx, timeout mạng | `TransientRetryDecorator`, rồi fallback model | `provider_error` |
| Parse | JSON sai, sai schema | Thử lại có kèm lỗi validation | `output_invalid` |
| Từ chối | `stop_reason` là refusal | Fallback nếu role có | `refused` |
| Quá dài | Context vượt giới hạn | Chiến lược overflow | `context_overflow` |
| Ngân sách | Vượt giới hạn chi phí | Dừng trước khi gọi | `cost_limit_exceeded`, `budget_exceeded` |
| Cấu hình | Sai key, sai model | Không thử lại | `provider_error` |

## 7. Kiểm thử

- Test so `ERRORS` với bảng trong `API.md` và `runtime.md`: mọi mã trong code có trong tài liệu và ngược lại.
- Test mọi mã có `message_key` tồn tại trong bảng message.
- Test layout: không có chuỗi mã lỗi viết tay ngoài registry (tìm `error_code = "` và `code="`), và không module nào ngoài `shared/types/errors.py` tạo `AppError` với status hay title viết tay.
- Mỗi mã có `title`; các mã của layer HTTP là đúng các key của `HTTP_STATUSES`; mỗi helper trả đúng mã của tên nó.
- `type` là `<base><code>` khi có `PROBLEM_TYPE_BASE_URL`, `about:blank` khi không có.
- Exception không bắt được trả `500 internal_error` dạng Problem Details.
- Case table cho phân loại lỗi của model với fake client.

## 8. Kế hoạch

| Việc | PR gom ([migration plan](08-migration-plan.md) mục 2A) |
|---|---|
| Registry, `AppError`, `FieldProblem`, helper theo mã, URI theo mã, `RuleName`, ba handler; thay mọi chỗ tạo `ApiError`; bỏ ngoại lệ `features.* -> api.errors` của contract layers; test so tài liệu; sửa `API.md` và `runtime.md` cho khớp | G4 shared kernel. Đã làm |
| Phân loại lỗi của model, `output_invalid`, `refused`, `context_overflow` | G10 model gateway. Đã làm phần mã và phân loại; fallback và chiến lược overflow chưa làm |
| Lỗi tool có mã | G16 agent loop. Đã làm phần mã và dạng tool result trong `AgentLoop` |
| `definition_unsupported`, `state_incompatible` | Theo [version changes](17-version-changes.md) |
