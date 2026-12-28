# 20. Agent loop của một bước

- **Nội dung:** cách một role chạy thành agent loop bên trong graph của LangGraph, sao cho loop dừng được giữa chừng để hỏi người dùng, không mất state khi dừng hay khi process chết, và dùng ít lần gọi model nhất.
- **Trạng thái:** đã chọn ngày 2026-12-16 (DR1 của [design review](21-design-review.md)): loop trong node, mỗi lần gọi model và mỗi lô tool đọc là một `@task` của LangGraph. Bản trước chọn bảng `step_turns` tự viết; lý do đổi ở mục 3. Phần đã làm khác ở hai điểm (mục 9, bước 4 và 6): loop là `create_agent` của LangChain, và lời gọi được giữ bằng middleware `Replay` thay cho `@task`.
- **Ngày:** 2026-12-16.

## Mục lục

1. [Yêu cầu](#1-yêu-cầu)
2. [Căn cứ](#2-căn-cứ)
3. [Phương án](#3-phương-án)
4. [Thiết kế: loop trong node, lời gọi là task](#4-thiết-kế-loop-trong-node-lời-gọi-là-task)
5. [Không mất state](#5-không-mất-state)
6. [Tiết kiệm lần gọi model](#6-tiết-kiệm-lần-gọi-model)
7. [Kiểu bước của từng role](#7-kiểu-bước-của-từng-role)
8. [Kiểm thử](#8-kiểm-thử)
9. [Kế hoạch](#9-kế-hoạch)
10. [Checklist](#10-checklist)

## 1. Yêu cầu

| # | Yêu cầu | Tiêu chí kiểm tra |
|---|---|---|
| L1 | Loop dừng được để hỏi người dùng và chạy tiếp từ đúng chỗ dừng | Sau khi người dùng trả lời, số lần gọi model của bước bằng số lần trước khi dừng cộng các lượt sau đó; không lượt nào bị gọi lại |
| L2 | Process hay worker chết giữa loop không làm mất các lượt đã xong | Chạy tiếp sau khi chết không gọi lại model cho lượt đã xong |
| L3 | Bước không để lại kết quả dở | Entry, link và version chỉ được ghi trong transaction cuối của bước (A2), kể cả khi loop dừng nhiều lần |
| L4 | Ít lần gọi model | Số lượt của một bước tỷ lệ với số vòng sửa lỗi, không với số item; đo trên bộ eval so với baseline một lần gọi |
| L5 | Không phụ thuộc provider | Chạy với mọi provider qua langchain-core, test được bằng `fake_llm` |
| L6 | State của run chỉ giữ thông tin điều khiển (A3) | Channel của state không chứa message của loop; kết quả của task nằm trong phần writes của checkpointer, bị chặn bởi `max_turns` |

L6 ở bản trước yêu cầu checkpoint không chứa message nào. Bản trước tự suy ra yêu cầu đó từ A3, và đó là một trong hai lý do chọn bảng tự viết; A3 chỉ cần state điều khiển nhỏ, nên L6 được viết lại như trên.

## 2. Căn cứ

- [07 target architecture](07-target-architecture.md): A2 (đường ghi kết quả qua change set, một transaction), A3 (checkpointer giữ state điều khiển, database giữ dữ liệu domain), A4 (loop tự viết trên langchain-core).
- [03 tools design](03-tools-design.md): change set, tool ghi, nhiều tool call trong một lượt (mục 4.5), `ask_user` (mục 5.4).
- [13 agent memory](13-agent-memory.md) mục 7: ký ức nằm trong database, không trong state.
- Hành vi của LangGraph 1.2 (bản đang cài đặt):
  - `interrupt()` dừng graph khi có checkpointer; khi chạy tiếp bằng `Command(resume=...)`, node chứa `interrupt()` chạy lại từ đầu, và lời gọi `interrupt()` trả về giá trị resume. Việc có tác dụng phụ trước `interrupt()` nên idempotent ([interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)).
  - `@task` gọi được trong node của `StateGraph`: runner gắn hàm gọi task vào config của mọi node (`pregel/_runner.py`). Kết quả của task đã xong được lưu và đọc lại khi node chạy lại, sau `interrupt()` hay sau lỗi. Đã thử bằng script ngày 2026-12-16 với `InMemorySaver` và `SqliteSaver`, durability `sync` ([design review](21-design-review.md) mục 3.1). Trang durable execution của LangGraph không đọc được lúc kiểm tra, nên điều này dựa vào mã nguồn và phép thử.
  - Durability `sync`: thay đổi được lưu trước khi bước sau bắt đầu (docstring của `Durability` trong `langgraph/types.py`).
  - `ToolNode` dựng sẵn chạy các tool call của một lượt đồng thời (`executor.map`, `asyncio.gather`); đã kiểm tra trong mã nguồn.
  - `create_react_agent` của `langgraph.prebuilt` đã deprecated từ v1.0; phần thay thế là `langchain.agents.create_agent` ([LangGraph v1 migration](https://docs.langchain.com/oss/python/migrate/langgraph-v1)).
- Tài liệu [parallel tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/parallel-tool-use) của Anthropic: nhiều tool call trong một response, bật mặc định; thứ tự chạy do harness quyết định; mọi `tool_result` trả trong một user message, đứng trước text; call không được chạy vẫn nhận `tool_result` có `is_error`.

## 3. Phương án

| Phương án | Mô tả |
|---|---|
| P1. Loop trong node, không lưu lượt | Vòng lặp trong node như `run_search_loop` hiện tại; dừng hay chết thì chạy lại bước từ đầu |
| P2. Subgraph cho mỗi role | Graph con có node `model` và node `tools`, cạnh điều kiện quay lại `model`; `messages` nằm trong state của graph con |
| P3. Loop trong node, bảng nhật ký lượt tự viết | Mỗi response của model và mỗi lô kết quả tool được ghi vào bảng `step_turns`; chạy lại thì đọc bảng thay cho gọi lại model |
| P4. `create_agent` của LangChain | Agent dựng sẵn có middleware |
| P5. Loop trong node, lời gọi là `@task` | Mỗi lần gọi model và mỗi lô tool đọc là một task; LangGraph lưu kết quả và đọc lại khi node chạy lại |

| Tiêu chí | P1 | P2 | P3 | P4 | P5 |
|---|---|---|---|---|---|
| L1, L2: không gọi lại model khi chạy tiếp | Không | Có | Có | Có | Có |
| L6: channel của state không chứa message | Có | Không: `messages` là channel, mỗi checkpoint lặp lại lịch sử | Có | Không | Có |
| Tool ghi chạy tuần tự theo thứ tự model viết | Có | Phải tự viết node tools, vì `ToolNode` chạy đồng thời | Có | Phải tùy biến | Có |
| Kiểm soát change set và trace (A2, tracing) | Có | Có | Có | Qua middleware và callback | Có |
| Code phải tự viết và test để chạy tiếp | Không có | Ít | Bảng, repository, phần đọc lại | Ít | Bọc lời gọi trong task |
| Cần checkpointer (A3) | Không | Có | Không | Có | Có |

**Quyết định.** P5. P5 đạt L1 và L2 bằng cơ chế sẵn có của LangGraph, giữ loop tự viết của A4 (thứ tự ghi, change set, trace), và không cần bảng hay phần đọc lại riêng.

**Vì sao không giữ P3.** P3 được chọn ở bản trước vì hai lý do: chạy được trên executor hiện tại (trước A3), và L6 bản cũ. Lý do thứ nhất là của hiện trạng; lý do thứ hai là yêu cầu tự đặt (mục 1). Nhu cầu hỏi trước khi viết đã được đáp ứng bằng task hỏi riêng (definition v2), nên không có việc nào bắt buộc phải hỏi giữa loop trước khi có checkpointer.

**Trade-off.**

- Hỏi giữa loop và chạy tiếp sau khi chết chỉ có sau A3. Trước A3, loop chạy theo P1: dừng hay chết thì bước chạy lại từ đầu, và role không dùng `ask_user`.
- Node phải gọi các task theo cùng thứ tự ở mỗi lần chạy lại (mục 4.3), vì LangGraph ghép kết quả đã lưu với lời gọi theo thứ tự.
- Kết quả của task nằm trong checkpointer tới khi thread bị dọn; chính sách dọn checkpoint của run đã xong nằm ở A3.

## 4. Thiết kế: loop trong node, lời gọi là task

### 4.1 Thành phần

| Thành phần | Trách nhiệm | Vị trí |
|---|---|---|
| `AgentLoop` | Chạy các lượt của một role: gọi model, chạy tool, dừng theo điều kiện; nhận hàm gọi model và các tool qua tham số, nên không import LangGraph. Đã có code | `shared/agents/loop.py` (phần trừu tượng, A5) |
| `ToolBatchRunner` | Chạy các tool call của một response: tool đọc đồng thời, tool ghi tuần tự theo thứ tự model viết, `step_submit` sau cùng, `ask_user` chỉ khi là call duy nhất của lượt. Hiện là các middleware của `shared/agents/middleware`: call ghi chạy theo thứ tự model viết, tool kết thúc chạy sau cùng, và `ask_user` chỉ chạy khi là call duy nhất của lượt (middleware `AskAlone`) | `shared/agents` |
| Kết quả đã giữ của bước | Middleware `Replay` giữ câu trả lời của model và kết quả của tool có cờ `recorded` theo khóa của lời gọi, qua port `CallStore`. Execution cài port này bằng `StepCallStore`, giữ kết quả theo run và bước trong store của LangGraph, và xóa kết quả của run khi lượt walk kết thúc mà không dừng chờ người dùng, hoặc khi run đang chờ bị hủy | `shared/agents/middleware/replay.py`; store ở `infrastructure` của Execution (chỉ nơi này import LangGraph) |
| `ChangeSet` | Đã có code, đọc thẳng từ database thay vì snapshot. Thay đổi chưa lưu của bước ([03](03-tools-design.md#4-change-set-ghi-từng-phần-thay-cho-viết-lại-toàn-bộ) mục 4) | `domain` của Artifacts |
| `StepExecution` | Dựng context, chạy `AgentLoop`, commit change set cùng `run_steps` trong một transaction (A3 mục 6.1) | `application` của Execution |

### 4.2 Việc nào là task, việc nào chạy lại

| Việc | Được giữ cho lần chạy lại | Lý do |
|---|---|---|
| Gọi model | Có | Tốn tiền, kết quả không lặp lại được |
| Lô tool đọc (`entries_*`, `transcript_*`, `sources_*`) | Có | Dữ liệu có thể đổi trong lúc dừng; model đã thấy kết quả cũ, nên chạy lại phải trả đúng kết quả cũ |
| Tool gọi ngoài (`web_search`) | Có | Kết quả đổi theo thời gian và tốn quota |
| Tool ghi (`change_*`) | Không | `ChangeSet` là đối tượng thuần trên snapshot đầu bước; áp lại cùng các call theo cùng thứ tự cho cùng kết quả |
| `step_submit` | Không | Chạy luật toàn cục trên `ChangeSet`, cũng thuần |
| `ask_user` | Không; gọi `interrupt()` | Giá trị resume là câu trả lời |

### 4.3 Một lượt

1. `call_model(turn)` trả response; lần chạy lại nhận response đã lưu.
2. Nếu response không có tool call, hoặc chỉ có `step_submit` hợp lệ, loop kết thúc.
3. `ToolBatchRunner` chạy các call: lô tool đọc qua `run_reads(turn)`, tool ghi áp lên `ChangeSet` theo thứ tự model viết.
4. Nếu trong response có `ask_user`, node gọi `interrupt(câu hỏi)` sau các call khác của response (mục 5.1). Agent đã tự xét câu hỏi trùng sau khi đọc sổ quyết định bằng tool ([19](19-run-state.md#6-thiết-kế-sổ-quyết-định-của-người-dùng)); `ask_user` không tra sổ.
5. Thêm response và kết quả vào danh sách message, sang lượt sau.

Để node chạy lại cho kết quả đúng, code giữa các task chỉ được phụ thuộc vào input của bước và kết quả của task. Không đọc thời gian, số ngẫu nhiên hay database ngoài task; mọi đọc database trong loop đi qua `run_reads`.

## 5. Không mất state

### 5.1 Dừng để hỏi người dùng

Node gọi `interrupt(câu hỏi)` ngay tại call `ask_user`; run dừng và LangGraph lưu checkpoint. Khi người dùng trả lời, câu trả lời được ghi vào sổ quyết định, và run chạy tiếp bằng `Command(resume=câu trả lời)`. Node chạy lại từ đầu: các task đã xong trả kết quả đã lưu, các call ghi được áp lại lên `ChangeSet` mới, `interrupt()` trả câu trả lời làm `tool_result` của `ask_user`, và chỉ lượt sau đó là lần gọi model mới.

### 5.2 Dựng lại cho đúng state

- `ChangeSet` không được lưu: nó được dựng lại khi node chạy lại, bằng cách áp lại các call ghi theo đúng thứ tự trên cùng snapshot đầu bước.
- Snapshot đầu bước là tập version của entry mà bước đọc, ghi trong dòng `run_steps` khi bước bắt đầu; `EntryLookup` đọc entry theo đúng version đó.
- Nếu trong lúc dừng người dùng hay bước khác đổi entry mà change set dựa vào, luật stale-change báo lỗi lúc commit, như A2. Lượt đầu sau khi chạy tiếp nhận thêm một dòng hệ thống liệt kê entry đã đổi, để model kiểm tra lại bằng tool đọc.

### 5.3 Theo tình huống (sau A3)

| Tình huống | Kết quả |
|---|---|
| Dừng ở `ask_user`, trả lời sau vài giờ | Các task cũ trả kết quả đã lưu, một lần gọi model mới; prompt cache đã hết hạn nên lượt này tính giá input đầy đủ |
| Process chết sau khi `call_model` xong, trước khi chạy tool | Chạy lại thread dùng response đã lưu, chạy tool; không gọi lại model |
| Process chết giữa các call ghi của một lô | Change set chưa được lưu (L3); chạy lại áp lại cả lô trên `ChangeSet` dựng lại, nên không ghi hai lần |
| Process chết sau commit, trước checkpoint | Như A3 mục 6.1: `StepExecution` thấy khóa đã `succeeded` và trả `state_update` đã lưu |
| Người dùng hủy run giữa loop | Bước bị bỏ, không commit |
| Retry từ bước k (run mới) | Run mới là thread mới, chạy bước k từ đầu; kết quả task của run cũ không được đọc lại, vì retry là để chạy lại bước |

Trước A3 (executor hiện tại, không checkpointer): task chạy như hàm thường, mọi tình huống trên chạy lại bước từ đầu, và role không có `ask_user`.

## 6. Tiết kiệm lần gọi model

| Biện pháp | Tác dụng |
|---|---|
| Nhiều tool call trong một response ([03](03-tools-design.md#45-nhiều-tool-call-trong-một-lượt) mục 4.5); prompt dặn gửi các thay đổi độc lập cùng lúc | Số lượt theo số vòng sửa, không theo số item |
| `step_submit` gửi được trong cùng response với các call ghi cuối; nếu còn lỗi, loop chạy tiếp, nếu không thì kết thúc | Bớt một lượt chỉ để nộp |
| Context đầu bước chứa sẵn dữ liệu mà role chắc chắn cần (công thức context của role, [04](04-context-design.md) mục 6); tool đọc chỉ dùng cho phần thêm | Bớt các lượt chỉ để đọc |
| Luật cục bộ chạy ngay ở từng call ghi, luật toàn cục chạy ở `step_submit`; mọi lỗi của một lô trả cùng lúc | Model sửa mọi lỗi trong một lượt |
| Lỗi schema của tool call trả về dưới dạng `tool_result` có lỗi, không thành một lần gọi lại riêng | Bỏ vòng retry parse của cách hiện tại |
| Danh sách message chỉ thêm vào, không sửa; tool và phần System cố định trong bước | Prompt cache dùng lại được giữa các lượt |
| Khi còn một lượt trong giới hạn `max_turns`, harness thêm một dòng hệ thống yêu cầu nộp ngay | Loop không kết thúc vì hết lượt mà chưa nộp |
| Chạy lại sau dừng hay chết đọc kết quả task đã lưu | Không trả phí lần nữa cho lượt đã xong |
| Role có output nhỏ giữ một lần gọi (mục 7) | Không trả chi phí của loop khi không có lợi |

## 7. Kiểu bước của từng role

| Role | Kiểu bước | Hỏi người dùng |
|---|---|---|
| planner | loop ngắn (mặc định 22 lượt, tham số `planner_max_turns`) | `ask_user` trước khi viết plan, sau khi đọc quyết định bằng `decisions_overview`; đã thay `PlannerQuestionsOutput` và node `checkpoint_plan` |
| intent_router | loop ngắn (mặc định 30 lượt, tham số `intent_router_max_turns`) | `ask_user` khi message không rõ và quyết định của người dùng chưa trả lời; đã thay trường `questions` của `IntentDirectiveOutput` và node `ask_message`. Không hỏi khi planner làm, vì planner tự hỏi |
| persona_generator | loop (mặc định 40 lượt, tham số `persona_generator_max_turns`) | `ask_user` sau khi đọc quyết định bằng `decisions_overview`, ở các lượt đầu và khi gặp chỗ trống; đã thay `PersonaQuestionsOutput` và node `ask_personas`. Mỗi persona được ghi bằng `change_add_persona`; persona bị bỏ được ghi bằng `change_supersede` |
| analyst | loop | Không hỏi; conflict mà người dùng phải chốt được ghi thành câu hỏi mở của analysis, và requirement engineer hỏi |
| requirement_engineer | loop | `ask_user` sau khi đọc quyết định bằng `decisions_overview`, ở các lượt đầu và khi gặp chỗ trống; đã thay `SpecificationQuestionsOutput` và node `ask_spec` |
| backlog_manager, validator, stakeholder_miner, corpus_builder | loop | Không hỏi |
| interviewer, persona_agent | một lần gọi mỗi lượt phỏng vấn | Không hỏi |
| assistant | loop (đã có) | Không hỏi; chuyển sang `AgentLoop` sau khi có eval, vì assistant đang chọn tool bằng structured output và việc chuyển đổi cách model gọi tool |

Analyst không hỏi vì câu hỏi của nó là về conflict mà spec phải chốt; câu trả lời dành cho requirement engineer, không cho chính analyst ([19](19-run-state.md#3-vấn-đề)). Node `ask_analysis` đã bỏ.

## 8. Kiểm thử

| Mức | Case |
|---|---|
| Unit | `AgentLoop` với `fake_llm`: dừng khi không có tool call, khi `step_submit` hợp lệ, khi hết `max_turns` |
| Unit | `ToolBatchRunner`: tool ghi chạy theo thứ tự viết; link dùng được `ref` của item thêm trước trong cùng lô; call lỗi không dừng call sau; `step_submit` chạy sau cùng; `ask_user` bên cạnh call khác bị từ chối (`AskAlone`) |
| Unit | Áp lại các call ghi trên cùng snapshot cho cùng `ChangeSet` |
| Integration | Graph có checkpointer: dừng ở `ask_user`, trả lời, chạy tiếp; bản nháp phản ánh câu trả lời; số lần gọi `fake_llm` bằng số lượt mới |
| Integration | Node ném lỗi sau lượt k; chạy lại thread: không lượt nào tới k bị gọi lại, kết quả commit giống lần chạy không lỗi |
| Integration | Đổi entry trong lúc dừng: lượt đầu sau khi chạy tiếp có dòng báo entry đã đổi; commit báo stale nếu change set dựa vào entry đó |
| Eval | Số lượt, số tool call, token vào và ra của mỗi bước so với baseline một lần gọi ([06](06-evaluation-loop.md)) |

Hai script thử ở [design review](21-design-review.md) mục 3.1 là mẫu cho hai case integration đầu.

## 9. Kế hoạch

| Thứ tự | Việc | Phụ thuộc |
|---|---|---|
| 1 | `AgentLoop`, `ToolBatchRunner`; chuyển `run_search_loop` của corpus builder sang `AgentLoop` (hàm gọi model là hàm thường). Đã làm | Không |
| 2 | `ChangeSet` và tool ghi; pilot analyst theo D-T1 của [03](03-tools-design.md#10-điểm-cần-quyết-định). Đã làm | Bước 1 |
| 3 | Các role còn lại theo thứ tự của [03](03-tools-design.md#6-tool-của-từng-role) mục 6. Đã làm cho requirement engineer, backlog manager, planner, intent router, persona generator, validator và stakeholder miner. Interviewer và persona agent giữ một lần gọi mỗi lượt phỏng vấn theo thiết kế ([03](03-tools-design.md#6-tool-của-từng-role) mục 6), vì graph đã lặp theo lượt; việc còn lại của hai role này là đọc transcript bằng tool thay cho phần đuôi 8 message cố định | Kết quả eval của bước 2 |
| 4 | Giữ kết quả của lời gọi model và của call đọc cho lần chạy lại của bước. Đã làm, khác với thiết kế: thay cho `@task` với durability `sync`, middleware `Replay` giữ kết quả trong store của LangGraph (bộ nhớ, file SQLite riêng hoặc bảng riêng trong Postgres), và graph của agent không lưu state vào checkpointer của graph cha (`checkpointer=False`). Thử với model giả cho thấy agent lồng trong node mà lưu state với durability `sync` thì tạo 215 KB checkpoint cho 6 lượt, còn với `exit` thì process bị dừng đột ngột phải gọi lại mọi lượt. Ngoài ra, serializer của checkpointer chỉ dựng lại các class đã đăng ký, nên bài đã nộp và artifact của tool trở lại dưới dạng dict. Store của `Replay` bao cả lỗi bằng exception lẫn process bị dừng, và `interrupt()` trong tool của agent vẫn dừng run và nhận câu trả lời khi resume. Corpus builder giữ lời gọi model, lượt chấm trang và lượt tìm web; tool tìm của nó không có cờ `recorded` vì nó gom trang trong lúc chạy, nên khi chạy lại nó gom lại từ kết quả tìm đã giữ | A3 |
| 5 | `ask_user` qua `interrupt()` cho planner, rồi persona generator, requirement engineer, intent router; bỏ task hỏi riêng và node `ask_*` tương ứng. Đã làm cho cả bốn role | Bước 4; sổ quyết định ([19](19-run-state.md#8-kế-hoạch) bước 2) |
| 6 | Chuyển `AgentLoop` sang `create_agent` của LangChain với middleware riêng (`LoopContext`, `WrittenOrder`, `HandIn`, `AskAlone`, `ToolCallChecks`, `Narration`, `AgentLimits`, `Replay`), sau ba spike với model giả ([target architecture](07-target-architecture.md) mục 7). Agent chạy với `checkpointer=False` và durability `exit`. Đã làm | Bước 4 |

## 10. Checklist

- [x] Lần chạy lại của bước lấy lại câu trả lời của model và kết quả của tool có `recorded` từ `CallStore`
- [x] Key của request không chứa id ngẫu nhiên của message, nên lần chạy lại gửi đúng request cũ
- [x] Chạy tiếp sau khi dừng hay chết không gọi lại model cho lượt đã xong
- [ ] `ChangeSet` dựng lại bằng cách áp lại call ghi cho cùng kết quả
- [ ] Không entry nào được ghi trước transaction cuối của bước
- [x] Tool ghi chạy tuần tự theo thứ tự model viết
- [x] Channel của state không chứa message của loop (agent chạy với `checkpointer=False`)
- [ ] Số lượt và token của mỗi role được đo so với baseline trước khi chuyển role đó
