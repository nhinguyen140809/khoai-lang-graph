# 19. Run state và quyết định của người dùng

- **Nội dung:** cách code hiện tại dựng state của một run, các chỗ thiếu hoặc sai, tài liệu nào đã mô tả phần này và mô tả đúng đến đâu, và thiết kế đích cho state cùng sổ quyết định của người dùng.
- **Trạng thái:** bản nháp. Ba đề xuất ở mục 6 về quyết định của người dùng đã được duyệt về hướng, implement sau.
- **Ngày:** 2026-12-16.

## Mục lục

1. [Phạm vi và căn cứ](#1-phạm-vi-và-căn-cứ)
2. [Hiện trạng: ba đường dựng state](#2-hiện-trạng-ba-đường-dựng-state)
3. [Vấn đề](#3-vấn-đề)
4. [Tài liệu đã có](#4-tài-liệu-đã-có)
5. [Thiết kế: phân loại dữ liệu và StateAssembler](#5-thiết-kế-phân-loại-dữ-liệu-và-stateassembler)
6. [Thiết kế: sổ quyết định của người dùng](#6-thiết-kế-sổ-quyết-định-của-người-dùng)
7. [Kiểm thử](#7-kiểm-thử)
8. [Kế hoạch](#8-kế-hoạch)
9. [Checklist](#9-checklist)

## 1. Phạm vi và căn cứ

Tài liệu này xét `REState` (`modules/workflow/requirements_engineering/state.py`), ba hàm dựng state trong `features/runs/executor.py` (`_started_state`, `_resumed_state`, `_retried_state`) và các hàm của node đọc lại câu trả lời của người dùng (`_decisions_of`, `_directive_for`, `_may_ask` trong `nodes.py`).

Căn cứ thiết kế:

- Quyết định A3 ở [target architecture](07-target-architecture.md#6-quyết-định-a3-nơi-lưu-state-của-run): state của run chỉ giữ thông tin điều khiển; dữ liệu domain và ký ức nằm trong database của hệ thống.
- Bảng loại ký ức ở [agent memory](13-agent-memory.md#3-các-loại-ký-ức): quyết định của người dùng là semantic memory, có độ tin cậy cao nhất.
- Task brief ở [context design](04-context-design.md#3-task-brief-một-nguồn-cho-chỉ-thị-của-bước): một nguồn cho chỉ thị của bước.
- Version của state ở [version changes](17-version-changes.md): `state_schema_version` và upcaster.

Mọi khẳng định ở mục 2 và 3 lấy từ việc đọc code tại commit `d0c526f83`. Các điểm chưa chạy thử được ghi rõ.

## 2. Hiện trạng: ba đường dựng state

| Đường vào | Hàm | State bắt đầu từ |
|---|---|---|
| Run mới (message đầu hoặc message sau) | `_started_state` | `make_initial_state` với mọi danh sách rỗng; `initial_intent` đọc lại từ message đầu của project; run sau thêm tham chiếu đến tài liệu hiện có (`_project_refs`) và `start_at = "intent_router"` |
| Chạy tiếp sau review | `_resumed_state` | State đã lưu của bước có interrupt, cộng một `CheckpointOutcome` mới có feedback và câu trả lời dạng văn bản |
| Retry từ một bước | `_retried_state` | State đã lưu của bước đứng trước bước được chọn, có thể thuộc run trước; khi không có bước trước thì như run mới |

Câu trả lời của người dùng cho câu hỏi của agent đi theo hai đường:

- Câu hỏi của planner, intent router và requirement engineer: ba role này hỏi bằng tool `ask_user` trong loop của mình; câu trả lời là kết quả của lần gọi tool và được ghi vào sổ quyết định (mục 6). Node `checkpoint_plan`, `ask_message` và cách ghép câu trả lời vào `initial_intent` hoặc vào message đã bỏ.
- Câu hỏi trước một review (`ask_personas`; `ask_analysis` và `ask_spec` đã bỏ, xem mục 6): câu trả lời thành các dòng `- <câu hỏi>: <câu trả lời>` trong `feedback` của `CheckpointOutcome`. `_decisions_of` gom các dòng này, bỏ dòng trùng bằng so sánh chuỗi, và đưa vào chỉ thị của interviewer, requirement engineer và backlog manager.

Câu hỏi và câu trả lời cũng được lưu bền trong database: `interrupts.questions_json` và `human_decisions.answers_json`. Không node nào đọc lại hai bảng này.

## 3. Vấn đề

| # | Vấn đề | Bằng chứng | Hệ quả |
|---|---|---|---|
| S1 | Run sau không mang theo câu trả lời của run trước | `_started_state` khởi tạo `checkpoint_outcomes=[]`; `initial_intent` đọc lại từ message đầu nên phần `Clarifications` của run trước mất; `_may_ask` chỉ xét câu trả lời "in this run" | Planner được phép hỏi lại cùng câu hỏi ở run sau; các agent sau không biết người dùng đã quyết định gì, trừ phần đã được viết vào tài liệu |
| S2 | Agent đặt câu hỏi không nhận câu trả lời trước của chính câu hỏi đó | `_decisions_of` chỉ được gọi cho interviewer, requirement engineer và backlog manager; analyst chỉ nhận `_directive_for(checkpoint_analysis)`; persona generator không nhận nguồn nào trong hai nguồn này | Khi analyst hoặc persona generator làm lại trong cùng run, chúng có thể hỏi lại câu đã được trả lời. Chưa chạy thử để xác nhận |
| S3 | Câu trả lời là văn bản tự do | Dòng `- <câu hỏi>: <câu trả lời>` không có key câu hỏi, role hỏi, run và thời điểm; trùng lặp xét bằng chuỗi | Code không kiểm tra được "đã hỏi chưa"; việc không hỏi lại dựa hoàn toàn vào model |
| S4 | Retry và run mới bắt đầu từ hai state khác nhau cho cùng một điểm | Retry bước đầu của một run sau dùng state cuối của run trước, gồm `checkpoint_outcomes` và `human_feedback` của run đó; run mới thì bắt đầu rỗng | Cùng một message cho kết quả khác nhau tùy cách bắt đầu run |
| S5 | `human_feedback` trái với state schema | Schema của definition ghi `human_feedback` là danh sách uuid của quyết định; executor ghi văn bản feedback vào đó; API trả các giá trị này ở `GET /runs/{id}/steps/{step_id}/state` | Client đọc theo schema nhận dữ liệu sai kiểu. Không node nào đọc trường này |
| S6 | `initial_intent` bị viết lại | Comment của `REState` ghi nhóm "run inputs, set before the graph runs and never rewritten"; `_settle_asked_idea` ghép thêm câu trả lời vào trường này. **Đã sửa** bằng hỏi trong loop: planner và intent router hỏi bằng `ask_user` và nhận câu trả lời là kết quả của tool, không ghép vào state; cột bằng chứng mô tả code trước khi sửa | Idea gốc và câu trả lời trộn vào một chuỗi; không tách được để hiển thị hay để agent biết đâu là câu trả lời |
| S7 | Transcript đã xóa vẫn vào state | Truy vấn transcript trong `_project_refs` không lọc `deleted_at`; `read_artifact` của sink thì có lọc | Run sau có thể tham chiếu đến transcript đã xóa |
| S8 | Kiểu của state chỉ được ép, không được kiểm tra | State đã lưu được đọc bằng `cast("REState", _loads(...))`; không có `state_schema_version` | Một state lưu từ phiên bản code trước thiếu trường sẽ gây `KeyError` giữa run thay vì lỗi rõ khi nạp |
| S9 | Hai nguồn cho danh sách trường của state | `REState` viết tay; `state_schema` trong definition là JSON riêng. Test chỉ kiểm tra giá trị trả qua API là tập con của schema | Thêm trường ở một nơi mà quên nơi kia không bị phát hiện |
| S10 | Kênh điều khiển và dữ liệu workflow nằm chung một dict | `start_at`, `interrupt_payload`, `review_briefs`, `run_config` nằm cạnh các tham chiếu tài liệu | Khó áp dụng A3 (state chỉ giữ thông tin điều khiển) và khó biết trường nào được hiển thị cho người dùng |
| S11 | Câu trả lời của `ask_personas` và `ask_spec` không tới agent đã hỏi. **Đã sửa** bằng hỏi trước khi viết (definition v2, bước 1b ở mục 8); cột bằng chứng mô tả code trước khi sửa | Câu hỏi là field `review.questions` của output, nên chỉ được hỏi sau khi bản nháp đã viết xong. Sau khi trả lời, run đi thẳng tới review; câu trả lời của `ask_personas` chỉ tới interviewer (`_ask_interviewer`), câu trả lời của `ask_spec` tới backlog manager, và requirement engineer chỉ đọc khi bị làm lại | Người dùng chọn "thêm một người được phỏng vấn" rồi duyệt thì không persona nào được thêm; chọn khác giả định của spec rồi duyệt thì spec giữ giả định cũ còn backlog theo câu trả lời, hai tài liệu mâu thuẫn. Kết luận từ việc đọc code, chưa chạy thử. `ask_analysis` không có lỗi này: câu hỏi của analyst là về conflict mà spec chốt, và requirement engineer ghi kết quả vào `resolutions` |

`iteration_count` về 0 ở mỗi run mới. Đây là giới hạn số vòng theo từng run và có vẻ là chủ ý; tài liệu chưa ghi điều này.

## 4. Tài liệu đã có

| Tài liệu | Nội dung về run state | Đánh giá |
|---|---|---|
| [`../runtime.md`](../runtime.md) mục 2 và mục retry | `initial_intent` mang message đầu; retry chạy từ checkpoint đã lưu trước bước | Đúng với code; không nói run sau mang theo gì khác ngoài tài liệu |
| [`../target-design.md`](../target-design.md) | Một dòng: `StateAssembler` dựng `REState` khởi tạo và state resumed, theo pattern Builder | Đúng hướng nhưng chỉ có tên; chưa có quy tắc nào về nội dung |
| [07 target architecture](07-target-architecture.md) mục 6 (A3) | Checkpointer giữ state điều khiển, database giữ dữ liệu domain và ký ức | Đúng; chưa liệt kê trường nào là điều khiển |
| [04 context design](04-context-design.md) mục 3 | `Directive` có `source` và `consumed_by_step_id`; task brief có dòng "Quyết định đã có của người dùng" | Hướng đúng, nhưng dòng đó vẫn lấy từ `_decisions_of`, tức là từ state của run, nên không giải quyết S1 |
| [13 agent memory](13-agent-memory.md) mục 3 | Quyết định của người dùng là semantic memory trong database | Đúng; chưa có thiết kế lưu và đọc |
| [17 version changes](17-version-changes.md) | `state_schema_version`, upcaster, fixture checkpoint | Đúng và giải quyết S8 khi được implement |
| `../definition-driven-graph.md` | Bản nháp riêng của nhóm | Không xét ở đây |

Phần còn thiếu trong tài liệu: danh sách trường của state theo loại, quy tắc ba đường vào phải cho cùng một state, và nơi lưu quyết định của người dùng. Mục 5 và 6 bổ sung các phần này.

## 5. Thiết kế: phân loại dữ liệu và StateAssembler

### 5.1 Phân loại dữ liệu của một run

| Loại | Trường | Nơi lưu | Còn ở run sau |
|---|---|---|---|
| Đầu vào cố định của run | `project_id`, `run_config`, `first_run`, `initial_intent` (chỉ message đầu, không ghép thêm) | State | Không; dựng lại từ project |
| Tham chiếu tài liệu | `elicitation_plan`, `research_corpus`, `interview_transcripts`, `validation_report` | State | Dựng lại từ phiên bản hiện hành của các tài liệu trong project. State không giữ danh sách item: bước đọc item của project khi chạy |
| Điều khiển của run | `start_at`, `routed_target`, `response_*_status`, `interrupt_payload`, `heard_personas`, `interview_turn`, `interviewer_stop`, `iteration_count`, `current_stage`, `status`, `error` | State | Không |
| Bản ghi review của run | `checkpoint_outcomes` (option và id của quyết định), `review_briefs` | State | Không; nội dung nằm trong database |
| Quyết định của người dùng | Câu hỏi, câu trả lời, ai hỏi, khi nào | Database (mục 6) | Có |
| Chỉ thị | `Directive` | Database ([04](04-context-design.md#3-task-brief-một-nguồn-cho-chỉ-thị-của-bước)) | Có đến khi được tiêu thụ |

Theo bảng này, `human_feedback` bị bỏ khỏi state: feedback là một `Directive` có `source = review_feedback`, và câu trả lời là quyết định ở mục 6. `CheckpointOutcome.feedback` chỉ còn id của `human_decisions`.

### 5.2 StateAssembler

`StateAssembler` theo pattern Builder, như `target-design.md` đã đặt tên, với một quy tắc thêm: ba đường vào dùng chung một bước nạp phần dữ liệu cần mang qua các run.

| Method | Việc |
|---|---|
| `for_new_run(project, message)` | `base(project)`, rồi `start_at = "intent_router"` |
| `for_resume(interrupt, decision)` | State của bước có interrupt, thêm `CheckpointOutcome` gồm option và id quyết định; câu trả lời được ghi vào sổ quyết định (mục 6), không vào state |
| `for_retry(step)` | State đã lưu trước bước; nếu bước trước thuộc run khác thì dùng `base(project)` như run mới, để retry và run mới bắt đầu giống nhau (S4) |
| `base(project)` (riêng) | `make_initial_state`, tham chiếu tới phiên bản hiện hành của các tài liệu chưa bị xóa (S7) |

Quyết định của người dùng không nằm trong state nên không cần mang qua run: `ContextBuilder` đọc sổ quyết định khi dựng brief của từng bước.

### 5.3 Kiểu và kiểm tra state

- Một nguồn cho danh sách trường (S9): `REState` giữ làm kiểu trong code, và một test so tập trường của `REState` với `state_schema` của definition hiện tại, cộng danh sách kênh điều khiển được khai báo là không hiển thị.
- Nạp state đã lưu qua một hàm `load_state(raw)` thay cho `cast` (S8): kiểm tra trường bắt buộc, đọc `state_schema_version` và chạy upcaster theo [17](17-version-changes.md).
- Tách kênh điều khiển (S10) làm sau, cùng lúc với checkpointer của A3, vì khi đó LangGraph giữ state điều khiển và database giữ phần còn lại.

## 6. Thiết kế: sổ quyết định của người dùng

Ba đề xuất đã được duyệt về hướng; mục này ghi thiết kế, và đoạn "Đã làm" dưới đây ghi phần đã implement cùng các điểm khác thiết kế.

**Đã làm.** Đề xuất 1 và 2 đã có; đề xuất 3 bỏ theo quyết định ngày 2026-12-27 (mục 6.3):

- Port `DecisionLedger` (`entries_of_project(run_id)`) và kiểu `DecisionLedgerEntry` nằm trong `workflow/application/ports.py`. Adapter `SqlDecisionLedger` trong `runs/infrastructure/stores/decision_ledger_reader.py` đọc `interrupts` nối `human_decisions` của mọi run trong project, chỉ lấy quyết định do người dùng đưa ra (`decided_by` khác null) và chỉ lấy câu hỏi có `source` là `agent`. Walk nhận adapter qua `RunContext.decision_ledger`.
- Mục của sổ giữ cả câu hỏi (cùng các lựa chọn) và câu trả lời gốc; `step/decision_ledger.py` viết các câu trả lời còn hiệu lực thành dòng `- <key>: <câu hỏi> <câu trả lời>`, câu để trống lấy giá trị mặc định. `asked_by` chỉ giữ node của interrupt, vì role của agent suy ra được từ node.
- `TaskBrief.decisions` đọc sổ khi run có sổ: lời người dùng viết ở review mới nhất (trường `user_words` mới của `CheckpointOutcome`, để câu trả lời không xuất hiện hai lần), rồi các dòng của sổ. Run không có sổ, như test gọi node trực tiếp, vẫn đọc từ `checkpoint_outcomes`. Planner chuyển từ `feedback` sang `decisions`; persona generator, analyst, requirement engineer, interviewer và backlog manager đã đọc `decisions` từ trước. Intent router đọc sổ qua input mới `decisions` của prompt 6.
- Khoá của sổ là `key` mà agent đã đặt cho câu hỏi (dạng `snake_case`), không thêm trường `topic`. Output có câu hỏi dạng structure giữ nguyên tới khi role chuyển sang tool `ask_user`; khi đó `topic` (hoặc `key`) là tham số của tool.
- Luật "không hỏi lại" không nằm trong `_asking.v2.md`, vì đổi topic common buộc phải tăng version của năm prompt mà eval đã chạy. Luật nằm trong đoạn mở đầu của sổ (`_decision_ledger.v1.md`), là phần của chỉ thị chỉ xuất hiện khi sổ có câu trả lời; với intent router, luật nằm trong mục Rules của prompt 6, vì router coi nội dung trong thẻ dữ liệu là dữ liệu. Luật yêu cầu dùng lại `key` cũ khi phải hỏi lại và nêu điều đã đổi.
- Requirement engineer (loop) đọc sổ bằng hai read tool có ghi lại như các read khác: `decisions_overview` liệt kê câu trả lời còn hiệu lực, `decisions_read` đọc câu hỏi, lựa chọn và mọi câu trả lời theo `key`. Chỉ thị của bước chỉ còn lời người dùng viết ở review (`TaskBrief.user_words`), vì quyết định đã đọc bằng tool. Agent hỏi bằng `ask_user`, và câu trả lời vào sổ cho các bước sau. Các role còn gọi model một lần vẫn nhận sổ trong brief.
- `_may_ask` giữ điều kiện theo run. Agent ở run sau vẫn được hỏi, nhưng vòng hỏi đọc sổ trong chỉ thị nên không hỏi lại câu đã có; chặn hẳn vòng hỏi khi sổ có câu trả lời sẽ chặn cả câu hỏi mới của run sau.

### 6.1 Đề xuất 1: sổ quyết định ở cấp project

Sổ quyết định là danh sách dựng từ hai bảng đã có, `interrupts` và `human_decisions`, không thêm bảng. Mỗi mục gồm:

| Trường | Nguồn |
|---|---|
| `question_key` | Key chủ đề của câu hỏi (mục 6.3) |
| `question` | `prompt` của câu hỏi trong `interrupts.questions_json` |
| `answer` | Câu trả lời trong `human_decisions.answers_json`; câu để trống ghi là giá trị mặc định đã được chấp nhận, như `review.describe_answers` đang làm |
| `asked_by` | Node của interrupt và role của agent đã viết câu hỏi |
| `run_id`, `decided_at` | Interrupt và quyết định |
| `superseded` | Đúng khi một câu trả lời sau có cùng `question_key` |

Thứ tự đọc là mới nhất trước; mỗi `question_key` chỉ lấy câu trả lời còn hiệu lực. Truy vấn nằm trong module `runs` và được đưa ra qua facade của module, theo luật facade của module ở [`target-design.md`](../target-design.md).

### 6.2 Đề xuất 2: mọi role đặt câu hỏi đều nhận sổ quyết định

`ContextBuilder` đưa sổ quyết định vào brief của mọi role có thể đặt câu hỏi (planner, persona generator, analyst, requirement engineer, intent router) và của các role dùng câu trả lời (interviewer, requirement engineer, backlog manager). Dòng "Quyết định đã có của người dùng" trong task brief của [04](04-context-design.md#32-thiết-kế) đổi nguồn từ `_decisions_of` sang sổ này.

Prompt của các role đặt câu hỏi thêm một luật: không hỏi lại câu có trong sổ; khi tình huống đã đổi và cần hỏi lại, câu hỏi phải nêu lý do. Luật này thuộc topic `asking` của common settings, nên là `_asking.v2.md`.

`_may_ask` đổi điều kiện từ "đã trả lời trong run này" sang "sổ quyết định chưa có câu trả lời cho các câu hỏi về plan".

### 6.3 Đề xuất 3: code bỏ câu hỏi trùng

**Bỏ, 2026-12-27.** Hai câu hỏi khác chữ, khác `key` có thể cùng nghĩa, và code so khớp theo key không nhận ra trường hợp này. Do đó việc xét một câu hỏi đã được hỏi hay chưa thuộc về agent: agent đọc sổ bằng read tool trước khi hỏi, và `ask_user` chỉ hỏi, không tra sổ ([03 tools design](03-tools-design.md#54-hỏi-người-dùng-bằng-tool)). Phần dưới đây giữ lại đề xuất ban đầu.

`review.py`, nơi đã lọc câu hỏi của agent theo luật về số lượng và độ dài, bỏ thêm mọi câu hỏi có `question_key` đã có câu trả lời còn hiệu lực trong sổ, và ghi log số câu bị bỏ. Như vậy ràng buộc "không hỏi lại" được code bảo đảm, không chỉ dựa vào chỉ dẫn trong prompt.

Để lọc được, mỗi câu hỏi của agent cần một key chủ đề ổn định. Output model của câu hỏi (`review.questions` của analyst, `questions` của intent router, `PlannerQuestionsOutput`, `PersonaQuestionsOutput` và `SpecificationQuestionsOutput`) thêm trường `topic`, là một chuỗi ngắn dạng `snake_case` do agent đặt, ví dụ `booking_approval`. Agent đọc sổ nên dùng lại được `topic` đã có. Hai câu hỏi khác chữ nhưng cùng `topic` được coi là trùng.

Khi role chuyển sang loop, `topic` là tham số của tool `ask_user`, và việc tra sổ diễn ra ngay trong tool ([03 tools design](03-tools-design.md#54-hỏi-người-dùng-bằng-tool)); việc lọc ở `review.py` chỉ dùng cho output hiện tại.

**Trade-off.** `topic` do model đặt nên có thể không ổn định giữa các lần gọi. Biện pháp là đưa danh sách `topic` đã dùng vào brief và đo tỷ lệ câu hỏi bị bỏ trong eval; nếu tỷ lệ trùng mà không bị bắt còn cao, cân nhắc so khớp ngữ nghĩa bằng embedding.

## 7. Kiểm thử

| Mức | Case |
|---|---|
| Unit | Sổ quyết định dựng đúng từ interrupt và quyết định; câu trả lời sau đè câu trước cùng `key`; câu để trống ghi giá trị mặc định |
| Unit | `StateAssembler.for_retry` của bước đầu một run sau cho cùng state với `for_new_run` (S4) |
| Unit | `base(project)` không tham chiếu transcript đã xóa (S7) |
| Unit | Tập trường của `REState` bằng `state_schema` cộng các kênh điều khiển (S9) |
| Integration | Run 1 trả lời câu hỏi về plan; run 2 đi lại qua planner và không hỏi lại câu đó (S1) |
| Integration | Run sau đọc câu trả lời mà requirement engineer nhận bằng `ask_user` ở run trước (S2) |
| Eval | Tỷ lệ câu hỏi trùng trên bộ task nhiều run |

## 8. Kế hoạch

| Thứ tự | Việc | Phụ thuộc |
|---|---|---|
| 1 | Sửa S5 (bỏ `human_feedback` khỏi state, sửa schema) và S7 (lọc `deleted_at`) | Không; sửa được ngay |
| 1b | Sửa S11 trên kiến trúc hiện tại: persona generator và requirement engineer hỏi trước khi viết, theo mẫu của planner. Khi bước hỏi (node `ask_*`) đang bật và chưa được trả lời trong run, agent gọi một task hỏi với output nhỏ (`PersonaQuestionsOutput`, `SpecificationQuestionsOutput`). Nếu có câu hỏi, run sang `ask_personas` hoặc `ask_spec`, rồi quay lại agent để viết bản nháp theo câu trả lời; nếu không có, agent viết ngay. Khi bước hỏi tắt, agent không gọi model thêm lần nào. Review của hai bản nháp này không còn câu hỏi. Persona generator ghi version mới của catalog khi project đã có catalog. Đã làm trong definition v2. Phần của requirement engineer sau đó chuyển sang `ask_user` trong loop, và `ask_spec` đã bỏ | Cạnh mới trong definition v2 |
| 2 | Sổ quyết định (6.1) và đưa vào brief của các role đặt câu hỏi (6.2) | `ContextBuilder` và task brief của [04](04-context-design.md) |
| 3 | Bỏ: agent tự xét câu hỏi trùng sau khi đọc sổ bằng tool (6.3) | |
| 4 | `StateAssembler` gom ba đường vào (5.2), sửa S4 và S6 | Tách `executor.py` theo `target-design.md` |
| 5 | `load_state` và upcaster (5.3) | [17 version changes](17-version-changes.md) |
| 6 | Tách kênh điều khiển (S10) | Checkpointer của A3 |

## 9. Checklist

- [ ] `human_feedback` không còn trong state; `CheckpointOutcome` chỉ giữ option và id quyết định
- [ ] Truy vấn transcript của `_project_refs` lọc `deleted_at`
- [x] Sổ quyết định dựng từ `interrupts` và `human_decisions`, khoá là `key` của câu hỏi
- [x] Mọi role đặt câu hỏi nhận sổ quyết định: role gọi một lần trong brief, role dạng loop qua `decisions_overview` và `decisions_read`
- [ ] `initial_intent` chỉ chứa message đầu
- [ ] Retry bước đầu của run sau cho cùng state với run mới
- [ ] Test so `REState` với `state_schema`
- [ ] State đã lưu được nạp qua `load_state`
