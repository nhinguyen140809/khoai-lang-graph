# 13. Ký ức của agent và lịch sử trò chuyện

- **Loại tài liệu:** thiết kế, bản nháp chưa duyệt chung.
- **Nội dung:** cách agent nhớ việc đã làm, biết việc của agent khác theo role, và cách hội thoại dài được rút gọn.
- **Quan hệ:** bổ sung cho [context design](04-context-design.md) (cách dựng context) và dựa trên quyết định A3 của [target architecture](07-target-architecture.md): checkpointer của LangGraph giữ state điều khiển, database của hệ thống giữ dữ liệu domain và memory.
- **Trạng thái:** đã có trong code: recap của bước (mục 4), phạm vi recap theo role (mục 5), bản tóm tắt của phỏng vấn, của recap và của thread (mục 6). Chưa làm: lý do `comment` và comment đã trả lời trong recap, vì hệ thống chưa có comment. Bảng ở mục 2 ghi lại hiện trạng trước khi làm.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Căn cứ](#1-căn-cứ)
- [2. Hiện trạng và hành vi sai](#2-hiện-trạng-và-hành-vi-sai)
- [3. Các loại ký ức](#3-các-loại-ký-ức)
- [4. Recap của bước: ký ức về việc mình đã làm](#4-recap-của-bước-ký-ức-về-việc-mình-đã-làm)
- [5. Agent biết gì về việc của agent khác](#5-agent-biết-gì-về-việc-của-agent-khác)
- [6. Lịch sử trò chuyện và compaction](#6-lịch-sử-trò-chuyện-và-compaction)
- [7. Lưu trữ, safe point và chạy tiếp](#7-lưu-trữ-safe-point-và-chạy-tiếp)
- [8. Thay đổi dữ liệu](#8-thay-đổi-dữ-liệu)
- [9. Kiểm thử](#9-kiểm-thử)
- [10. Kế hoạch](#10-kế-hoạch)
- [11. Checklist](#11-checklist)

## 1. Căn cứ

- Report chương 2 (Parts of an Agent, theo Wang et al.): memory là phần giúp agent "recall what it did and observed before".
- Report chương 5 (Workflow, Agents and Their Material): "the instructions of its role are its profile, and this material is its memory"; mỗi agent chỉ nhận material mà việc của nó cần; bảng "Material of Each Agent" đặt giới hạn cho persona agent, validator, interviewer và các bước còn lại.
- Report chương 5 (Behavior): kết quả của một bước lưu trong một transaction; điểm giữa hai bước, khi mọi dữ liệu do bước trước ghi đã được lưu, là một safe point; message, comment và lệnh hủy có hiệu lực tại safe point.
- Khung phân loại ký ức của agent (CoALA, Sumers et al. 2023): working, episodic, semantic, procedural. Mục 3 dùng khung này.

## 2. Hiện trạng và hành vi sai

| Chỗ | Hiện trạng (code trên `main`) | Hành vi sai |
|---|---|---|
| Ghi chú của bước | `run_steps.notes_json` lưu ghi chú của bước, chỉ để hiện cho người dùng | Lần chạy sau của cùng role không biết lần trước đã làm gì, vì sao, còn dở việc gì; rework có thể làm lại hoặc làm ngược điều đã quyết |
| Kết quả của bước | `run_steps.produced_json` lưu danh sách item tạo ra | Không ai đọc lại khi dựng context |
| Lịch sử chat của assistant | `features/assistant/service.py`: 8 message gần nhất (`runs.message_history.max_messages`), mỗi message cắt ở 300 ký tự | Mất hẳn phần trước message thứ 8; message dài bị cắt giữa chừng; người dùng nhắc lại điều đã nói thì assistant không biết |
| Lịch sử của router | `features/runs/executor.py`: cũng 8 message, 300 ký tự | Như trên, router định tuyến sai khi yêu cầu dựa vào message cũ |
| Phỏng vấn | Interviewer và persona agent nhận 8 lượt cuối (`runs.message_history.max_interview_messages = 8`) | Hỏi lại câu đã hỏi; persona trả lời mâu thuẫn với lời trước |
| Chỉ thị | Feedback review cũ đưa lại ở mọi lần sau (#136) | Đã xử lý bằng task brief ([context design](04-context-design.md) mục 3) |

Thiết kế cũ coi "lịch sử" là N message gần nhất. N là hằng số, không đo bằng token, và phần bị bỏ không được thay bằng gì. Thiết kế dưới đây thay hoàn toàn cách làm đó.

## 3. Các loại ký ức

Bốn loại memory theo CoALA được định nghĩa ở [agent harness concepts](../../learning/agent-harness-concepts.md#7-state-memory-và-persistence) mục 7. Bảng dưới ánh xạ từng loại vào project.

| Loại (CoALA) | Nghĩa | Ở project này | Nguồn | Ai ghi |
|---|---|---|---|---|
| Working | Thông tin agent đang dùng trong một lần gọi | Context của bước ([context design](04-context-design.md)) | `ContextBuilder` | Code |
| Episodic | Việc đã xảy ra | Recap của bước (mục 4) và lịch sử trò chuyện (mục 6) | `run_steps` và bảng tóm tắt | Code và model |
| Semantic | Điều đã biết | Entry, quyết định của người dùng, glossary | Database của Artifacts | Agent qua ChangeSet, người dùng qua input |
| Procedural | Cách làm | Prompt, definition, tool | File có version | Nhóm phát triển |

Thứ tự tin cậy khi các nguồn khác nhau: quyết định của người dùng, rồi entry hiện hành, rồi recap của bước, rồi bản tóm tắt. Recap và tóm tắt là lời kể lại nên có thể sai; context ghi rõ điều này và hướng dẫn agent kiểm tra lại bằng read tool khi một thông tin trong đó ảnh hưởng tới quyết định.

## 4. Recap của bước: ký ức về việc mình đã làm

### 4.1 Nội dung

Mỗi bước xong để lại một bản ghi recap, lưu trong `run_steps` (mục 8), gồm hai phần:

**Phần do code dựng từ dữ liệu** gồm:

- role và lý do chạy (`start`, `rework`, `message`, `review`, `comment`);
- vòng thứ mấy;
- các chỉ thị đã nhận, mỗi chỉ thị kèm id và nguồn;
- thay đổi đã ghi, rút từ ChangeSet: item tạo mới, item thay bằng `supersedes`, trường lifecycle đổi, link thêm;
- comment đã trả lời.

Recap không ghi trạng thái hay cách tool loop kết thúc: chỉ bước thành công mới để lại recap, nên mọi recap đều có cùng giá trị `succeeded` và `finished`. Hai giá trị đó nằm trong log và trace của bước.

**Phần do model viết**, qua field `notes` có cấu trúc của `StepResult`, gồm lý do của các lựa chọn chính, việc chưa làm và vì sao, và điều cần kiểm tra ở lần sau. Giới hạn độ dài của phần này khai báo trong definition.

Phần do code dựng luôn đúng với dữ liệu, vì nó lấy từ ChangeSet đã lưu. Phần do model viết là ghi chú, không phải sự thật; nó không bao giờ thay cho entry hay quyết định.

### 4.2 Đưa vào task brief

Task brief ([context design](04-context-design.md) mục 3) thêm một phần "Việc bạn đã làm":

1. Lấy recap các bước trước của cùng role trong run, mới nhất trước.
2. Thêm recap của role đó ở các run trước của project, theo số lượng khai báo trong definition (mặc định: run gần nhất).
3. Đo token; phần vượt ngân sách của section được thay bằng bản tóm tắt theo role (mục 6.3), không bị bỏ.
4. Mỗi dòng ghi key và title của item theo luật đặt tên item.

Section này có độ ổn định `STEP` ([context design](04-context-design.md) mục 5), nằm trước dữ liệu làm việc.

## 5. Agent biết gì về việc của agent khác

### 5.1 Luật

Quyền đọc ký ức của agent khác là một phần của material, nên theo bảng "Material of Each Agent" của report và được khai báo trong definition theo role:

| Giá trị `memory.recap_scope` | Nghĩa |
|---|---|
| `own` | Chỉ recap của chính role |
| `upstream` | Recap của chính role và của các role đã ghi những artifact mà role này đọc; danh sách role đó suy ra từ definition (artifact kind mà role đọc và role nào ghi chúng), không liệt kê tay |
| `run` | Recap của mọi role trong run |

Phần ràng buộc của report là danh sách chặn, khai báo trong definition và có test:

- Persona agent: `own` và chỉ cuộc phỏng vấn của chính persona; không nhận recap nào có message hay comment của người dùng.
- Validator: `upstream`, nhưng không nhận phần comment trong recap.
- Interviewer: `upstream`, chỉ các comment được giao.

### 5.2 Đề xuất theo role

| Role | `memory.recap_scope` | Lý do |
|---|---|---|
| planner, corpus_builder, stakeholder_miner, persona_generator | `own` | Đầu chuỗi, không cần việc của role khác ngoài artifact đã có |
| interviewer | `upstream` | Cần biết analyst yêu cầu phỏng vấn lại điều gì |
| persona_agent | `own` | Ràng buộc của report |
| analyst, requirement_engineer, backlog_manager | `upstream` | Cần biết bước trước đã quyết gì và còn dở gì |
| validator | `upstream` | Cần biết bước sửa đã sửa gì, để chỉ check lại phần đổi ([open points review](11-open-points-review.md) R7) |
| intent_router, assistant | `run` | Trả lời người dùng về toàn bộ run; chỉ đọc phần do code dựng, không đọc ghi chú của model, để không truyền lại điều sai |

Quyền của người dùng không đổi những gì agent đọc: agent chạy cho run, không cho một người xem. Người có quyền xem project thấy recap trên giao diện như ghi chú của bước hiện nay.

## 6. Lịch sử trò chuyện và compaction

### 6.1 Ba loại hội thoại

| Hội thoại | Nguồn | Người đọc |
|---|---|---|
| Thread với assistant và router | `messages` của thread | assistant, intent_router |
| Cuộc phỏng vấn của một persona | message của transcript | interviewer, persona_agent |
| Recap của một role | `run_steps` (mục 4) | chính role và role được phép (mục 5) |

### 6.2 Cách dựng

Cùng một cơ chế cho cả ba, đặt ở shared code (`shared/agents/memory.py`), không biết domain:

1. **Phần đuôi nguyên văn**: các phần tử mới nhất, chọn theo ngân sách token, không theo số đếm. Không cắt giữa một message; message dài hơn cả ngân sách đuôi thì giữ phần đầu, thêm dòng báo đã cắt và key để đọc lại.
2. **Bản tóm tắt** của mọi phần tử cũ hơn phần đuôi, nếu có.
3. **Đọc lại theo nhu cầu**: role có read tool đọc được phần tử gốc bằng key (`transcript_read`, `messages_read`), trong phạm vi được phép.

Khi phần không thuộc đuôi và chưa có trong bản tóm tắt vượt một ngưỡng token (khai báo theo loại hội thoại), code tạo bản tóm tắt mới: đầu vào là bản tóm tắt trước và các phần tử từ sau nó tới đầu phần đuôi. Tóm tắt là tăng dần, mỗi lần chỉ thêm phần mới.

### 6.3 Khung tóm tắt

Mỗi loại hội thoại có một prompt tóm tắt với khung cố định, có version như mọi prompt:

| Loại | Khung |
|---|---|
| Thread | Người dùng muốn gì; điều người dùng đã quyết hoặc từ chối; câu hỏi chưa trả lời; việc đã nhờ và kết quả; key của item và message được nhắc |
| Phỏng vấn | Điều persona đã nói theo chủ đề, kèm key message; câu đã hỏi; mâu thuẫn đã thấy. Chủ đề chưa hỏi không nằm trong bản tóm tắt, vì interviewer đã đọc nó trong phần coverage do code dựng |
| Recap role | Việc đã làm theo vòng; quyết định và lý do; việc còn dở |

Quy tắc chung ([context design](04-context-design.md) mục 9A.2): không tóm tắt dữ liệu đọc lại được mà chỉ trỏ tới dữ liệu đó; lời của người dùng đi vào task brief qua chỉ thị, không phụ thuộc bản tóm tắt; bản tóm tắt do model của role viết, gọi với reasoning tắt, nên không cần khai báo model riêng.

### 6.4 Compaction cho assistant

Áp dụng mục 6.2 cho thread, thay `runs.message_history.max_messages` và `runs.message_history.max_message_chars`:

- Ngân sách lịch sử và ngân sách đuôi là cấu hình của role, không là hằng số trong service.
- Bản tóm tắt của thread dùng chung cho assistant và intent_router, vì cả hai đọc cùng thread.
- Bản tóm tắt nằm ở phần `SLOW` của context (ít đổi), phần đuôi ở phần `STEP`, nên prefix giữ được cache giữa các lượt cho tới lần tóm tắt sau.
- Lần gọi tóm tắt chạy sau khi assistant đã trả lời, không làm người dùng chờ; nếu chưa xong mà có lượt mới, lượt đó dùng bản tóm tắt cũ và phần đuôi dài hơn.
- Luật tóm tắt khai báo ở role `assistant` của workflow `assistance`, trong `conversation` với `kind: thread`. intent_router chỉ đọc bản tóm tắt đó cùng các message sau nó, không khai báo `conversation`, vì role có `conversation` không để lại recap và router vẫn cần recap của mình.
- Sau mỗi lượt của assistant (trả lời ngay hoặc chuyển sang workflow), một job `summarize_thread` đưa bản tóm tắt lên mới. Khi chạy bằng worker, job được ghi vào outbox trong cùng transaction với lượt trả lời; khi chạy trong process API, job chạy sau commit. Worker giới hạn số job này chạy cùng lúc bằng `worker.max_concurrent.thread_summaries`.
- Chi phí của lần gọi tóm tắt ghi vào sổ chi phí với nguồn `memory_summary` và id của bản tóm tắt, tính cho người dùng đã gửi message, vì lần gọi này không thuộc step nào.

## 7. Lưu trữ, safe point và chạy tiếp

### 7.1 Luật

1. **Ký ức là dữ liệu trong database, không nằm trong state của run.** State chỉ giữ thông tin điều khiển. Ký ức đọc từ bảng khi dựng context, như entry ([context design](04-context-design.md) mục 4).
2. **Ghi cùng transaction với kết quả của bước.** Recap của bước và bản tóm tắt sinh trong một bước được lưu trong transaction của bước đó. Bước thất bại thì không để lại recap hay tóm tắt nào, giống item và link.
3. **Mọi bản ghi có khoảng nguồn.** Bản tóm tắt ghi phạm vi (thread, cuộc phỏng vấn, role trong run), phần tử đầu và cuối đã tóm tắt, model và version prompt. Có khóa duy nhất theo phạm vi và phần tử cuối, nên tạo lại hai lần không sinh hai bản.
4. **Dựng lại được từ nguồn.** Nếu bản tóm tắt thiếu hoặc bị xóa, code tạo lại từ phần tử gốc, vì phần tử gốc không bao giờ bị xóa khi tóm tắt.

### 7.2 Theo từng tình huống

| Tình huống | Ký ức nhận được |
|---|---|
| Run dừng ở review rồi resume | Bước sau dựng context từ bảng; recap và tóm tắt đã lưu ở các safe point trước vẫn còn |
| Người dùng dừng run giữa một bước | Bước bị bỏ cùng mọi dữ liệu chưa lưu; resume chạy lại bước đó từ safe point trước, với cùng ký ức |
| Retry từ bước k (run mới, theo API) | Run mới chỉ đọc recap của các bước tới trước k; recap sau k thuộc run cũ, không vào run mới |
| Worker chết giữa bước | Như dừng giữa bước |
| Bản tóm tắt trong loop của một bước ([context design](04-context-design.md) mục 7) | Chỉ tồn tại trong bước và được ghi vào trace. Sau A3, loop chạy tiếp sau khi dừng hay chết bằng cách đọc lại kết quả các `@task` đã lưu ([agent loop](20-agent-loop.md) mục 5), không chạy lại từ đầu; lần gọi tóm tắt là một task nên cũng được đọc lại |
| Bản tóm tắt của thread tạo sau khi assistant trả lời | Lưu trong transaction riêng sau câu trả lời; không ảnh hưởng run |

### 7.3 Quan hệ với checkpointer của LangGraph

Theo A3 đã xem lại (`07-target-architecture.md` mục 6, phương án S4), checkpointer của LangGraph giữ state điều khiển, còn ký ức nằm trong database của hệ thống:

- Recap của bước và bản tóm tắt được lưu trong transaction commit của bước, cùng dòng `run_steps` có khóa (`run_id`, `step_seq`). Checkpoint được ghi sau transaction đó.
- Khi LangGraph chạy lại một node từ checkpoint (sau khi process dừng, hoặc resume), `StepExecution` thấy khóa đã `succeeded` và trả lại `state_update` đã lưu; ký ức không bị ghi hai lần.
- Checkpoint không chứa text của ký ức. Nếu cần biết ký ức tới đâu, state chỉ giữ `step_seq` và số thứ tự của phần tử cuối đã dùng; nạp lại một checkpoint thì context dựng lại từ bảng tới đúng chỗ đó, nên kết quả giống nhau.
- Không đưa ký ức vào state theo kiểu reducer `add_messages`: state sẽ lớn dần theo run, mỗi checkpoint lặp lại toàn bộ, và lặp lại lỗi #139 (bản sao trong state cũ hơn database).
- Retry thành run mới chép state của checkpoint trước bước k sang thread mới; run mới đọc recap theo `step_seq` nhỏ hơn k của run cũ, như mục 7.2.

## 8. Thay đổi dữ liệu

Đã ghi vào `DATA_SHAPE.md` (RunStep `recap`, StepRecap, MemorySummary) và `API.md` (`GET /runs/{run_id}/steps`). Các field của role trong definition ở `14-role-spec-as-data.md`.

| Thay đổi | Chi tiết |
|---|---|
| `run_steps` thêm `recap_json` | Phần do code dựng của recap (mục 4.1); `notes_json` giữ phần do model viết, giờ có cấu trúc |
| Bảng mới `memory_summaries` | `id`, `scope_kind` (`thread`, `interview`, `role_run`), `scope_id`, `role`, `first_source_id`, `last_source_id`, `content`, `model_id`, `prompt_version`, `created_in_step_id` (null với thread), `created_at`; khóa duy nhất (`scope_kind`, `scope_id`, `role`, `last_source_id`) |
| Definition thêm theo role | `memory.recap_scope`, `memory.previous_runs`, `memory.agent_notes`, `memory.recap_summary`; `conversation` (`kind`: `interview` hoặc `thread`, `summary`). Mỗi `summary` gồm `tail_tokens`, `summarize_after_tokens`, `summary_prompt_version`. Danh sách chặn chưa có |
| API | `GET /runs/{run_id}/steps` trả recap; bản tóm tắt chỉ có trong trace, không có endpoint riêng |
| Xóa | Xóa project xóa bản tóm tắt cùng thread và run |

## 9. Kiểm thử

| Test | Nội dung |
|---|---|
| Ký ức của chính role | Rework lần hai của requirement engineer thấy recap lần một: item đã thay, lý do, việc còn dở |
| Phạm vi | Persona agent không có recap của role khác; validator không có comment; assistant không có ghi chú của model |
| Suy ra `upstream` | Đổi definition để role đọc thêm một artifact kind: recap của role ghi kind đó xuất hiện, không sửa code |
| Đuôi theo token | Một message dài: không bị cắt giữa; phần đuôi đổi theo ngân sách, không theo số đếm |
| Tóm tắt tăng dần | Lần tóm tắt thứ hai chỉ nhận bản tóm tắt trước và phần mới |
| Dùng lại bản tóm tắt | Hai lượt liên tiếp không có tóm tắt mới: phần `SLOW` giống nhau từng byte |
| Safe point | Bước lỗi sau khi tóm tắt: không còn bản tóm tắt nào của bước đó |
| Retry | Retry từ bước k: không có recap nào của bước sau k |
| Dựng lại | Xóa bản tóm tắt: lần dựng sau tạo lại từ nguồn, kết quả cùng khung |
| Idempotent | Tạo bản tóm tắt hai lần cho cùng khoảng: một bản ghi |

## 10. Kế hoạch

Thuộc giai đoạn 4 của `08-migration-plan.md`, sau PR 4.3 (`ContextBuilder`):

| PR | Nội dung | Đổi hành vi | Trạng thái |
|---|---|---|---|
| 4.6 | `shared/agents/memory.py`: đuôi theo token, tóm tắt tăng dần, dựng lại từ nguồn; bảng `memory_summaries` | Không | Đã làm |
| 4.7 | Compaction cho thread: assistant và intent_router dùng mục 6.4, bỏ `runs.message_history.max_messages` và `runs.message_history.max_message_chars` | Có | Đã làm |
| 4.8 | Recap của bước: `recap_json`, `notes` có cấu trúc, phần "Việc bạn đã làm" trong task brief, `memory.recap_scope` trong definition | Có | Đã làm |
| 4.9 | Tóm tắt cuộc phỏng vấn ([context design](04-context-design.md) mục 8), dùng cùng cơ chế | Có | Đã làm |

Eval trước và sau chưa chạy; theo quyết định chung, các PR này đo bằng một lần eval khi cả nhóm xong. Mỗi PR đo bằng eval trước và sau (`06-evaluation-loop.md`): số câu hỏi lặp lại, số câu trả lời mâu thuẫn, và với rework, số lần làm ngược điều đã quyết.

## 11. Checklist

- [ ] Không còn hằng số số message trong service; ngân sách đo bằng token và nằm trong cấu hình.
- [ ] Mỗi role nhận recap của chính nó; phạm vi đọc của role khác theo definition và bảng material của report.
- [ ] Recap và tóm tắt ghi cùng transaction với kết quả của bước.
- [ ] State của run không chứa text của ký ức.
- [ ] Bản tóm tắt có khoảng nguồn và tạo lại được.
- [ ] `DATA_SHAPE.md` và `API.md` có các thay đổi ở mục 8.
