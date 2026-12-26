# Thiết kế tracing cho agent

- **Loại tài liệu:** thiết kế, bản nháp chưa duyệt chung.
- **Nội dung:** yêu cầu tracing, công cụ được chọn, mô hình span, cách tách tracing khỏi business code, và cách xử lý dữ liệu nhạy cảm.
- **Căn cứ:** [agent harness concepts](../../learning/agent-harness-concepts.md) mục 9; hiện trạng ở [current state gap](02-current-state-gap.md) mục 8; `nfr:call-records` của report. Mã nguồn trong ngoặc vuông, như [T1], tra ở [agent harness concepts](../../learning/agent-harness-concepts.md) mục 11.

**Tóm tắt.** Nhóm phát triển cần xem lại từng lần gọi model và từng tool call của một run. Hệ thống ghi các thông tin đó thành span của OpenTelemetry (OTel). Khi phát triển, span được gửi tới MLflow chạy trên máy của nhóm. Khi chạy eval, span được ghi ra file JSONL. Hệ thống dùng trực tiếp API và SDK của OTel, nên không tự viết tracer riêng. Chỉ một package trong `shared` import OTel, vì vậy business code không phụ thuộc vào công cụ tracing.

## Mục lục

- [1. Yêu cầu](#1-yêu-cầu)
- [2. Lựa chọn công cụ](#2-lựa-chọn-công-cụ)
  - [2.1 Tiêu chí](#21-tiêu-chí)
  - [2.2 Đánh giá phương án store](#22-đánh-giá-phương-án-store)
  - [2.3 Đánh giá viewer khi phát triển](#23-đánh-giá-viewer-khi-phát-triển)
  - [2.4 Quyết định](#24-quyết-định)
  - [2.5 Nguồn](#25-nguồn)
- [3. Mô hình span](#3-mô-hình-span)
- [4. Phần dùng chung và cách tách khỏi business code](#4-phần-dùng-chung-và-cách-tách-khỏi-business-code)
- [5. Điểm ghi span](#5-điểm-ghi-span)
- [6. Đường ghi và hiệu năng](#6-đường-ghi-và-hiệu-năng)
- [7. Dữ liệu nhạy cảm và thời hạn lưu](#7-dữ-liệu-nhạy-cảm-và-thời-hạn-lưu)
- [8. Đọc trace](#8-đọc-trace)
- [9. Ánh xạ sang OpenTelemetry GenAI](#9-ánh-xạ-sang-opentelemetry-genai)
- [10. Kiểm thử](#10-kiểm-thử)
- [11. Điểm cần quyết định](#11-điểm-cần-quyết-định)

---

## 1. Yêu cầu

| # | Yêu cầu | Cách kiểm tra |
|---|---|---|
| TR-1 | Sau một run, nhóm phát triển xem được input, output, model, số token, chi phí và thời gian của mỗi lần gọi model (`nfr:call-records`) | test: run với fake model; `InMemorySpanExporter` có đủ trường cho mọi lần gọi |
| TR-2 | Xem được mọi tool call: tên, tham số, kết quả, lỗi, thời gian | test như TR-1 |
| TR-3 | Xem được các lần thử lại và lý do (lỗi parse, lỗi tạm thời của provider) | test: fake model trả JSON hỏng một lần |
| TR-4 | Xem được context của mỗi lần gọi theo section (`SectionRecord`) và task brief của bước | test |
| TR-5 | Xem được mỗi lần code sửa hoặc bỏ output của model (trong thời gian các hàm sửa còn tồn tại) | test: đếm event `repair` khớp số lần sửa |
| TR-6 | Trace của một lần gọi vẫn còn khi bước lỗi hoặc bị cancel | test: model ném lỗi ở lần gọi thứ hai; span của lần thứ nhất và thứ hai đều có |
| TR-7 | Evaluation harness ghi cùng trace mà không cần API, DB server hay dịch vụ ngoài | test: harness ghi trace ra file JSONL |
| TR-8 | Ghi trace làm chậm mỗi bước không quá 50 ms ở p95 | đo trên bộ task |
| TR-9 | Không trace nào chứa API key hay mật khẩu | test: key giả trong cấu hình không xuất hiện trong payload |
| TR-10 | Có thể gửi cùng trace sang một công cụ xem trace theo chuẩn OpenTelemetry mà không đổi code ghi trace | cấu hình endpoint OTLP; test với exporter in-memory |

Người xem trace là nhóm phát triển. Report đặt `nfr:call-records` trong nhóm Maintainability, cho "the development team", và giao việc ghi cho công cụ tracing (chương 5, Architecture). Không yêu cầu nào cho người dùng của ứng dụng xem trace; người dùng theo dõi run qua `run_events` như hiện tại.

## 2. Lựa chọn công cụ

Mục này trả lời hai câu hỏi. Câu thứ nhất là hệ thống có lưu trace trong database của mình không (store). Câu thứ hai là nhóm dùng công cụ nào để xem trace khi phát triển (viewer). Hai câu hỏi độc lập với nhau, vì viewer nhận dữ liệu qua OpenTelemetry và có thể đổi mà không sửa code.

### 2.1 Tiêu chí

| Mã | Tiêu chí |
|---|---|
| K1 | Cài và chạy được trên máy phát triển của nhóm (Mac, Docker Desktop) bằng một lệnh, cạnh backend, frontend và DB |
| K2 | Dữ liệu của project (ý tưởng sản phẩm, tài liệu upload) không rời hệ thống khi không được bật |
| K3 | Dùng được trong evaluation harness không cần server (TR-7) |
| K4 | Trace của một run tìm được theo `run_id` và step, để người phát triển đọc và grader chấm theo transcript |
| K5 | Công sức tích hợp và bảo trì |
| K6 | Chi phí và license |

### 2.2 Đánh giá phương án store

| Tiêu chí | LangSmith | Langfuse self-host | Bảng trace riêng + export OTel | Không có store riêng: OTel tới viewer, JSONL cho eval (chọn) |
|---|---|---|---|---|
| K1 | Có (cloud); self-host cần gói Enterprise | Có: Docker Compose với web, worker, Postgres, ClickHouse, Redis, blob storage | Có | Có: MLflow một process, SQLite |
| K2 | Không | Có | Có; export tắt mặc định | Có: viewer chạy trên máy của nhóm; export tắt mặc định |
| K3 | Không | Không: harness phải chạy kèm server | Có | Có: harness ghi span ra file, không cần MLflow |
| K4 | Có: qua metadata | Có: qua metadata | Có: khóa ngoại | Có: `run_id` và step là attribute của span; tìm theo attribute trong MLflow, lọc theo trường trong JSONL |
| K5 | Thấp: callback của LangChain | Thấp khi ghi; nhiều service phải bảo trì | Cao: hai bảng, migration, API đọc, job xóa, trang xem | Thấp: cấu hình SDK và exporter có sẵn của OTel |
| K6 | Trả phí | MIT trừ thư mục `ee` | Không | Không (MLflow Apache-2.0) |

### 2.3 Đánh giá viewer khi phát triển

Viewer nhận span qua OTLP, nên mọi công cụ dưới đây dùng được mà code không đổi. License và cách cài lấy từ README và trang tài liệu của từng dự án tại thời điểm viết (tháng 12/2026) và một số bài so sánh do vendor viết; cần đọc lại file license của repo trước khi chốt. Mức hỗ trợ semantic convention GenAI của OTel (`gen_ai.*`) mới được thử với MLflow (mục 2.4).

| Công cụ | License | Cách chạy local | Điểm mạnh | Điểm yếu |
|---|---|---|---|---|
| Langfuse | MIT trừ thư mục `ee`; thuộc ClickHouse từ tháng 1/2026 (README của repo) | Docker Compose, 6 service | Giao diện trace cho LLM đầy đủ nhất: cây span, prompt, cost, dataset, chấm điểm | Nặng nhất; nhiều service phải nâng cấp cùng lúc |
| Arize Phoenix | Elastic License 2.0 (không phải license được OSI công nhận; dùng nội bộ được, không được cung cấp lại như dịch vụ) | Một container hoặc `pip install arize-phoenix` | Nhẹ; nhận OTLP trực tiếp; có eval và dataset | License không mở hoàn toàn |
| MLflow Tracing | Apache-2.0; thuộc LF Projects | `mlflow server`, mặc định SQLite; endpoint OTLP `/v1/traces` | Nhẹ nhất, một process; nhận OTLP từ client bất kỳ; có autolog cho LangChain và LangGraph | Giao diện thiên về experiment ML; phần GenAI mới hơn các công cụ khác |
| Opik (Comet) | Apache-2.0, kể cả bản self-host | Script `./opik.sh` dựng Docker Compose; UI ở cổng 5173 | Có integration LangGraph; eval và dataset | Nhiều service như Langfuse |
| OpenLIT | Apache-2.0 | Docker Compose với ClickHouse | Thuần OTel; theo dõi cả GPU và vector DB | Ít tính năng eval |
| Laminar | Apache-2.0 | Docker Compose | Trace và eval cho agent | Cộng đồng nhỏ hơn |
| LangSmith (LangChain) | Thương mại | Chỉ cloud ở gói miễn phí (Developer: 1 seat, 5.000 trace mỗi tháng; trang giá ngày 2026-12-16 có thêm ưu đãi tạm thời cho người mới); self-host chỉ có ở gói Enterprise | Tích hợp sẵn với LangChain và LangGraph, chỉ cần biến môi trường | Dữ liệu project rời hệ thống (không đạt K2); không có bản local nhẹ |
| Jaeger | Apache-2.0 | Một container | Viewer OTel chung, ổn định | Không hiểu `gen_ai.*`: không hiện prompt, token, cost theo cách riêng |

### 2.4 Quyết định

**Nơi lưu trace.** Hệ thống không lưu trace trong database của ứng dụng. Span được gửi tới viewer khi phát triển và được ghi ra file JSONL khi chạy eval.

Lý do là chỉ nhóm phát triển cần xem trace (mục 1). Một bảng trace riêng chỉ cần thiết khi người dùng xem trace trong ứng dụng, vì lúc đó trace phải nối tới item bằng khóa ngoại và trang xem phải kiểm tra quyền theo project. Report không có yêu cầu này. Nếu vẫn làm bảng riêng, nhóm phải bảo trì hai bảng, migration, API đọc, job xóa payload và trang xem, đồng thời việc ghi trace sẽ tranh lock với việc ghi dữ liệu trên SQLite. Grader của eval đọc file JSONL nên cũng không cần database.

Các số liệu mà ứng dụng đang dùng vẫn ở chỗ cũ: usage và chi phí nằm ở `run_steps`, tiến độ của run nằm ở `run_events`. Trace bổ sung chi tiết cho người phát triển và không thay các bảng này.

**Trade-off.** Trace không xem được trong ứng dụng, và chỉ người có quyền vào máy chạy MLflow mới xem được. Nếu sau này người dùng cần xem trace, nhóm sẽ xét lại phương án bảng riêng ở mục 2.2.

**Viewer.** Nhóm chọn **MLflow** (D-R3). MLflow chạy trong một process, lưu bằng SQLite, có license Apache-2.0 và nhận span qua OTLP. Vì code chỉ gửi span theo chuẩn OTLP, nhóm có thể đổi sang Langfuse hoặc Phoenix bằng cách đổi cấu hình.

MLflow là service `mlflow` trong `infra/docker-compose.yml`, và lưu dữ liệu trong một volume riêng. Compose khởi động MLflow trước API và worker, nên trace của cả stack được gửi mà không cần bước cài đặt nào. Khi backend chạy ngoài Docker, lệnh `docker compose -f infra/docker-compose.yml up -d --wait mlflow` chỉ khởi động MLflow.

**Kết quả thử với MLflow 3.18.1.** Nhóm đã gửi span mẫu tới đúng image mà compose dùng, ngày 2026-12-20. Kết quả như sau:

| Điều được kiểm tra | Kết quả | Hệ quả cho thiết kế |
|---|---|---|
| Gửi span tới `/v1/traces` không có header | MLflow trả lỗi 422 | Cấu hình phải có header `x-mlflow-experiment-id` |
| Giao thức | Thử với HTTP protobuf thì thành công; tài liệu của MLflow ghi server chỉ nhận HTTP ([V11]) | Chỉ cài exporter HTTP, không cài exporter gRPC |
| Attribute `gen_ai.usage.*` và `gen_ai.request.model` | MLflow tự cộng số token và tự tính chi phí theo bảng giá của nó | Không cần attribute riêng của MLflow; chi phí theo bảng giá của hệ thống nằm ở `khoai.cost_usd` |
| Attribute `gen_ai.conversation.id` | MLflow dùng làm session, nên các trace của một thread được gom lại | Span gốc mang id của thread |
| Span đầu tiên sau khi MLflow khởi động | Mất khoảng 7 giây; các lần sau dưới 0,1 giây | Trace đầu tiên xuất hiện chậm; bước không bị ảnh hưởng vì span được gửi ở thread nền |
| Tìm theo `khoai.run_id` bằng `=` | Không có kết quả | Phải tìm bằng `LIKE` (mục 8) |

### 2.5 Nguồn

| Mã | Nguồn |
|---|---|
| V1 | MLflow, "Best open source LLM tracing tools 2026", https://mlflow.org/articles/best-open-source-llm-tracing-tools-2026/ (vendor viết) |
| V2 | MLflow, "Tracing LangGraph", https://mlflow.org/docs/latest/genai/tracing/integrations/listing/langgraph/ |
| V3 | MLflow, "OpenTelemetry LLM Tracing with MLflow", https://mlflow.org/opentelemetry-llm-tracing/ |
| V4 | Comet, repo Opik, https://github.com/comet-ml/opik |
| V5 | Pydantic, "Best Langfuse alternatives", https://pydantic.dev/articles/best-langfuse-alternatives (vendor viết) |
| V6 | OpenObserve, "Langfuse alternatives", https://openobserve.ai/blog/langfuse-alternatives/ (vendor viết) |
| V7 | LangChain, "LangSmith pricing", https://www.langchain.com/pricing-langsmith ; "Pricing FAQ", https://docs.langchain.com/langsmith/pricing-faq |
| V8 | Arize, "LangGraph Tracing" (Phoenix), https://arize.com/docs/phoenix/integrations/python/langgraph/langgraph-tracing |
| V9 | Langfuse, README của repo (license, ClickHouse), https://github.com/langfuse/langfuse |
| V10 | OpenTelemetry, GenAI semantic conventions (đã chuyển khỏi opentelemetry.io), https://github.com/open-telemetry/semantic-conventions-genai |
| V11 | MLflow, "How to Send OpenTelemetry Traces from an LLM App to a Tracing Backend", https://mlflow.org/articles/otel-for-llm/ (vendor viết) |
| V12 | OpenTelemetry, đặc tả, "Overview", phần "Links between spans", https://opentelemetry.io/docs/specs/otel/overview/ |
| V13 | OpenTelemetry, "Libraries", https://opentelemetry.io/docs/concepts/instrumentation/libraries/ |

Các nguồn V1 đến V10 được đối chiếu lại ngày 2026-12-16 ([21 design review](21-design-review.md) mục 2).

## 3. Mô hình span

Một trace ứng với **một lần thực thi** của run, không ứng với cả run. Một run có thể dừng để chờ người dùng duyệt, rồi chạy tiếp bằng một job khác, có thể ở một process khác. Span chỉ được gửi khi nó kết thúc. Nếu một span bao cả run, span đó phải mở trong suốt thời gian chờ và sẽ mất khi process dừng. Vì vậy mỗi lần thực thi mở một trace mới. Đặc tả của OTel cũng mô tả cách tách trace này cho công việc bất đồng bộ kéo dài ([V12]).

Các trace của cùng một run được nối với nhau bằng attribute `khoai.run_id`. Các run của cùng một thread được nối với nhau bằng `gen_ai.conversation.id`.

Vì một run có nhiều trace, cột `runs.trace_id` không đủ để chứa chúng. Cột này cũng chưa từng được gán giá trị. Do đó nhóm chọn bỏ cột khỏi database và API, và tìm trace bằng `khoai.run_id`.

### 3.1 Cây span

```text
invoke_workflow                một lần thực thi của run
  step {node}                  một bước của workflow
    invoke_agent {role}        agent loop của một role (khi có agent loop)
      chat {model}             một lần gọi model
      execute_tool {tool}      một tool call
```

### 3.2 Attribute theo span

| Span | Attribute |
|---|---|
| run | `khoai.run_id`, `khoai.project_id`, `khoai.resumed`, `gen_ai.conversation.id` |
| step | `khoai.run_id`, `khoai.step_id`, `khoai.node`, `khoai.iteration` |
| agent | `gen_ai.agent.name`, `khoai.prompt_version`, `khoai.turns`, `khoai.stop_reason` |
| llm | attribute `gen_ai.*` ở mục 9, `khoai.cost_usd` |
| tool | attribute `gen_ai.*` ở mục 9 |

Span còn chứa event. Event là một mốc thời gian nằm trong span, nên phù hợp với những việc không có thời lượng đáng kể.

Mọi dòng log từ mức `INFO` được ghi trong lúc một span đang mở cũng trở thành event của span đó. Nhờ vậy, các việc mà code đã ghi log tự xuất hiện trong trace: lần gọi model phải làm lại và lý do (`llm retry`), quyết định của một gate (`decision`), và các cảnh báo khi code sửa output của model. Business code không phải gọi thêm hàm nào. Ngược lại, mỗi dòng log mang `trace_id`, nên từ một dòng log có thể tìm ra trace của nó.

Hai event sau không có dòng log tương ứng, nên chúng được ghi trực tiếp khi có thành phần tương ứng:

| Event | Attribute | Khi nào |
|---|---|---|
| `context` | `khoai.context.name` (tên công thức), `khoai.context.tokens`, `khoai.context.truncated`, `khoai.context.sections` (JSON: tên, độ ổn định, số token ước lượng, `left_out`, `is_cut`, `source_keys` của từng section) | `ContextBuilder` dựng xong messages |
| `save` | `items_created`, `items_superseded`, `links_created`, `violations` (chưa có) | change set được lưu |

## 4. Phần dùng chung và cách tách khỏi business code

### 4.1 Dùng trực tiếp OpenTelemetry

OTel chia thư viện thành hai phần. API là phần mà code gọi để mở span. SDK là phần xử lý và gửi span. Khi SDK chưa được cấu hình, mọi lời gọi tới API không làm gì cả ([V13]). Nhờ cách chia này, các nhu cầu của hệ thống đã có sẵn lời giải:

| Nhu cầu | Thành phần của OTel |
|---|---|
| Tắt trace mà không sửa code | API khi không có SDK được cấu hình |
| Kiểm tra span trong test | `InMemorySpanExporter` |
| Ghi file JSONL cho eval | `ConsoleSpanExporter` với `out` là file và formatter in mỗi span trên một dòng |
| Gửi tới MLflow | `OTLPSpanExporter` (HTTP) |
| Gửi tới nhiều nơi cùng lúc | nhiều span processor trong một `TracerProvider` |
| Nối span con với span cha | context của OTel, dựa trên `contextvars` |

Phương án còn lại là tự định nghĩa interface `Tracer` và viết năm implementation. Nhóm không chọn phương án đó vì các implementation sẽ làm lại đúng những việc trong bảng trên. Hơn nữa, OTel đã là một chuẩn độc lập với viewer, nên việc dùng OTel không ràng buộc hệ thống vào MLflow.

**Trade-off.** Package `shared/observability` phụ thuộc vào OTel. Nhóm chấp nhận điều này vì chỉ một package import OTel, nên khi cần thay thư viện thì chỉ phải sửa package đó.

### 4.2 Ranh giới

| Phần | Nơi đặt | Biết gì |
|---|---|---|
| Cấu hình SDK, exporter, giới hạn payload, truyền context qua thread | `shared/observability/` | Chỉ biết OTel; không biết domain |
| Span `llm` | Model access, gắn vào model khi tạo model | Tên chuẩn `gen_ai.*`; không biết domain |
| Span `tool` | Nơi chạy tool | Tên tool, tham số và kết quả |
| Span run và step | Execution | Truyền `khoai.run_id`, `khoai.node` và các giá trị tương tự |
| Domain, prompt, rule | Không đổi | Không biết có tracing |

Phần hạ tầng tách được hoàn toàn khỏi business code. Riêng các giá trị như id của run và tên bước thì chỉ Execution biết, nên Execution truyền chúng vào dưới dạng attribute.

Hai luật import bảo vệ ranh giới này. Thứ nhất, chỉ `shared/observability` được import `opentelemetry`. Thứ hai, `shared` không import module nào của hệ thống.

### 4.3 Các hàm dùng chung

```python
def configure_tracing(service_name: str, options: TracingOptions) -> Callable[[], None]: ...
def open_span(name: str, attributes: Attributes, ...) -> OpenSpan: ...      # kết thúc bằng end()
def span(name: str, attributes: Attributes, ...) -> ContextManager[OpenSpan]: ...
def in_current_context(call: Callable[P, R]) -> Callable[P, R]: ...
def open_model_call(provider: str, model: str, messages: ...) -> ModelCallSpan: ...
def tool_call(name: str, arguments: object) -> ContextManager[ToolCallSpan]: ...
```

API và worker gọi `configure_tracing` một lần khi khởi động, giống cách chúng gọi `configure_logging`. Hàm này trả về một hàm khác để gửi hết span còn lại khi process dừng. Các nơi khác chỉ mở span và không biết span được gửi đi đâu.

### 4.4 Truyền context qua thread

`asyncio.to_thread` tự copy context sang thread mới, nhưng `ThreadPoolExecutor` thì không. Khi thử, span mở trong một `ThreadPoolExecutor` trở thành một trace rời. Hệ thống có hai chỗ như vậy là nơi chạy tool của run và `shared/search/combinations.py`. Hai chỗ này phải bọc hàm bằng `in_current_context` trước khi gọi `submit`.

Span `step` được mở bên ngoài graph của LangGraph, tại thời điểm graph báo một node sắp chạy. Khi thử với LangGraph 1.2.14, node nhìn thấy đúng span `step` của nó là span cha.

## 5. Điểm ghi span

| Span hoặc event | Nơi mở trong target design | Nơi mở ở giai đoạn 1 của [migration plan](08-migration-plan.md) |
|---|---|---|
| run | Execution, khi bắt đầu một lần thực thi | `RunExecution.execute`, và `MessageReplies.reply_to_message` của assistant |
| step | Step execution | `StepExecution.begin` và `StepExecution.finish` |
| agent | Agent loop | chưa có agent loop |
| llm | Model access, một span cho mỗi lần gọi | `ModelFactory`, qua một callback gắn vào model |
| tool | `AgentLoop` | nơi chạy tool của run, và `run_tool` của assistant |
| `context` | `ContextBuilder.build` | `ContextBuilder.build`, ghi vào span đang mở (PR 4.4) |
| `save` | Step execution | `StepExecution.finish`, ngay trước khi lưu change set. Chưa có `violations` |

Mọi nơi trong backend đều lấy model từ factory của Model access. Vì vậy factory gắn sẵn một callback vào model, và callback này mở span cho mỗi lần gọi. Các node và assistant không phải sửa. Khi `ModelClient` được tách ra, callback này được thay bằng `TracingDecorator`.

Một câu trả lời không parse được vẫn là một lần gọi thành công đối với model, nên span `llm` của nó không có lỗi. Lý do phải gọi lại nằm ở event `llm retry` của bước, và lần gọi lại có span `llm` riêng.

Client của provider cũng tự gọi lại khi gặp lỗi mạng. Các lần gọi lại này xảy ra bên trong client nên chưa có span riêng. TR-3 chỉ đạt đủ khi `TransientRetryDecorator` thay phần retry của client.

## 6. Đường ghi và hiệu năng

- Khi gửi tới viewer, SDK gom span trong bộ nhớ và gửi ở một thread nền. Vì vậy bước không phải chờ mạng.
- Khi viewer không chạy, việc gửi thất bại và SDK ghi log lỗi. Run vẫn tiếp tục bình thường.
- Span được gửi khi nó kết thúc, kể cả khi bước lỗi. Span khi đó có trạng thái `error`, nên một bước lỗi vẫn có trace (TR-6).
- Khi process dừng bình thường, hàm dừng của `configure_tracing` gửi các span còn lại, nhưng chỉ chờ tối đa 5 giây. Nhờ giới hạn này, một viewer không trả lời không giữ process lại. Khi process bị kill, các span chưa gửi bị mất. Nhóm chấp nhận điều này vì trace chỉ phục vụ gỡ lỗi.
- Mỗi đoạn text dài hơn giới hạn bị cắt ở giữa, và chỗ bị cắt ghi rõ số ký tự đã bỏ. Hệ thống cắt từng đoạn text thay vì cắt cả payload, nhờ vậy payload vẫn là JSON hợp lệ và viewer vẫn đọc được.
- Run demo có 59 bước và khoảng 50 lần gọi model, ước lượng vài MB payload mỗi run. Con số này cần đo lại trên bộ task.

## 7. Dữ liệu nhạy cảm và thời hạn lưu

Payload chứa ý tưởng sản phẩm, tài liệu upload và lời của người dùng. Vì vậy thiết kế có các quy định sau:

- Backend chỉ gửi trace khi `OTEL_EXPORTER_OTLP_ENDPOINT` có giá trị. Mặc định biến này trống. Riêng compose, vốn chỉ dùng để phát triển, đặt biến này thành địa chỉ của MLflow trong cùng stack.
- Endpoint chỉ trỏ tới viewer chạy trên máy của nhóm. Khi trỏ tới một dịch vụ cloud, dữ liệu project rời hệ thống, nên chỉ được dùng dữ liệu thử.
- Setting `TRACE_PAYLOADS` có ba giá trị: `full` gửi payload tới giới hạn chung, `truncated` chỉ gửi phần đầu và phần cuối, `off` chỉ gửi attribute.
- API key không nằm trong messages, và span không ghi header của request.
- Tracing của LangSmith bị tắt trong code. Package `langsmith` được cài kèm LangChain và tự gửi dữ liệu lên cloud khi biến môi trường của nó được bật. Nếu không tắt, một biến đặt nhầm có thể đưa dữ liệu project ra ngoài.
- Dữ liệu của MLflow nằm trong volume riêng, nên xóa volume là xóa trace. File JSONL nằm cùng kết quả của eval ([evaluation loop](06-evaluation-loop.md)).
- Xóa project trong ứng dụng không xóa trace trong viewer. Hệ thống chạy thật không bật việc gửi trace, nên không có trace của dữ liệu thật.

## 8. Đọc trace

| Kênh | Nội dung |
|---|---|
| MLflow | Cây span của từng lần thực thi và payload của từng span |
| File JSONL của eval | Mọi span của một run; grader và script phân tích đọc trực tiếp |
| `backend/scripts/export_run.py` | Run, step và entry như hiện tại; không xuất span |

Để tìm mọi trace của một run trong MLflow, dùng filter sau. Filter phải dùng `LIKE` vì phép `=` không trả về kết quả với attribute của span.

```text
span.attributes.khoai.run_id LIKE '%<run id>%'
```

## 9. Ánh xạ sang OpenTelemetry GenAI

Semantic convention GenAI của OTel đang ở trạng thái Development ([V10]), nên tên attribute có thể đổi. Vì tên chỉ nằm trong `shared/observability`, khi chuẩn đổi thì chỉ phải sửa một chỗ.

| Span | Tên span OTel | Attribute OTel chính |
|---|---|---|
| run | `invoke_workflow {name}` | `gen_ai.operation.name = invoke_workflow`, `gen_ai.conversation.id` |
| agent | `invoke_agent {role}` | `gen_ai.operation.name = invoke_agent`, `gen_ai.agent.name` |
| llm | `chat {model}` | `gen_ai.operation.name = chat`, `gen_ai.provider.name`, `gen_ai.request.model`, `gen_ai.agent.name`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`, `gen_ai.input.messages`, `gen_ai.output.messages` |
| tool | `execute_tool {tool}` | `gen_ai.operation.name = execute_tool`, `gen_ai.tool.name`, `gen_ai.tool.call.arguments`, `gen_ai.tool.call.result` |
| step | tên của hệ thống | attribute có tiền tố `khoai.` |

Nội dung messages, tham số và kết quả của tool chỉ được gửi khi `TRACE_PAYLOADS` khác `off`.

## 10. Kiểm thử

- Unit: span con nằm đúng dưới span cha, kể cả qua `ThreadPoolExecutor`; payload bị cắt đúng giới hạn; `off` không gửi payload; không có span nào khi tracing tắt.
- Workflow: một run với `fake_llm` và `InMemorySpanExporter`; test kiểm tra cây span và số lần thử (TR-1 đến TR-6, TR-10).
- TR-9: key giả trong cấu hình không xuất hiện trong bất kỳ attribute nào.
- TR-8 được đo trên bộ task của eval, không đo trong CI.

## 11. Điểm cần quyết định

- **D-R1. Quyền xem trace:** đã chọn. Chỉ nhóm phát triển xem trace, qua viewer trên máy của nhóm.
- **D-R2. Thời hạn lưu payload:** hệ thống không quyết định; viewer và volume của nó giữ dữ liệu (mục 7).
- **D-R3. Công cụ xem khi phát triển:** đã chọn MLflow (mục 2.4).
- **D-R4. Quan hệ với event `tool_call`:** đã chọn. Event `tool_call` trong `run_events` phục vụ trang theo dõi run của người dùng, còn span `tool` phục vụ người phát triển.
- **D-R5. Cột `runs.trace_id`:** đã chọn bỏ cột khỏi database và API, vì một run có nhiều trace (mục 3).
