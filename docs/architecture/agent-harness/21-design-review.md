# 21. Phản biện thiết kế và đối chiếu nguồn

- **Nội dung:** đọc lại các tài liệu thiết kế 03 đến 20 và hai ghi chú học tập, tìm khẳng định sai hoặc đã cũ, tìm chỗ thiết kế đi theo code hiện có thay vì theo yêu cầu, và ghi nguồn cho các chỗ thiết kế theo một hướng dẫn cụ thể.
- **Trạng thái:** đã duyệt ngày 2026-12-16. Các lỗi sự thật ở mục 2 và các quyết định ở mục 6 đã được sửa trong tài liệu gốc.
- **Ngày:** 2026-12-16.

## Mục lục

1. [Phương pháp](#1-phương-pháp)
2. [Khẳng định sai hoặc đã cũ](#2-khẳng-định-sai-hoặc-đã-cũ)
3. [Thiết kế bị code hiện có dẫn dắt](#3-thiết-kế-bị-code-hiện-có-dẫn-dắt)
4. [Thiết kế theo nguồn](#4-thiết-kế-theo-nguồn)
5. [Điểm chưa kiểm tra được](#5-điểm-chưa-kiểm-tra-được)
6. [Quyết định](#6-quyết-định)
7. [Nguồn](#7-nguồn)

## 1. Phương pháp

- Mỗi khẳng định về một nguồn ngoài (bài viết, tài liệu API, thư viện) được đối chiếu lại với trang gốc ngày 2026-12-16, không dựa vào trí nhớ. Tài liệu API của Claude đọc qua trang tài liệu chính thức; bài viết đọc trực tiếp; hành vi của LangGraph đọc trong mã nguồn bản 1.2.14 đang cài và thử bằng script.
- Mỗi quyết định thiết kế được hỏi lại: lý do chọn đến từ yêu cầu hay từ việc code hiện tại đang làm như vậy. Một phương án bị loại vì "chưa có trong code" hay "dependency đang ở nhóm dev" là lý do của hiện trạng, không phải của thiết kế.
- Kết quả chia ba loại: khẳng định sai hoặc đã cũ (mục 2, đã sửa), thiết kế cần xem lại (mục 3, chờ duyệt), và thiết kế đã theo nguồn (mục 4, đã ghi nguồn vào tài liệu gốc).

## 2. Khẳng định sai hoặc đã cũ

| # | Tài liệu | Khẳng định cũ | Kết quả đối chiếu | Đã sửa |
|---|---|---|---|---|
| F1 | [04](04-context-design.md) mục 5 | Thứ tự request: system, rồi tools | Tài liệu prompt caching của Anthropic: prefix theo thứ tự `tools`, `system`, `messages` | Đổi thứ tự trong sơ đồ |
| F2 | [llm agent API](../../learning/llm-agent-api-fundamentals.md) mục 6, 7 | Cache read luôn bằng 0.1 lần giá input | 0.1 lần là mặc định; Opus 5.5 và Sonnet 5.5 là 0.05 lần, Fable 5.x là 0.025 lần | Thêm ngoại lệ |
| F3 | Cùng tài liệu, mục 7 | Cache cách ly theo organization | Trên Claude API còn cách ly theo workspace; chỉ Bedrock và Google Cloud (Google managed) cách ly theo organization | Sửa |
| F4 | Cùng tài liệu, mục 7 | Độ dài tối thiểu để cache "tối đa khoảng vài nghìn token" | 512 đến 4.096 token tùy model; prompt ngắn hơn không được cache và không báo lỗi | Ghi số theo model |
| F5 | Cùng tài liệu, mục 16.1 | OpenAI cache từ 1.024 token; `prompt_cache_key` để định tuyến | 1.024 token cho GPT-5.6 trở đi, model cũ tùy cấu hình; với GPT-5.6 trở đi `prompt_cache_key` không cần để tối ưu cache; giảm giá tới 95% | Sửa |
| F6 | [concepts](../../learning/agent-harness-concepts.md) mục 6.5 | Compaction phía server: một cách, ngưỡng mặc định 150K | Có hai kiểu: compaction on demand (beta `compact-2026-09-04`, ứng dụng quyết định lúc nào) và compaction theo ngưỡng; Anthropic khuyên dùng on demand khi có. Con số 150K không tìm thấy trong trang đã đọc | Sửa, bỏ con số |
| F7 | Concepts mục 1 | Model mạnh nhất chạy trong vòng lặp đơn giản không hoàn thành việc dài | Bài [H1] nói điều này cho trường hợp model "chỉ nhận một prompt mức cao" | Thêm điều kiện |
| F8 | Concepts mục 6.4 | Context reset kèm handoff là kỹ thuật của [H2] | Đúng, nhưng [H2] ghi rằng với Opus 4.5 hiện tượng cần reset gần như hết, và bản harness cuối đã bỏ reset | Thêm ghi chú |
| F9 | Concepts mục 9.2, [05](05-tracing-design.md) | Link semantic conventions GenAI ở opentelemetry.io | Trang đã chuyển sang repo `semantic-conventions-genai`; span suy luận là `gen_ai.client.inference`, tên `{operation} {model}`; span agent trong process là `gen_ai.invoke_agent.internal`; trạng thái Development | Sửa link và tên span |
| F10 | [05](05-tracing-design.md) mục 2.3 | ClickHouse mua Langfuse tháng 1/2026 "và cam kết giữ mã nguồn mở" | README của Langfuse ghi "Since January 2026 we're part of ClickHouse"; không tìm thấy cam kết nào | Bỏ vế cam kết |
| F11 | 05 mục 2.3 | MLflow là "dự án của Linux Foundation" | Footer ghi "a Series of LF Projects, LLC"; license Apache-2.0 xác nhận qua metadata của repo | Sửa cách gọi |
| F12 | 05 mục 2.3 | LangSmith Developer: 1 seat, 5.000 trace | Đúng; trang giá đang có thêm ưu đãi "Free for new users until 12/31" | Thêm ghi chú |
| F13 | [16](16-prompt-injection.md) mục 1 | Tài liệu của Anthropic khuyên bọc nội dung ngoài trong tag | Trang "Mitigate jailbreaks and prompt injections" khuyên đưa nội dung ngoài chỉ qua `tool_result`, không qua system hay text của user; mã hóa JSON; nêu nguồn của nội dung; nêu chính sách trong system prompt; giới hạn quyền; sàng lọc output của tool bằng model nhỏ | Sửa mô tả; hệ quả thiết kế ở mục 3.3 |
| F14 | [19](19-run-state.md) S11, [14](14-role-spec-as-data.md) mục 3.2 | S11 còn mở; giới hạn câu hỏi là hằng số của `review.py`; giới hạn đặt ở từng review point | S11 đã sửa bằng hỏi trước khi viết (definition v2); giới hạn câu hỏi nằm ở `question_rules` cấp definition | Cập nhật |

Các khẳng định còn lại về nguồn đã khớp với trang gốc; danh sách ở mục 4.

## 3. Thiết kế bị code hiện có dẫn dắt

Mục này ghi lại các tài liệu như lúc review ngày 2026-12-16, trước khi sửa. Đoạn "Thiết kế lúc review" của mỗi mục mô tả bản cũ, không mô tả tài liệu bây giờ. Mọi đề xuất dưới đây đã được duyệt và sửa vào tài liệu gốc, theo cột cuối của bảng ở [mục 6](#6-quyết-định); ví dụ [20](20-agent-loop.md) nay dùng P5, và P3 chỉ còn là một phương án bị loại.

### 3.1 Nhật ký lượt tự viết của agent loop

**Thiết kế lúc review.** [20 agent loop](20-agent-loop.md) chọn P3: bảng `step_turns` tự viết, ghi mỗi response của model và mỗi lô kết quả tool, để chạy tiếp mà không gọi lại model. Hai lý do quyết định: P3 "dùng được trước khi có checkpointer" (tức là chạy được trên executor hiện tại), và yêu cầu L6 "checkpoint không chứa message".

**Vì sao cần xem lại.** Bản trước không xét một phương án: mỗi lần gọi model trong node là một `@task` của LangGraph. Mã nguồn LangGraph 1.2.14 gắn hàm gọi task vào config của mọi node (`pregel/_runner.py`), không chỉ của Functional API. Hai script thử ngày 2026-12-16 cho kết quả:

| Thử | Kết quả |
|---|---|
| Node gọi task (lần gọi model 1), rồi `interrupt()`, rồi task (lần gọi model 2); chạy tiếp bằng `Command(resume=...)` | Tổng 2 lần gọi: kết quả của lần 1 được đọc lại từ checkpoint, không gọi lại |
| Node gọi task rồi ném exception; chạy lại thread bằng `invoke(None)` với `SqliteSaver` và durability `sync` | Tổng 2 lần gọi: task đã xong được đọc lại |

Như vậy LangGraph đã có sẵn đúng cơ chế mà `step_turns` tự viết: ghi kết quả của từng lần gọi và đọc lại khi node chạy lại. Tài liệu interrupts của LangGraph cũng ghi rằng node chạy lại từ đầu khi resume và việc có tác dụng phụ trước `interrupt()` nên idempotent, nên đặt lần gọi model trong task là cách dùng đúng chỗ.

Lý do "dùng được trước khi có checkpointer" là lý do của hiện trạng. Yêu cầu L6 do bản trước tự suy ra từ A3; kết quả của task nằm trong bảng writes của checkpointer, không trong channel của state, nên state điều khiển vẫn nhỏ. Kích thước writes bị chặn bởi `max_turns`.

Phép thử dùng exception thay cho việc kill process; nhóm chưa thử với process bị kill giữa chừng.

**Phương án đề xuất (P5).** Loop trong node; mỗi lần gọi model, mỗi lô tool đọc và mỗi lần gọi tool ngoài là một `@task`. Tool ghi không là task: `ChangeSet` là đối tượng thuần trên snapshot đầu bước, nên khi node chạy lại, nó được dựng lại bằng cách áp lại các call ghi theo đúng thứ tự ([20](20-agent-loop.md) mục 4.2). Không có bảng `step_turns`; trace (05) giữ phần xem lại từng lượt. Bản đầu của đề xuất này cho lô tool ghi là task; 20 chốt lại như trên.

| Tiêu chí | P3 (lúc review) | P5 |
|---|---|---|
| L1, L2: không gọi lại model | Có, bằng code tự viết | Có, do LangGraph đảm nhận |
| Code phải viết và test | Bảng, repository, phần đọc lại | Bọc lời gọi trong task |
| Cần checkpointer (A3) | Không | Có |
| Hỏi người dùng giữa loop trước A3 | Có | Không |

**Đề xuất.** P5 sau A3. Trước A3, không làm hỏi giữa loop: nhu cầu hỏi trước khi viết đã được đáp ứng bằng task hỏi riêng (definition v2), nên P3 không còn việc gì bắt buộc phải làm trước A3. Bảng `step_turns` chỉ làm nếu eval cho thấy cần hỏi giữa loop trước khi có checkpointer.

### 3.2 Lý do chọn loop tự viết (A4)

**Thiết kế lúc review.** [07](07-target-architecture.md) mục 7 chọn O1 (loop tự viết trên langchain-core) thay cho O2 (`create_agent`); một tiêu chí của bảng là dependency: "`langchain` từ nhóm dev lên runtime".

**Vì sao cần xem lại.** Dependency đang ở nhóm nào là hiện trạng. Theo tài liệu LangChain, middleware dựng sẵn của `create_agent` gồm summarization, human in the loop, giới hạn số lần gọi model, giới hạn số tool call, retry tool và retry model, tức là phần lớn những gì O1 phải tự viết (`LoopLimits`, retry, compaction).

Lý do còn đúng là thứ tự ghi: `ToolNode` chạy các tool call của một lượt đồng thời (đã kiểm tra trong mã nguồn), còn tool ghi vào `ChangeSet` phải chạy tuần tự theo thứ tự model viết ([03](03-tools-design.md) mục 4.5). Tắt parallel tool call để tránh việc này sẽ làm mất L4 (số lượt theo số vòng sửa).

**Đề xuất.** Giữ O1, sửa lý do trong 07 thành thứ tự ghi và kiểm soát trace; bỏ lý do dependency. Khi viết O1, lấy danh sách middleware trên làm checklist của các giới hạn và retry cần có.

### 3.3 Nội dung ngoài đặt trong text của prompt

**Thiết kế lúc review.** [16](16-prompt-injection.md) PI1: tài liệu upload và trang web nằm trong tag dữ liệu (`<document source="SRC-001">`) ở phần User của prompt, có escape tag đóng. Thiết kế này lấy từ cách `stakeholder_miner` đang làm.

**Vì sao cần xem lại.** Hướng dẫn hiện tại của Anthropic ([P2]) cho indirect prompt injection: đưa nội dung bên thứ ba chỉ qua `tool_result`, "never in `system` prompts or plain user `text` blocks", vì model được train để thận trọng với chỉ dẫn trong tool result; mã hóa nội dung thành chuỗi JSON thay cho ghép vào text; nêu rõ nguồn của nội dung trong mô tả tool hoặc trong kết quả.

**Đề xuất.**

1. Role có loop đọc tài liệu ngoài qua tool (`sources_read`), nên nội dung tự nằm trong `tool_result`; kết quả của tool là JSON có `source` và `content`.
2. Role một lần gọi còn đọc tài liệu trong prompt (stakeholder miner trước khi chuyển sang loop): thay escape tag bằng mã hóa JSON của nội dung, giữ tag ngoài để model biết ranh giới.
3. PI10 (phát hiện cụm nghi injection bằng danh sách cụm) có thêm phương án của [P2]: một lần gọi model nhỏ có structured output sàng lọc kết quả tool. Chọn sau khi có bộ task `injection` của eval; danh sách cụm chỉ là tín hiệu.

### 3.4 Hỏi trước khi viết tốn một lần gọi kể cả khi không có gì để hỏi

**Thiết kế lúc review.** Khi bước hỏi (node `ask_*`) đang bật, planner, persona generator và requirement engineer gọi một task hỏi riêng trước khi viết ([03](03-tools-design.md) mục 5.4). Cách này có tiền lệ: `open_deep_research` của LangChain có bước `clarify_with_user` ngay sau START, dùng structured output với `need_clarification`, `question` và `verification`, tắt được bằng `allow_clarification` ([L4]). Repo này đã được lưu trữ (archived) ngày 2026-08-21, nên chỉ dùng làm ví dụ, không làm chuẩn.

**Phương án chưa xét.** Một lần gọi với output là một trong hai dạng (câu hỏi, hoặc bản nháp). Ưu điểm của phương án này là không tốn lần gọi thêm khi không có gì để hỏi. Nhược điểm là schema lớn, model có xu hướng viết luôn thay vì hỏi vì phần viết chiếm gần hết output, và khó kiểm tra model đã cân nhắc việc hỏi hay chưa.

**Đề xuất.** Giữ task hỏi riêng; đo trong eval tỷ lệ lần gọi hỏi trả về rỗng. Nếu tỷ lệ này cao và chi phí đáng kể, thử phương án một lần gọi trên cùng bộ task. Khi role chuyển sang loop, `ask_user` thay cả hai.

**Trạng thái.** Đã làm theo hướng cuối: planner, intent router, persona generator và requirement engineer đều chạy loop và hỏi bằng `ask_user`; task hỏi riêng và node `ask_*` đã bỏ. Một loop không hỏi thì không tốn lần gọi thêm nào, nên vấn đề của mục này không còn.

### 3.5 Store của trace (A6)

**Thiết kế lúc review.** [05](05-tracing-design.md) mục 2.2 so ba phương án store (LangSmith, Langfuse, bảng riêng); MLflow chỉ được xét làm viewer.

**Vì sao cần xem lại.** Bảng so sánh store không có MLflow, dù MLflow đã được chọn làm viewer. Tài liệu quickstart của MLflow Tracing đã đọc yêu cầu một MLflow server đang chạy, nên MLflow có thể không đạt K3 (eval không cần server) như Langfuse; điều này chưa được kiểm tra với tracking URI dạng file hay SQLite.

**Đề xuất ban đầu.** Giữ bảng riêng làm store, thêm MLflow vào bảng so sánh với K3 ghi "chưa kiểm tra".

**Quyết định ngày 2026-12-16 (DR5).** Khi xem lại, lý do của bảng riêng (khóa ngoại tới item, kiểm tra quyền cho trang trace trong ứng dụng) đến từ yêu cầu cho người dùng xem trace, mà report không có: `nfr:call-records` chỉ dành cho nhóm phát triển. Bỏ bảng span, API đọc span và trang xem trace; trace đi qua OTel tới MLflow chạy local, eval ghi span ra file JSONL. K3 của MLflow không còn quan trọng vì eval không đi qua MLflow.

## 4. Thiết kế theo nguồn

Các chỗ thiết kế đi theo một hướng dẫn cụ thể; nguồn đã được ghi vào tài liệu gốc. Mã nguồn tra ở mục 7.

| Thiết kế | Tài liệu | Theo nguồn | Nội dung đã kiểm tra |
|---|---|---|---|
| Workflow cố định, agent chỉ ở bước cần; bắt đầu từ cách đơn giản nhất | 07 A1 | [A1] | Định nghĩa workflow và agent; "finding the simplest solution possible" |
| Hỏi trước khi viết bằng một lần gọi riêng có cổng | 03 mục 5.4, 07 mục 15A | [A1] prompt chaining có "gate"; [L4] `clarify_with_user` | Câu về programmatic check và gate ở bước trung gian |
| Tool ít mà đúng việc, tiền tố theo nhóm, key thay UUID, `response_format`, phân trang, lỗi có hướng dẫn, mô tả như viết cho người mới | 03 mục 2 | [T1] | Đủ bảy nguyên tắc; cách đặt tên chọn bằng eval |
| Nhiều tool call một lượt, mọi `tool_result` trong một message, đứng trước text; call không chạy vẫn trả `tool_result` lỗi | 03 mục 4.5, 20 | [P1] | Thứ tự chạy do harness quyết định; câu mẫu cho prompt |
| Context nhỏ nhất có nhiều tín hiệu nhất; nạp sẵn phần chắc chắn cần, phần còn lại lấy qua tool | 04 | [C1] | "smallest possible set of high-signal tokens"; mô hình hybrid của Claude Code |
| Prefix ổn định, chỉ append, serialize theo thứ tự cố định, không bỏ tool giữa chừng, nén có thể khôi phục, giữ lỗi trong context | 04 mục 5, 7 | [C3] | Đủ tám điểm của Manus |
| Clear tool result cũ trước, compaction sau | 04 mục 7, 9A | [C1], [P4] | "lightest touch forms of compaction is tool result clearing" |
| Cache breakpoint sau phần cố định; tối đa 4 breakpoint; độ dài tối thiểu | 04 mục 5 | [P3] | Thứ tự prefix, số breakpoint, độ dài tối thiểu theo model |
| Các bước tuần tự đọc kết quả đã lưu của nhau thay vì nhiều agent song song | 07 A1, 13 | [M1], [M2] | "many dependencies between agents are not a good fit"; "share context" |
| Tách bên viết và bên chấm; không tin model tự chấm | concepts mục 4.2 | [H2] | "agents reliably skew positive when grading their own work" |
| Node chạy lại từ đầu khi resume; việc trước `interrupt()` phải idempotent | 07 A3 mục 6.1, 20 | [L2] | Hai câu của trang interrupts |
| Durability `sync` ghi checkpoint trước bước sau | 07 A3 mục 6.1 | [L3] | Docstring của `Durability` trong `types.py` |
| Bộ task, trial, transcript, outcome, grader; eval capability và regression; đọc transcript | 06, concepts mục 10 | [E1] | Đủ các định nghĩa |
| Bốn loại ký ức | 13 mục 3 | [K1] | Working, rồi episodic, semantic, procedural là long-term |
| Sáu pattern chống prompt injection | 16 mục 4 | [S1] | Tên và định nghĩa; Context-Minimization bỏ cả prompt gốc của người dùng |
| Rủi ro LLM01, LLM05, LLM06, LLM07 | 16 | [S2] | Danh sách 2025 |
| Tên span và thuộc tính GenAI | 05 mục 9 | [O1] | Mục 2, F9 |

## 5. Điểm chưa kiểm tra được

- Trang durable execution của LangGraph không đọc được (trả về nội dung của trang persistence). Phần về task trong node ở mục 3.1 dựa vào mã nguồn và phép thử, không dựa vào trang này.
- "Checkpoint sau mỗi super-step": không trang nào đã đọc nói đúng câu này; docstring của durability `sync` ("persisted synchronously before the next step starts") cho thấy điều tương đương.
- Cách Claude Code làm compaction ở [concepts](../../learning/agent-harness-concepts.md) mục 6.5 là quan sát từ phiên làm việc, không có tài liệu chính thức nào được đối chiếu.
- Bước làm rõ trước khi nghiên cứu của OpenAI deep research: trang API hiện tại không có bước này; không dùng làm căn cứ.

## 6. Quyết định

Nhóm duyệt DR1 đến DR4 ngày 2026-12-16, và quyết định DR5 cùng ngày; các tài liệu liên quan đã được sửa theo cột cuối.

| Mã | Câu hỏi | Quyết định | Đã sửa ở |
|---|---|---|---|
| DR1 | Agent loop dùng `@task` của LangGraph (P5) thay cho bảng `step_turns` (P3)? | P5 sau A3; không hỏi giữa loop trước A3 (mục 3.1) | [20](20-agent-loop.md) mục 1, 3 đến 9; [07](07-target-architecture.md) mục 7, 15A và bảng quyết định; [03](03-tools-design.md) mục 5.4, D-T5; [13](13-agent-memory.md) mục 7 |
| DR2 | Đổi lý do của A4 | Giữ O1, lý do là thứ tự ghi và trace (mục 3.2) | [07](07-target-architecture.md) mục 7 |
| DR3 | Nội dung ngoài qua `tool_result` và JSON | Theo mục 3.3 | [16](16-prompt-injection.md) mục 1, PI1, PI2, PI10 |
| DR4 | Đo tỷ lệ lần hỏi rỗng trước khi đổi cách hỏi | Theo mục 3.4 | [06](06-evaluation-loop.md) mục 4.2 |
| DR5 | Trace có cần bảng riêng trong DB không | Không: trace chỉ cho nhóm phát triển, qua MLflow local và JSONL (mục 3.5) | [05](05-tracing-design.md) mục 1 đến 11; [08](08-migration-plan.md) giai đoạn 1; [07](07-target-architecture.md) mục 13, cây thư mục; [15](15-foundations.md) quy ước tên |

## 7. Nguồn

Mọi nguồn được đọc ngày 2026-12-16.

| Mã | Nguồn |
|---|---|
| A1 | Anthropic, "Building effective agents" (2024-12-19). https://www.anthropic.com/engineering/building-effective-agents |
| T1 | Anthropic, "Writing effective tools for agents, with agents" (2025-09-11). https://www.anthropic.com/engineering/writing-tools-for-agents |
| C1 | Anthropic, "Effective context engineering for AI agents" (2025-09-29). https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents |
| C3 | Manus, "Context Engineering for AI Agents: Lessons from Building Manus" (2025-07-18). https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus |
| H1 | Anthropic, "Effective harnesses for long-running agents" (2025-11-26). https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents |
| H2 | Anthropic, "Harness design for long-running application development" (2026-03-24). https://www.anthropic.com/engineering/harness-design-long-running-apps |
| M1 | Anthropic, "How we built our multi-agent research system" (2025-06-13). https://www.anthropic.com/engineering/multi-agent-research-system |
| M2 | Cognition, "Don't Build Multi-Agents" (2025-06-12). https://cognition.com/blog/dont-build-multi-agents |
| E1 | Anthropic, "Demystifying evals for AI agents" (2026-01-09). https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents |
| P1 | Claude API docs, "Parallel tool use". https://platform.claude.com/docs/en/agents-and-tools/tool-use/parallel-tool-use |
| P2 | Claude API docs, "Mitigate jailbreaks and prompt injections". https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/mitigate-jailbreaks |
| P3 | Claude API docs, "Prompt caching". https://platform.claude.com/docs/en/build-with-claude/prompt-caching |
| P4 | Claude API docs, "Compaction overview" và "Context editing". https://platform.claude.com/docs/en/build-with-claude/compaction ; https://platform.claude.com/docs/en/build-with-claude/context-editing |
| L1 | LangGraph, "Persistence". https://docs.langchain.com/oss/python/langgraph/persistence |
| L2 | LangGraph, "Interrupts". https://docs.langchain.com/oss/python/langgraph/interrupts |
| L3 | LangGraph 1.2.14, mã nguồn `langgraph/types.py` (`Durability`, `StateUpdate`) và `langgraph/pregel/_runner.py`; phép thử ở mục 3.1 |
| L4 | LangChain, `open_deep_research`, `src/open_deep_research/deep_researcher.py` và `state.py` (repo archived 2026-08-21). https://github.com/langchain-ai/open_deep_research |
| L5 | LangChain, "Middleware" (built-in middleware của `create_agent`). https://docs.langchain.com/oss/python/langchain/middleware |
| L6 | LangGraph, "LangGraph v1 migration guide" (`create_react_agent` deprecated). https://docs.langchain.com/oss/python/migrate/langgraph-v1 |
| K1 | Sumers và cộng sự, "Cognitive Architectures for Language Agents" (CoALA). https://arxiv.org/abs/2309.02427 |
| S1 | Beurer-Kellner và cộng sự, "Design Patterns for Securing LLM Agents against Prompt Injections" (2025). https://arxiv.org/abs/2506.08837 |
| S2 | OWASP, "Top 10 for LLM Applications 2025". https://genai.owasp.org/llm-top-10/ |
| O1 | OpenTelemetry, GenAI semantic conventions. https://github.com/open-telemetry/semantic-conventions-genai |
