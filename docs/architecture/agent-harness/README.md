# Agent harness: hiện trạng, target architecture và lộ trình

Bộ tài liệu này trình bày cách nhóm dự định làm lại phần harness của khoai-lang-graph. Harness là toàn bộ code bao quanh model: code chọn dữ liệu đưa vào prompt, code chạy tool, code kiểm tra và lưu kết quả, và code ghi lại những gì model đã làm. Bộ tài liệu trả lời ba câu hỏi: hệ thống hiện tại thiếu gì, hệ thống nên có cấu trúc nào, và nhóm nên chuyển sang cấu trúc đó theo thứ tự nào.

- **Trạng thái:** bản nháp. Một số quyết định đã được chốt, một số còn chờ nhóm duyệt. Mục [Quyết định chờ nhóm](#quyết-định-chờ-nhóm) liệt kê phần còn chờ.
- **Kiến thức nền:** người chưa quen với khái niệm agent loop, tool call hay context nên đọc [agent harness concepts](../../learning/agent-harness-concepts.md) trước. Tài liệu về context và tracing (04, 05) còn dùng kiến thức về prompt caching và token trong [LLM agent API fundamentals](../../learning/llm-agent-api-fundamentals.md). Các thuật ngữ riêng của hệ thống và của LangGraph được giải thích ở mục [Thuật ngữ](#thuật-ngữ).
- **Ngày:** 2026-12-15, cập nhật 2026-12-20.

## Tóm tắt lập luận

1. **Vấn đề.** Hệ thống hiện tại là một workflow. Ở hầu hết các bước, code ghép toàn bộ dữ liệu vào prompt, gọi model một lần, và nhận về một JSON lớn. Model không có tool để tra cứu hay tự kiểm tra kết quả. Khi kết quả có lỗi, code tự sửa hoặc bỏ phần lỗi mà không báo lại cho model, nên model không có cơ hội sửa và nhóm cũng không biết prompt nào yếu.
2. **Việc phải làm trước.** Nhóm chưa xem lại được model đã nhận gì và trả gì, và cũng chưa có số liệu để so sánh trước và sau một thay đổi. Nếu đổi cách agent làm việc ngay lúc này, nhóm không biết kết quả tốt lên hay kém đi. Vì vậy lộ trình bắt đầu bằng tracing và baseline.
3. **Cách chạy một bước.** Các bước và các review point vẫn cố định như hiện nay, vì người dùng cần review ở những điểm biết trước. Phần thay đổi nằm bên trong từng bước: một bước có thể chạy thành agent loop, tức là model gọi tool, đọc kết quả rồi gọi tiếp. Một role chỉ chuyển sang agent loop khi eval cho thấy cách này có lợi.
4. **Cách ghi kết quả.** Agent không ghi thẳng vào database. Agent ghi từng thay đổi vào một change set trong bộ nhớ, và mỗi thay đổi được kiểm tra ngay nên model nhận được lỗi để sửa. Khi bước kết thúc, hệ thống lưu toàn bộ change set trong một transaction.
5. **Cách chọn dữ liệu cho model.** Một thành phần chung dựng context cho mọi role, theo công thức và ngân sách token của từng role. Nhờ đó các role dùng cùng một thứ tự ưu tiên cho chỉ thị, và luôn đọc dữ liệu mới nhất.
6. **Cách xem lại một run.** Trace không được lưu trong database của ứng dụng, vì chỉ nhóm phát triển cần xem. Khi phát triển, trace được gửi tới MLflow qua OpenTelemetry; khi chạy eval, trace được ghi ra file JSONL.

## Thứ tự đọc

Để nắm ý chính, chỉ cần đọc ba tài liệu theo thứ tự sau. Mỗi tài liệu dựa trên kết luận của tài liệu trước.

1. [02 Current state gap](02-current-state-gap.md), mục 1: hệ thống đang thiếu gì và mỗi thiếu sót gây ra hệ quả nào.
2. [07 Target architecture](07-target-architecture.md), mục 1 đến 9: sáu quyết định kiến trúc, các phương án đã xét và lý do chọn.
3. [08 Migration plan](08-migration-plan.md), mục 1 đến 2A: các giai đoạn và cách gom việc thành PR.

Các tài liệu còn lại trình bày chi tiết từng phần. Nên đọc chúng khi cần làm hoặc review phần tương ứng.

**Thiết kế của từng phần**

| Tài liệu | Trả lời câu hỏi |
|---|---|
| [03 Tools design](03-tools-design.md) | Mỗi role có tool nào, change set hoạt động ra sao, và hệ thống xử lý thế nào khi model trả giá trị sai? |
| [04 Context design](04-context-design.md) | Mỗi role nhận dữ liệu nào, trong ngân sách bao nhiêu token, và chỉ thị nào được ưu tiên? |
| [05 Tracing design](05-tracing-design.md) | Hệ thống ghi lại những gì, và vì sao chọn MLflow? |
| [06 Evaluation loop](06-evaluation-loop.md) | Làm sao biết một thay đổi làm kết quả tốt lên? |
| [13 Agent memory](13-agent-memory.md) | Agent nhớ gì giữa các bước và giữa các run? |
| [14 Role spec as data](14-role-spec-as-data.md) | Phần nào của một role là dữ liệu trong definition, và phần nào là code? |
| [16 Prompt injection](16-prompt-injection.md) | Nội dung từ bên ngoài được tin ở mức nào? |
| [17 Version changes](17-version-changes.md) | Một run đang dừng sẽ ra sao khi definition hay prompt có version mới? |
| [18 Error codes](18-error-codes.md) | Mã lỗi được khai báo ở đâu để API, run và tool dùng chung? |
| [19 Run state](19-run-state.md) | State của run gồm những gì, và làm sao để agent không hỏi lại điều người dùng đã trả lời? |
| [20 Agent loop](20-agent-loop.md) | Làm sao để loop dừng giữa chừng rồi chạy tiếp mà không gọi lại model? |
| [22 Item search](22-item-search.md) | Agent, assistant và HTTP API tìm item theo từ khóa bằng cách nào, và cần refactor gì trước để thêm tool đó? |

**Cách làm việc khi migrate**

| Tài liệu | Trả lời câu hỏi |
|---|---|
| [09 Test strategy](09-test-strategy.md) | Test được viết ở mức nào, đặt ở đâu và đặt tên ra sao? |
| [12 Frontend impact](12-frontend-impact.md) | Frontend phải đổi gì, và đổi theo thứ tự nào? |
| [15 Foundations](15-foundations.md) | Cần chuẩn bị lint, dependency injection và quy ước đặt tên nào trước khi đổi cấu trúc? |

**Kết quả rà soát**

| Tài liệu | Trả lời câu hỏi |
|---|---|
| [10 Test audit](10-test-audit.md) | Test hiện có khớp với thiết kế tới đâu, và yêu cầu nào chưa có test? |
| [11 Open points review](11-open-points-review.md) | Cơ chế open point của PR #122 còn lỗ hổng nào, và nên đưa vào thiết kế ra sao? |
| [21 Design review](21-design-review.md) | Khẳng định nào trong các tài liệu này từng sai hoặc đã cũ, và mỗi thiết kế dựa trên nguồn nào? |

## Quyết định chờ nhóm

| Mã | Câu hỏi | Tài liệu |
|---|---|---|
| A1 đến A6 | Nhóm có đồng ý với sáu quyết định kiến trúc không? Riêng A3 kéo theo việc sửa một tiêu chí trong report | [target architecture](07-target-architecture.md) mục 6.2 và 16 |
| D-T1 đến D-T4 | Role nào chuyển sang loop, loop được chạy tối đa bao nhiêu lượt, có cần tool ghi chú không, và loop dùng model nào? | [tools design](03-tools-design.md) mục 10 |
| D-C1, D-C3, D-C4 | Ngân sách context mặc định là bao nhiêu, bảng `directives` thêm hai cột nào, và token được đếm bằng cách nào? | [context design](04-context-design.md) mục 10 |
| D-E1 đến D-E4 | Một thay đổi phải đạt ngưỡng nào để được chấp nhận, bộ task gồm những ý tưởng nào, baseline dùng model nào, và kết quả lưu ở đâu? | [evaluation loop](06-evaluation-loop.md) mục 8 |
| M3, M4 | Một requirement được rút lại bằng cách nào, và giá trị nằm ngoài danh sách được xử lý ra sao? Cả hai đã có đề xuất | [test audit](10-test-audit.md) mục 7 |
| P2 đến P4 | Các luật còn lại của open point có được chấp nhận không? P1 đã chọn theo chương 3 của report | [open points review](11-open-points-review.md) mục 4.2 |

## Quan hệ với tài liệu khác

| Tài liệu | Quan hệ |
|---|---|
| [target design](../target-design.md) | Tài liệu này quy định cấu trúc module và layer của toàn backend. Bộ tài liệu harness tuân theo cấu trúc đó và chỉ bổ sung phần agent. Worker được mô tả ở mục 5 của target design. Lộ trình ở mục 8 được thay bằng [migration plan](08-migration-plan.md) |
| [definition-driven graph](../definition-driven-graph.md) | Tài liệu này thiết kế graph dựng từ definition, tức giai đoạn 7 của [migration plan](08-migration-plan.md) |
| [execution classes](../execution-classes.md) | Tài liệu này có class diagram của việc thực thi run. [Target architecture](07-target-architecture.md) dùng tên class của diagram đó và nêu các điểm khác ở mục 12.1 |
| [experiments](../experiments.md) | Tài liệu này mô tả dataset và cấu hình của experiment. [Evaluation loop](06-evaluation-loop.md) bổ sung trace, grader và metric của harness |
| [DATA_SHAPE](../../DATA_SHAPE.md), [runtime](../runtime.md), [API](../../API.md) | Ba tài liệu này quy định hành vi đúng mà test phải kiểm tra, theo [test strategy](09-test-strategy.md) mục 1. Các chỗ chúng mâu thuẫn với nhau được ghi ở [test audit](10-test-audit.md) mục 7 |
| Report, chương 5 | Các driver của thiết kế lấy từ chương này. Sáu quyết định A1 đến A6 bổ sung phần mà report chưa trình bày |

## Thuật ngữ

Bảng này giải thích các thuật ngữ mà bộ tài liệu dùng với một nghĩa cố định. Thuật ngữ chung về agent (tool, context, compaction, trace, grader) nằm ở [agent harness concepts](../../learning/agent-harness-concepts.md).

**Workflow và run**

| Thuật ngữ | Nghĩa |
|---|---|
| Run | Một lần chạy workflow cho một project, bắt đầu từ message của người dùng. Một run có thể dừng để chờ người dùng rồi chạy tiếp nhiều lần |
| Bước (step) | Một lần chạy một node trong run. Mỗi bước có một dòng `run_steps` |
| Role | Phần việc của một agent, ví dụ planner, analyst, requirement engineer. Role gồm prompt, tool và output; node của role chạy role đó |
| Definition | File JSON có version (`definition.v<n>.json`) khai báo node, edge và tham số của workflow |
| Review point | Node dừng run để người dùng duyệt kết quả của bước trước và chọn một option, ví dụ duyệt hoặc từ chối kèm feedback. Code và tài liệu tiếng Anh vẫn gọi review point là checkpoint (`checkpoint_analysis`, `CHECKPOINT_ROUTES`, `checkpoint_outcomes`, [runtime](../runtime.md)); bộ tài liệu này giữ nguyên các tên đó khi trích code |
| Bước hỏi | Agent gọi tool `ask_user` trong loop; run dừng ở node của agent để hỏi người dùng, rồi agent làm tiếp với câu trả lời |
| Safe point | Điểm giữa hai node, khi kết quả và checkpoint của node trước đã được lưu. Message, comment và lệnh hủy có hiệu lực tại safe point |
| Chỉ thị (directive) | Yêu cầu gửi tới một bước, ví dụ feedback của review point, comment hoặc message của người dùng. Bước đọc chỉ thị qua task brief ([context design](04-context-design.md) mục 3) |

**Dữ liệu domain**

| Thuật ngữ | Nghĩa |
|---|---|
| Entry | Artifact và item mà các role tạo ra, do module Artifacts quản lý. Mỗi thay đổi tạo một version mới |
| Item, key, kind | Item là một phần tử của artifact, có version riêng và có key ngắn như `REQ-001`. Kind là loại của artifact hoặc của item |
| Link | Trace link nối hai item, ví dụ một requirement với bằng chứng của nó |
| Change set | Bản nháp các thay đổi mà role ghi qua write tool trong một bước. Domain rule kiểm tra từng thay đổi ngay khi role ghi, và step execution lưu toàn bộ change set trong một transaction khi bước kết thúc ([tools design](03-tools-design.md) mục 4) |
| Step execution | Thành phần (`StepExecution`) chạy một bước: gọi role, kiểm tra kết quả bằng domain rule và lưu kết quả |

**LangGraph**

| Thuật ngữ | Nghĩa |
|---|---|
| Graph, node, edge | Workflow được chạy dưới dạng `StateGraph` của LangGraph. Node là một hàm nhận state và trả phần state cần cập nhật; edge chỉ node kế tiếp, và conditional edge chọn node kế tiếp bằng một hàm |
| State điều khiển | Dữ liệu graph cần để chọn và chạy node kế tiếp: bước hiện tại, số vòng, interrupt đang chờ. State điều khiển nằm trong checkpoint; dữ liệu domain nằm trong database của hệ thống ([target architecture](07-target-architecture.md) mục 6) |
| Checkpoint | Bản lưu state của graph mà LangGraph ghi sau mỗi node. Hệ thống dùng checkpoint để chạy tiếp sau interrupt hoặc sau khi process dừng. Trong bộ tài liệu này, "checkpoint" chỉ mang nghĩa này |
| Checkpointer | Thành phần của LangGraph đọc và ghi checkpoint, ví dụ `SqliteSaver`, `PostgresSaver`, `InMemorySaver` |
| Thread | Chuỗi checkpoint của một run trong checkpointer, nhận diện bằng `thread_id`. Thread của LangGraph khác với thread hội thoại của API (`/threads/{thread_id}`) |
| Durability `sync` | Chế độ lưu của LangGraph: checkpoint của một node được ghi xong trước khi node sau bắt đầu |
| Interrupt, resume | `interrupt()` dừng graph và lưu checkpoint. `Command(resume=...)` chạy tiếp graph; node chứa `interrupt()` chạy lại từ đầu, và lời gọi `interrupt()` trả về giá trị resume |
| Task (`@task`) | Hàm mà LangGraph lưu kết quả cùng checkpoint. Khi node chạy lại, task đã xong trả kết quả đã lưu thay vì chạy lại. Trong evaluation, "task" có nghĩa khác: một trường hợp thử ([evaluation loop](06-evaluation-loop.md)) |
| Idempotent | Chạy một thao tác nhiều lần cho cùng kết quả như chạy một lần. Commit của bước là idempotent nhờ khóa (`run_id`, `step_seq`): lần chạy lại tìm thấy khóa và không ghi lần nữa ([target architecture](07-target-architecture.md) mục 6.1) |

## Mã viết tắt

Các tài liệu dùng mã để nhắc tới một quyết định hay một việc mà không phải viết lại tên đầy đủ. Bảng này dùng để tra khi gặp một mã; không cần đọc trước. Mỗi mã chỉ có nghĩa trong tài liệu ghi ở cột cuối.

| Mã | Nghĩa | Tài liệu |
|---|---|---|
| A1 đến A6 | Sáu quyết định kiến trúc của harness (A3: nơi lưu state của run) | [target architecture](07-target-architecture.md) |
| W1 đến W3 | Phương án của A1 (kiểu workflow) | [target architecture](07-target-architecture.md) mục 4 |
| C1 đến C3 | Phương án của A2 (đường ghi kết quả của bước) | [target architecture](07-target-architecture.md) mục 5 |
| S1 đến S4 | Phương án của A3 (nơi lưu state); S4 đã chọn | [target architecture](07-target-architecture.md) mục 6 |
| O1 đến O4 | Phương án của A4 (cách cài agent loop) | [target architecture](07-target-architecture.md) mục 7 |
| TR-1, TR-2, ... | Yêu cầu của tracing | [tracing design](05-tracing-design.md) mục 1 |
| K1 đến K4 | Tiêu chí chọn công cụ tracing | [tracing design](05-tracing-design.md) mục 2.1 |
| D-T, D-C, D-R, D-E | Điểm chờ quyết định về tool, context, tracing, evaluation | mục cuối của tài liệu 03, 04, 05, 06 |
| M1 đến M4 | Mâu thuẫn giữa các nguồn thiết kế | [test audit](10-test-audit.md) mục 7 |
| L1 đến L12 | Lỗ hổng của open point trong PR #122 | [open points review](11-open-points-review.md) mục 2 |
| P1 đến P4 | Quyết định về open point (P1: đánh giá của model có chặn tài liệu không) | [open points review](11-open-points-review.md) mục 4 |
| R1 đến R13 | Luật cài đặt open point | [open points review](11-open-points-review.md) mục 5 |
| 0.1 đến 8.5 | Việc của từng giai đoạn migrate, kèm tên ngắn | [migration plan](08-migration-plan.md) mục 3 đến 11 |
| G1 đến G34 | PR gom nhiều việc | [migration plan](08-migration-plan.md) mục 2A |
| CM.1 đến CM.5 | Việc của phần comment | [migration plan](08-migration-plan.md) mục 7A |
| T1 đến T14 | Phần tách từ PR #122 và #123 | [migration plan](08-migration-plan.md) mục 13 |
| D1 đến D4 | Phương án dependency injection | [foundations](15-foundations.md) mục 3 |
| PI1 đến PI10 | Luật chống prompt injection | [prompt injection](16-prompt-injection.md) mục 5 |
| V1 đến V4 | Phương án xử lý đổi version | [version changes](17-version-changes.md) mục 3 |
| F1 đến F14, DR1 đến DR4 | Khẳng định đã sửa; quyết định sau phản biện | [design review](21-design-review.md) mục 2, 6 |
