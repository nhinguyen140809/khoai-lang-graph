# Target architecture của backend, gồm agent harness

Tài liệu này trình bày cấu trúc mà backend sẽ chuyển tới, và giải thích vì sao nhóm chọn cấu trúc đó. Trọng tâm là phần harness, tức là phần code điều khiển agent: cách một bước chạy, cách kết quả được ghi, cách state được lưu và cách trace được thu thập.

- **Trạng thái:** bản nháp. Sáu quyết định A1 đến A6 đang chờ nhóm duyệt.
- **Phạm vi:** cách chia module và layer đã có ở [target design](../target-design.md), nên tài liệu này chỉ tóm tắt lại. Chi tiết của tool, context, tracing và evaluation nằm ở các tài liệu 03 đến 06.
- **Quan hệ với code:** tài liệu mô tả thiết kế, không mô tả code hiện tại. Phần nào đã có trong code thì được ghi rõ là đã áp dụng. Lộ trình chuyển đổi nằm ở [migration plan](08-migration-plan.md).
- **Nguồn:** ký hiệu trong ngoặc vuông, ví dụ [T1], được tra ở [agent harness concepts](../../learning/agent-harness-concepts.md) mục 11.
- **Ngày:** 2026-12-15, cập nhật 2026-12-20.

## Mục lục

- [1. Phương pháp](#1-phương-pháp)
- [2. Drivers](#2-drivers)
- [3. Tổng quan](#3-tổng-quan)
- [4. Quyết định A1: deterministic workflow với agentic step](#4-quyết-định-a1-deterministic-workflow-với-agentic-step)
- [5. Quyết định A2: đường ghi kết quả của bước](#5-quyết-định-a2-đường-ghi-kết-quả-của-bước)
- [6. Quyết định A3: nơi lưu state của run](#6-quyết-định-a3-nơi-lưu-state-của-run)
  - [6.1 Cơ chế của S4](#61-cơ-chế-của-s4)
  - [6.2 Việc cần đổi trong report](#62-việc-cần-đổi-trong-report)
- [7. Quyết định A4: cài đặt agent loop](#7-quyết-định-a4-cài-đặt-agent-loop)
- [8. Quyết định A5: vị trí code của harness](#8-quyết-định-a5-vị-trí-code-của-harness)
- [9. Quyết định A6: tracing](#9-quyết-định-a6-tracing)
- [10. Thành phần và trách nhiệm](#10-thành-phần-và-trách-nhiệm)
- [11. Luồng chạy của một bước](#11-luồng-chạy-của-một-bước)
- [12. Interface chính](#12-interface-chính)
- [13. Cây thư mục](#13-cây-thư-mục)
- [14. Luật import bổ sung](#14-luật-import-bổ-sung)
- [15. Hướng mở rộng](#15-hướng-mở-rộng)
- [15A. Design pattern của harness](#15a-design-pattern-của-harness)
- [16. Decision record](#16-decision-record)

---

## 1. Phương pháp

Nhóm bắt đầu từ các driver, tức là các yêu cầu ảnh hưởng nhiều nhất đến cấu trúc của hệ thống (mục 2). Mỗi quyết định sau đó được trình bày theo cùng một trình tự: yêu cầu, các phương án, đánh giá theo tiêu chí, quyết định và trade-off. Quyết định nào khó thay đổi nhất về sau được trình bày trước.

Có hai điều cần lưu ý khi đọc các bảng đánh giá:

- Tài liệu không xét lại các quyết định đã có trong report, gồm modular monolith, worker, và definition được đóng gói cùng bản build. Ở đây chúng là ràng buộc.
- Các đánh giá là ước lượng của nhóm, chưa được đo. Chỉ những số liệu ghi là lấy từ run demo mới là số đo thật.

## 2. Drivers

### 2.1 Từ report (chương 5, bảng "Drivers of the design")

| Driver | Yêu cầu đối với thiết kế |
|---|---|
| Một run kéo dài nhiều phút, có thể chờ người dùng không giới hạn, và phải tiếp tục được sau khi người dùng đóng trang hoặc server khởi động lại | Run chạy độc lập với request; tiến độ và event được lưu lại |
| Người dùng theo dõi run trong lúc nó chạy | Mỗi event tới trang trong vòng 2 giây |
| Workflow chạy được khi không có trang, và run cũ vẫn dùng đúng các bước của nó | Workflow không phụ thuộc API và DB; definition có version |
| Kết quả có cấu trúc, có link và được kiểm tra | Luật của data model được kiểm tra ở mọi lần ghi |
| Quyền truy cập và chi phí được kiểm soát | Chỉ một thành phần kiểm tra quyền, và chỉ một thành phần gọi provider |

### 2.2 Bổ sung cho harness

Report không đi sâu vào phần agent. Vì vậy nhóm bổ sung năm driver dưới đây, rút ra từ các khoảng cách trong [current state gap](02-current-state-gap.md).

| Driver | Nguồn | Yêu cầu đối với thiết kế |
|---|---|---|
| Nhóm phải cải thiện được chất lượng theo từng bước nhỏ có đo | Report chương 7, mục "Quality of the Results" | Đổi được một yếu tố (prompt, tool, context hoặc model) mà không ảnh hưởng phần khác; chạy lại được bộ task mà không cần người tham gia |
| Nhóm phải xem lại được agent đã làm gì | `nfr:call-records`; chín issue được tìm ra bằng cách đọc code | Hệ thống ghi lại mỗi lần gọi model, mỗi tool call, context đã dùng và mỗi lần code sửa output |
| Model phải biết lỗi của mình để tự sửa | 11 hàm sửa output và fallback ở #129 | Lỗi do code phát hiện được trả lại cho model trong cùng một bước |
| Kết quả lớn dần theo project | Mỗi lần viết lại tốn 5.000 đến 8.000 token (run demo) | Agent chỉ ghi phần thay đổi; context có ngân sách token |
| Agent phải dùng đúng chỉ thị và dữ liệu mới nhất | #136, #139 | Chỉ thị lấy từ một nguồn duy nhất; dữ liệu được đọc tại lúc dựng context |

## 3. Tổng quan

```
Entry points:   API application      Worker      Evaluation harness
                      |                 |                |
                      +-------- composition root --------+
                                        |
Modules:  Accounts Projects Conversations Documents Artifacts Comments Exports
          Runs ---- Execution ---- Workflow ---- Assistant
                        |              |
                        |         role specs, prompts, tool descriptions,
                        |         definition (data), domain tools
                        |
          Model access (model gateway)
                        |
Shared:   agents/ (AgentLoop, Tool, ContextBuilder)
          observability/ (OTel)   database/   security/   search/   settings/   types/
```

Các module và luật import giữa chúng theo đúng [target design](../target-design.md) mục 1 và 2. Bốn phần sau tham gia vào việc chạy agent:

- **Workflow** chứa phần nghiệp vụ của agent: thứ tự các bước (definition), khai báo của từng role, prompt, mô tả tool và các tool gắn với domain.
- **Execution** chạy một run. Phần này đi qua các bước của graph, chuẩn bị dữ liệu cho từng bước, gọi role, rồi lưu kết quả.
- **Model access** là nơi duy nhất gọi provider. Nhờ vậy budget, cache, retry và trace được áp dụng cho mọi lần gọi theo cùng một cách.
- **Shared** chứa các phần không biết gì về domain, như agent loop, tool registry, context builder và tracer. Workflow và Assistant cùng dùng các phần này.

Sáu mục tiếp theo trình bày sáu quyết định tạo nên cấu trúc trên. A1 quyết định một bước chạy như thế nào. A2 và A3 quyết định kết quả và state của bước được lưu ở đâu. A4 quyết định cách viết agent loop. A5 và A6 quyết định vị trí của code và cách thu thập trace.

## 4. Quyết định A1: deterministic workflow với agentic step

**Yêu cầu.** Người dùng review ở các điểm cố định. Chi phí và số bước của một run có giới hạn (`nfr:bounded-run`). Run cũ vẫn dùng đúng các bước của nó. Ngoài ra, nhóm phải cải thiện được chất lượng của từng bước.

**Phương án.**

| Phương án | Mô tả |
|---|---|
| W1. Mỗi bước gọi model một lần (hiện tại) | Graph cố định; mỗi bước là một lần structured output |
| W2. Deterministic workflow với agentic step | Graph cố định; mỗi bước có thể là một agent loop có tool và có giới hạn |
| W3. Orchestrator agent | Một agent chính quyết định gọi role nào và gọi lúc nào |

**Đánh giá.**

| Tiêu chí | W1 | W2 | W3 |
|---|---|---|---|
| Review ở điểm cố định | Có | Có | Khó, vì vị trí review point phụ thuộc quyết định của model |
| Ước lượng được chi phí trước khi chạy | Có | Có, nhờ giới hạn của loop | Khó |
| Run cũ dùng đúng các bước của nó | Có | Có | Không, vì các bước không được định nghĩa trước |
| Model tự kiểm tra và tự sửa trong bước | Không | Có | Có |
| Output của mỗi lần gọi không tăng theo project | Không, vì model viết lại toàn bộ artifact | Có, vì model chỉ ghi phần thay đổi | Có |
| Khớp với report | Có | Có, vì report không quy định mỗi role gọi model bao nhiêu lần | Không |

**Quyết định.** Nhóm chọn W2. W1 không cho model cơ hội sửa lỗi của mình, còn W3 làm mất các review point cố định mà người dùng cần. W2 đáp ứng cả hai nhóm yêu cầu, vì thứ tự các bước vẫn cố định và sự linh hoạt chỉ nằm bên trong một bước.

Mỗi role khai báo kiểu chạy của nó. Role kiểu `structured_output` gọi model một lần như hiện nay, còn role kiểu `tool_loop` chạy thành agent loop. Một role chỉ chuyển từ `structured_output` sang `tool_loop` khi eval cho thấy cách này có lợi ([tools design](03-tools-design.md) mục 10, D-T1).

**Trade-off.** Nhóm phải viết thêm agent loop, tool và change set. Khi artifact còn nhỏ, một bước kiểu `tool_loop` có thể tốn hơn kiểu `structured_output` vì phải gọi model nhiều lượt. Đổi lại, hệ thống không gặp các vấn đề điều phối nhiều agent được nêu ở [A1] và [M2], vì các bước vẫn chạy lần lượt và bước sau đọc kết quả đã lưu của bước trước.

## 5. Quyết định A2: đường ghi kết quả của bước

**Yêu cầu.** Report quy định "the role writes nothing itself". Theo đó, Execution kiểm tra kết quả của bước bằng domain rule rồi lưu trong một transaction ngắn, và không được giữ transaction mở trong lúc gọi model. Driver ở mục 2.2 thêm một yêu cầu nữa: khi kết quả có lỗi, model phải nhận được lỗi đó.

**Phương án.**

| Phương án | Mô tả |
|---|---|
| C1. Node ghi qua `ArtifactSink` trong lúc chạy (hiện tại) | Mỗi lời gọi `add_item` hay `add_link` ghi ngay vào session của run |
| C2. Một structured output, Execution lưu | Role trả về một output lớn; Execution kiểm tra và lưu |
| C3. Change set qua tool ghi, Execution lưu | Role ghi từng thay đổi vào một change set trong bộ nhớ và mỗi thay đổi được kiểm tra ngay; Execution lưu change set khi bước xong |

**Đánh giá.**

| Tiêu chí | C1 | C2 | C3 |
|---|---|---|---|
| Role không ghi DB | Không | Có | Có |
| Chỉ một transaction, sau khi bước xong | Không, việc ghi diễn ra rải rác trong bước | Có | Có |
| Lỗi được trả lại cho model | Không | Chỉ bằng cách gọi lại toàn bộ | Có, ngay ở lượt sau |
| Output không tăng theo project | Không | Không | Có |
| Dùng được cho role kiểu `structured_output` | Có | Có | Có, vì output được đổi thành change set trước khi lưu |

**Quyết định.** Nhóm chọn C3, vì đây là phương án duy nhất đáp ứng cả yêu cầu của report lẫn yêu cầu trả lỗi cho model. `ChangeSet` nằm trong `domain` của Artifacts, nên agent và request của người dùng chịu cùng một bộ luật ([tools design](03-tools-design.md) mục 4).

Role kiểu `structured_output` vẫn trả về structured output. Một adapter đổi output đó thành các thao tác trên change set. Nhờ vậy cả hai kiểu bước dùng chung một cách lưu.

**Trade-off.** Change set kiểm tra luật khi chưa truy cập DB, nên nó phải dựa trên một snapshot đọc lúc bước bắt đầu. Những luật cần dữ liệu mới hơn snapshot chỉ kiểm tra được lúc lưu. Ví dụ, nếu người dùng sửa một item trong lúc bước đang chạy, lỗi này chỉ được phát hiện ở cuối bước.

## 6. Quyết định A3: nơi lưu state của run

**Vấn đề.** Khi một run dừng để chờ người dùng, hoặc process bị dừng đột ngột, hệ thống cần hai loại dữ liệu để chạy tiếp. Loại thứ nhất là state điều khiển: run đang ở bước nào, vòng thứ mấy, đang chờ câu trả lời nào. Loại thứ hai là dữ liệu domain: các entry, link và message mà những bước trước đã tạo. Câu hỏi của mục này là mỗi loại được lưu ở đâu, và làm sao để hai loại luôn khớp nhau.

**Yêu cầu.**

1. Một bước bị dừng không để lại kết quả dở và có thể chạy lại. Đây là mục đích của tiêu chí `ecrit:one-transaction` trong report: "a step that stops leaves no partial result and can be executed again".
2. Run dừng được ở review point rồi chạy tiếp. Người dùng có thể retry từ một bước, hủy run, và gửi message trong lúc run đang chạy.
3. Run tự chạy tiếp sau khi process hay worker dừng. Muốn vậy, việc ghi của mỗi bước phải lặp lại được mà không tạo dữ liệu trùng (`runtime.md` mục 7).
4. Nhiều worker cùng chạy được trên Postgres (#143).
5. Nhóm xem được state của một bước và chạy lại từ state đó, để debug và eval.

**Phương án.**

| Phương án | Mô tả |
|---|---|
| S1. Store tự viết (hiện tại) | `RunWalker` tự lưu state vào `run_steps.state_json` cùng với kết quả. Resume và retry dùng hai hàm dựng lại state (`_resumed_state`, `_retried_state`). Khi có message mới, code dừng stream rồi chạy lại từ `intent_router` |
| S2. Checkpointer lưu mọi dữ liệu | Cả kết quả của bước cũng nằm trong state của LangGraph |
| S3. Checkpointer lưu state, database lưu kết quả, không có cơ chế nối | Hệ thống ghi vào hai nơi, và không có gì bảo đảm hai nơi khớp nhau |
| S4. Checkpointer lưu state điều khiển, database lưu dữ liệu domain, nối bằng commit idempotent | Giống S3, nhưng mỗi bước có một khóa để lần chạy lại nhận ra bước đã xong (mục 6.1) |

**Đánh giá.**

| Tiêu chí | S1 | S2 | S3 | S4 |
|---|---|---|---|---|
| Bước bị dừng không để lại kết quả dở và chạy lại được | Có | Không, vì entry phải nằm trong database của hệ thống để có version, link và kiểm tra | Không, vì dừng giữa hai lần ghi làm hai nơi lệch nhau | Có |
| Tự chạy tiếp sau khi process dừng | Không | Có | Có, nhưng có thể ghi hai lần | Có |
| Dừng, chạy tiếp và retry | Tự viết trong `executor.py` | Có sẵn: `interrupt()`, `Command(resume=...)`, lịch sử checkpoint | Như S2 | Như S2; retry chép checkpoint sang thread mới |
| Chạy lại một bước từ state đã lưu để eval | Tự viết | Có | Có | Có |
| Mức độ phụ thuộc vào format của LangGraph | Thấp | Cao | Cao | Trung bình, vì state chỉ chứa trường điều khiển kiểu JSON |
| Khớp với `runtime.md` và `API.md` | Không, vì hai tài liệu này đã mô tả checkpoint của runtime | Có | Có | Có |

**Quyết định.** Nhóm đề xuất S4. S1 đáp ứng yêu cầu 1, nhưng không tự chạy tiếp được và buộc nhóm bảo trì phần resume và retry tự viết. S2 và S3 có sẵn các cơ chế đó nhưng không đáp ứng yêu cầu 1. S4 dùng cơ chế có sẵn của LangGraph và vẫn đáp ứng yêu cầu 1 nhờ khóa của bước. Quyết định này cũng là câu trả lời cho #131.

S4 cần nhóm duyệt riêng vì nó đổi cách diễn đạt một tiêu chí trong report (mục 6.2). Tiêu chí hiện tại yêu cầu state và kết quả được lưu trong cùng một transaction. S4 lưu chúng ở hai nơi nhưng vẫn đạt mục đích của tiêu chí đó.

**Trade-off.** Mỗi bước phải kiểm tra khóa trước khi chạy. State chỉ được chứa thông tin điều khiển. Khi đổi schema của state hoặc nâng version LangGraph, nhóm phải kiểm tra rằng các run đang dừng vẫn đọc được checkpoint cũ.

### 6.1 Cơ chế của S4

**Mỗi nơi lưu có một trách nhiệm.** Checkpointer lưu state điều khiển: bước hiện tại, vòng, số lượt, id của interrupt đang chờ và số thứ tự `step_seq`. Khi phát triển, checkpointer là `SqliteSaver`. Trên server, checkpointer là `PostgresSaver`, dùng bảng riêng trong cùng instance Postgres. Database của hệ thống lưu phần còn lại: entry, version, link, comment, message, chỉ thị, recap của bước, bản tóm tắt và `run_steps`. State không chứa nội dung của entry hay của memory ([agent memory](13-agent-memory.md) mục 7).

**Một bước được ghi như sau.**

1. Mỗi lần chạy node có một khóa gồm `run_id` và `step_seq`. Vì `step_seq` được lấy từ state đầu vào, nên chạy lại từ cùng một checkpoint luôn cho cùng một khóa.
2. Trước khi gọi role, `StepExecution` tìm khóa này trong `run_steps`. Nếu bước đã `succeeded`, nó trả lại `state_update` đã lưu, không gọi model và không ghi gì thêm.
3. Nếu bước chưa xong, `StepExecution` chạy role. Sau đó nó lưu change set, recap của bước, bản tóm tắt và dòng `run_steps` trong một transaction. Dòng `run_steps` chứa trạng thái `succeeded`, khóa của bước và `state_update`.
4. Node trả `state_update` cho LangGraph, và LangGraph ghi checkpoint. Durability được đặt là `sync`, nên node sau chỉ bắt đầu khi checkpoint đã ghi xong.

Nhờ trình tự này, process có thể dừng ở bất kỳ thời điểm nào mà dữ liệu vẫn đúng:

| Process dừng lúc | Điều xảy ra khi chạy lại |
|---|---|
| Trước khi bước commit | Chưa có gì được lưu, nên bước chạy lại từ đầu |
| Sau commit, trước khi ghi checkpoint | `StepExecution` tìm thấy khóa và trả `state_update` đã lưu, nên dữ liệu không bị ghi hai lần |
| Sau khi ghi checkpoint | Run đi tiếp sang node sau |

**Các thao tác của người dùng dùng cùng cơ chế này.**

- **Review.** Node review point tạo một dòng `interrupts` theo khóa của bước, rồi gọi `interrupt()` để dừng graph. Khi người dùng trả lời, API kiểm tra và lưu câu trả lời thành HumanDecision. Sau đó run chạy tiếp bằng `Command(resume=<id của decision>)`.
- **Gửi message.** Graph dựng từ definition có một node `safe_point` dùng chung, đứng sau mọi node có edge. Nếu có message đang chờ, node này chuyển sang `intent_router`; nếu không, nó đi tiếp theo edge của node vừa chạy. Id của message đang chờ vào state qua update của chính node `safe_point`, node đọc chúng qua `RunContext`. `update_state` từ bên ngoài không dùng được ở đây, vì nó không chạy được giữa hai node của một stream đang chạy. Cách này thay cho việc dừng stream rồi chạy lại.
- **Hủy.** `GraphWalker` dừng giữa hai node, nên checkpoint của node cuối vẫn dùng được.
- **Retry.** Retry từ bước k tạo một run mới. Hệ thống lấy checkpoint ngay trước bước k của run cũ (`before_step`) và khôi phục entry của project về thời điểm đó trong một transaction. `fork` ghi state của checkpoint, cùng các trường mà run mới đổi (trạng thái, lỗi, cấu hình), vào thread của run mới bằng `update_state`, với `as_node` là node đứng trước k. Run mới chạy tiếp từ đó.

**Xem state và giữ state đọc được.** Bảng `run_steps` có thêm cột `checkpoint_id`, và `GET /runs/{run_id}/steps/{step_id}/state` đọc checkpoint tương ứng. Cột `state_json` không còn cần thiết nên bị bỏ. State chỉ chứa kiểu JSON. Một test kiểm tra rằng state không đổi sau khi ghi và đọc lại qua serializer của checkpointer, và một test khác kiểm tra rằng checkpoint của version state cũ vẫn đọc được.

**LangGraph nằm sau interface.** Code của Execution và Runs không biết tới LangGraph hay loại saver. Hai phần này dùng hai interface khai báo ở `application` của Execution:

```python
class WorkflowWalker(Protocol):
    """Chạy graph của một run; một implementation duy nhất dùng LangGraph."""
    def start(self, run_id: RunId, initial: REState, context: RunContext) -> Iterator[WalkEvent]: ...
    def resume(self, run_id: RunId, decision_id: str, context: RunContext) -> Iterator[WalkEvent]: ...
    def continue_after_stop(self, run_id: RunId, context: RunContext) -> Iterator[WalkEvent]: ...

class CheckpointStore(Protocol):
    """Đọc và chép state điều khiển đã lưu, theo run và checkpoint."""
    def latest(self, run_id: RunId) -> Checkpoint | None: ...
    def get(self, run_id: RunId, checkpoint_id: str) -> Checkpoint | None: ...
    def history(self, run_id: RunId) -> Sequence[Checkpoint]: ...
    def after_step(self, run_id: RunId, step_seq: int) -> Checkpoint | None: ...
    def before_step(self, run_id: RunId, step_seq: int, node: NodeId) -> Checkpoint | None: ...
    def fork(self, source: Checkpoint, into: RunId, changes: Mapping[str, object]) -> Checkpoint: ...
    def forget(self, run_id: RunId) -> None: ...
```

`WalkEvent` là một trong ba event `NodeStarting`, `StateKept`, `UserAsked`; run quyết định sau mỗi event có đi tiếp hay không. `WorkflowWalker` không có `deliver_messages`, vì message đang chờ vào state qua node `safe_point`. `Checkpoint` là kiểu của hệ thống, gồm id, state điều khiển, các node chạy kế và thời điểm lưu (`kept_at`); nó không phải kiểu của LangGraph. `history` trả về `Checkpoint` đầy đủ, không có kiểu `CheckpointRef` riêng, vì việc tìm state trước và sau một bước (`before_step`, `after_step`) đọc `step_seq` trong state. `fork` nhận `Checkpoint` nguồn thay cho cặp run và id, vì người gọi đã đọc nó để kiểm tra trước khi chép. Port `WalkGraphs` cho mỗi workflow và version một walker và một store, cùng cách node dừng chờ người dùng (`wait_for_user`) và cách ghi các lời gọi model (`call_recorder`).

| Implementation | Vị trí | Mục đích |
|---|---|---|
| `GraphWalker` (implement `WorkflowWalker`) và `LangGraphCheckpointStore` | `infrastructure` của Execution; hai class dùng chung một `BaseCheckpointSaver` | Chạy thật |
| `CheckpointSaverFactory` | `infrastructure` của Execution | Tạo saver theo setting `CHECKPOINT_BACKEND` (`sqlite`, `postgres`, `memory`); chỉ composition root gọi |
| `InMemoryCheckpointStore`, `FakeWorkflowWalker` và `FakeScriptedWalkGraphs` | `tests/support` | Test Runs và Execution mà không cần LangGraph; `FakeScriptedWalkGraphs` thay `WalkGraphs` của app, nên test qua API chạy run, dừng chờ người dùng, hủy, giới hạn bước và retry trên một kịch bản bước cố định |

Chỉ các module trong thư mục `infrastructure/walk` của Execution import LangGraph: ba class trên, cùng `langgraph_graph` (dựng graph từ blueprint), `workflow_graphs` (implement `WalkGraphs`), `langgraph_interrupts` (`interrupt()`) và `call_results` (store của các lời gọi mà bước đã giữ). Các module này được tách theo trách nhiệm để mỗi file giữ dưới giới hạn độ dài; contract của import-linter trong `pyproject.toml` giữ danh sách này. Điều này đúng với ý của report rằng LangGraph chỉ được dùng trong phần chạy graph. Nhờ vậy, việc đổi saver hay đổi thư viện chạy graph chỉ ảnh hưởng thư mục này.

### 6.2 Việc cần đổi trong report

Report nằm ở repo `capstone-project-report`. Bảng dưới đây liệt kê những chỗ cần sửa nếu nhóm duyệt S4; tài liệu này không sửa report.

| Chỗ | Hiện tại | Đổi thành (đề xuất) |
|---|---|---|
| `chapters/5-system-design/architecture.tex`, định nghĩa `ecrit:one-transaction` | "a step saves its writes and the state of the run in one transaction" | "a step saves its writes and the record of its result in one transaction, and the state of the run is saved after it, so that a step that stops leaves no partial result and is either executed again or recognised as done" |
| Cùng file, đoạn về step execution | Lưu kết quả và state trong một transaction | Lưu kết quả và bản ghi của bước trong một transaction; runtime lưu checkpoint sau đó |
| Cùng file, bảng so sánh kiến trúc | Hosted platform "Not shown" với tiêu chí này | Xem lại: với tiêu chí mới, cơ chế idempotent cũng áp dụng được cho hosted platform, nên lý do không dùng nó phải dựa vào tiêu chí khác |
| `chapters/2-theoretical-background/technology-stack.tex`, ghi chú "does not use the saving mechanism of LangGraph" | Không dùng persistence | Dùng persistence cho state điều khiển |

## 7. Quyết định A4: cài đặt agent loop

**Yêu cầu.** Loop có giới hạn về số lượt và số tool call. Lỗi của tool và lỗi parse được trả lại cho model. Mỗi lượt được ghi vào trace. Loop dùng được với mọi provider của Model access, test được bằng `fake_llm`, và không cần process bên ngoài. Loop cũng phải dừng được giữa chừng để hỏi người dùng rồi chạy tiếp mà không gọi lại model cho các lượt đã xong.

**Phương án.**

| Phương án | Mô tả |
|---|---|
| O1. Loop tự viết trên langchain-core | Dùng `bind_tools` và một vòng lặp khoảng 200 dòng trong `shared/agents/` |
| O2. `create_agent` của LangChain 1.x | Agent có sẵn, mở rộng bằng middleware (tóm tắt, retry, human in the loop) |
| O3. Deep Agents | Harness đầy đủ, gồm todo, virtual filesystem và subagent [D1] |
| O4. SDK của từng provider | Gọi trực tiếp API tool use của Anthropic và OpenAI |

**Đánh giá.**

| Tiêu chí | O1 | O2 | O3 | O4 |
|---|---|---|---|---|
| Tool ghi chạy lần lượt theo thứ tự model viết | Có | Không có sẵn, vì `ToolNode` chạy các tool call của một lượt đồng thời; có được bằng một middleware bắt mỗi call ghi chờ các call viết trước nó | Như O2 | Có |
| Trace theo [tracing design](05-tracing-design.md) | Ghi trực tiếp trong loop | Qua callback | Qua callback | Ghi trực tiếp trong loop |
| Một code cho mọi provider | Có, vì langchain-core đã thống nhất format của tool call | Có | Có | Không, mỗi provider cần code riêng |
| Phù hợp với bước ngắn và có cấu trúc | Có | Có | Không, vì được thiết kế cho việc dài và không định trước | Có |
| Lượng code phải viết | Ít | Ít hơn | Ít nhất | Nhiều |

**Quyết định.** Ngày 2026-12-16, nhóm chọn O1, vì O2 chạy đồng thời các tool call của một lượt: model có thể vừa thêm một item vừa tạo link tới item đó, nên lệnh tạo link phải chạy sau lệnh thêm item. Ngày 2026-12-28, nhóm đổi sang O2 sau ba spike chạy với model giả (`langchain 1.4.4`, `langgraph 1.2.14`, agent của `create_agent` chạy trong một node của graph cha, checkpointer `SqliteSaver`):

| Nhu cầu | Kết quả |
|---|---|
| Tool ghi chạy theo thứ tự model viết | Mặc định không: mỗi call là một `Send` riêng và các call chạy cùng lúc, nên một link chạy trước item của nó và bị từ chối. Với một middleware `wrap_tool_call` bắt call ghi thứ i chờ các call viết trước nó trong cùng lượt, thứ tự đúng 30 trên 30 lần. Tool đọc vẫn chạy song song |
| Hand-in bị từ chối được trả lại cho model | Có. Model nhận lỗi trong tool message và nộp lại |
| Hỏi người dùng rồi chạy tiếp mà không gọi lại model | Có: 1 lời gọi model trước interrupt, tổng cộng 3 lời gọi sau khi resume |
| Tool nằm cùng lượt với `ask_user` | Chạy lại khi resume (số lần đọc tăng từ 1 lên 2). Do đó có middleware từ chối `ask_user` khi lượt có call khác |
| Kích thước checkpoint với durability `sync` | Tăng theo bình phương số lượt: 376 KB, 1,24 MB và 4,47 MB cho 10, 20 và 40 lượt, mỗi lượt 2.000 ký tự |
| Kích thước checkpoint với durability `exit` | Tăng tuyến tính: 26, 51 và 101 KB |
| Process dừng giữa loop | Với một middleware `wrap_model_call` giữ mỗi câu trả lời theo request của nó: process dừng ở lượt 4, lần chạy lại chỉ gọi model cho 2 lượt còn lại (tổng 6 lời gọi). Key của request không được chứa id ngẫu nhiên của message |

Theo đó, agent của mỗi role là `create_agent` của LangChain, được bọc trong `AgentLoop` của `shared/agents`. Agent không giữ state trong checkpointer (`checkpointer=False`, durability `exit`): state giữ lại sẽ tăng theo bình phương số lượt, và saver chỉ khôi phục được các class mà nó biết. Thay vào đó, middleware `Replay` giữ mỗi câu trả lời của model và mỗi kết quả của tool có `recorded` (tool đọc dữ liệu có thể đổi, hoặc gọi dịch vụ ngoài) qua port `CallStore` mà Execution cài đặt. Key gồm system prompt, hội thoại không có id ngẫu nhiên và tên các tool. Khi bước chạy lại, sau một lần hỏi người dùng hoặc sau khi process dừng, request của các lượt đã xong giống hệt request cũ, nên agent lấy lại câu trả lời đã giữ và chỉ gọi model cho các lượt chưa tới. Các tool khác chạy lại, vì chúng chỉ thay đổi change set của bước, và change set này được dựng lại từ đầu. [Agent loop](20-agent-loop.md) so sánh cách này với các cách khác.

Thứ tự middleware của `AgentLoop` là: `LoopContext` (bỏ kết quả tool cũ khi hội thoại vượt ngưỡng token), `WrittenOrder` (tool ghi chạy theo thứ tự model viết), `HandIn` (nhận hoặc từ chối `step_submit`), `AskAlone` (`ask_user` phải ở một lượt riêng), `ToolCallChecks` (call không đọc được, tool không có, tham số sai và `ToolError` thành tool message, kèm span `tool_call`), `Narration` (câu model viết cạnh các call của một lượt thành note `doing`, mỗi call thành công thành note `tool` với subject của nó), `AgentLimits` (giới hạn lượt và call; ở lượt cuối, hoặc khi hết call, model chỉ nhận các tool hand-in) và `Replay`. Nhóm không dùng `ContextEditingMiddleware`: middleware này chỉ sửa bản sao của từng request mà không sửa state, nên khi vượt ngưỡng nó xoá lại ở mỗi lượt, và với `keep` phần bị xoá dịch dần theo kết quả mới, khiến phần đầu của request đổi ở mỗi lượt và mất prompt cache; nó cũng không giới hạn từng kết quả tool, và placeholder `[cleared]` cố định bằng tiếng Anh. `LoopContext` xoá một lần trong state và dùng thông báo do caller đưa vào. Nhóm không dùng `ToolStrategy` cho hand-in: nó ép `tool_choice="any"`, bỏ qua các call khác của lượt hand-in, và lời từ chối của nó không có ngữ cảnh. Nhóm cũng không dùng `ModelCallLimitMiddleware` và `ToolCallLimitMiddleware`: lời nhắn của chúng cố định bằng tiếng Anh, và chúng đếm cả call thất bại.

**Trade-off.** Nhóm phụ thuộc vào cách `create_agent` dựng graph: mỗi lần nâng LangChain, test của `shared/agents` phải kiểm tra lại thứ tự ghi, hand-in và replay. Bù lại, nhóm không phải tự viết vòng lặp, và dùng được các middleware có sẵn của LangChain khi cần. Danh sách [middleware](https://docs.langchain.com/oss/python/langchain/middleware) của LangChain được dùng để kiểm tra rằng không thiếu giới hạn nào: tóm tắt, human in the loop, giới hạn số lần gọi model và số tool call, retry tool và retry model.

## 8. Quyết định A5: vị trí code của harness

**Yêu cầu.** Code dùng chung không được biết gì về domain, không import code nghiệp vụ và có test riêng. Phần nghiệp vụ truyền vào những gì khác nhau giữa các trường hợp. Ngoài ra, mọi vị trí phải tuân theo luật import của [target design](../target-design.md) mục 1.

**Quyết định.** Nhóm đặt từng phần theo câu hỏi "phần này có cần biết domain không". Phần không cần biết domain nằm ở `shared`; phần còn lại nằm ở module sở hữu kiến thức đó.

| Phần | Vị trí | Lý do |
|---|---|---|
| `AgentLoop`, `Tool`, `ContextBuilder`, `Section`, các hàm tracing | `shared/agents/`, `shared/observability/` | Không biết domain; Workflow, Assistant và Execution cùng dùng |
| `ChangeSet`, `Violation` và các luật | `modules/artifacts/domain/` | Đây là luật của Artifacts; Workflow và các request sửa entry cùng dùng |
| Khai báo role, prompt, mô tả tool, tool gắn với domain, công thức context | `modules/workflow/` | Đây là nghiệp vụ của workflow |
| Implementation của các interface mà workflow cần, `StepExecution` | `modules/execution/` | Theo target design |
| Model gateway và các decorator | `modules/llm/` | Đây là trách nhiệm của Model access |

**Trade-off.** `shared/agents/` phụ thuộc vào langchain-core để dùng kiểu message và `bind_tools`. Nhóm chấp nhận điều này vì langchain-core là thư viện hạ tầng. Luật import chỉ cấm `shared` import các module của hệ thống, không cấm thư viện ngoài.

## 9. Quyết định A6: tracing

**Yêu cầu.** Nhóm phát triển xem được input, output, chi phí và thời gian của mỗi lần gọi model. Evaluation harness ghi được cùng loại trace mà không cần server nào chạy kèm.

**Quyết định.** Hệ thống không lưu trace trong database của ứng dụng. Khi phát triển, trace được gửi qua OpenTelemetry (OTel) tới MLflow chạy trên máy của nhóm. Khi chạy eval, trace được ghi ra file JSONL. Việc gửi trace tắt theo mặc định, trừ trong stack Docker Compose dùng để phát triển.

Hệ thống dùng trực tiếp OTel và không tự viết tracer, vì OTel đã có sẵn chế độ tắt, exporter cho test và cách gửi tới nhiều nơi. Chỉ `shared/observability` import OTel. Execution truyền id của run và tên bước vào span, nên phần dùng chung không biết gì về domain.

Lý do là report chỉ yêu cầu trace cho nhóm phát triển, không yêu cầu cho người dùng. Nếu lưu trace trong database, nhóm phải bảo trì thêm bảng, migration, API và trang xem mà không có yêu cầu nào cần tới.

**Trade-off.** Trace không xem được trong ứng dụng. Các phương án và bảng đánh giá nằm ở [tracing design](05-tracing-design.md) mục 2.

## 10. Thành phần và trách nhiệm

Mục này bổ sung cho bảng class ở [target design](../target-design.md) mục 4. Mỗi thành phần chỉ có một trách nhiệm.

### 10.1 shared/agents và shared/observability

| Thành phần | Trách nhiệm |
|---|---|
| `AgentLoop` | Chạy vòng gọi model và gọi tool cho tới khi model gọi tool kết thúc hoặc loop chạm giới hạn; trả lỗi của tool và lỗi parse cho model. Đã có code; span `agent` chưa có |
| `LoopLimits` | Chứa `max_turns` và `max_tool_calls`. Yêu cầu hủy được kiểm tra trong hàm gọi model mà bên gọi truyền vào (`ModelCallHooks.before_call`), và lỗi hủy đi ra khỏi loop |
| `Tool`, `ToolError`, `LoopWords` | Khai báo tool và kiểm tra tham số; lỗi mà model sửa được; câu chữ mà loop nói với model ([tools design](03-tools-design.md) mục 3). Mỗi call có span `execute_tool` |
| `ContextBuilder`, `Section`, `SectionRecord` | Dựng messages theo độ ổn định, ngân sách và cách xử lý khi vượt ngân sách; đánh dấu vị trí cache |
| `ModelClient` | Interface để gọi model mà loop cần; Model access implement |
| `configure_tracing` | Cấu hình SDK của OTel một lần khi process khởi động |
| `span`, `open_span`, `open_model_call`, `tool_call` | Mở span; đặt tên theo chuẩn `gen_ai.*`; cắt payload |
| `in_current_context` | Truyền span cha sang thread của `ThreadPoolExecutor` |

### 10.2 modules/llm (Model access)

| Thành phần | Trách nhiệm |
|---|---|
| `ProviderRegistry` | Tìm hàm tạo client theo tên provider |
| `CheckedModelClient` | Implement `ModelClient` qua port `ChatModel`, port này do adapter LangChain implement |
| `BudgetDecorator` | Kiểm tra giới hạn chi phí và budget trước mỗi lần gọi (từ `RunCallHooks.before_call`) |
| `CacheDecorator` | Đặt `cache_control` tại vị trí cache với provider cần nó (#126) |
| `TransientRetryDecorator` | Gọi lại khi provider gặp lỗi tạm thời, có backoff; không gọi lại khi lỗi nằm trong nội dung |
| `TracingDecorator` | Mở span `llm` cho mỗi lần thử; ghi usage và payload |

Các decorator bọc nhau theo thứ tự từ ngoài vào trong: Budget, TransientRetry, Tracing, Cache, rồi tới client của provider. Tracing nằm bên trong TransientRetry vì mỗi lần gọi lại phải có một span riêng. Nếu Tracing nằm ngoài cùng, nó chỉ thấy kết quả cuối cùng và không ghi được các lần gọi bị lỗi trước đó.

### 10.3 modules/workflow

| Thành phần | Trách nhiệm |
|---|---|
| `RoleExecution` | Kiểu chạy của một role, đọc từ `execution` của role trong definition: `mode`, tên các tool, và tham số của run giữ giới hạn của loop. Role không khai báo `execution` chạy kiểu `structured_output` |
| `StepAgent` | Interface chung của hai kiểu chạy, với method `hand_in(messages)` trả về phần việc mà agent nộp, đã kiểm tra theo schema của bước. Node của role dựng messages và đọc phần việc được nộp, nên node vẫn là nơi trả `StepResult` |
| `StructuredOutputAgent` | Kiểu `structured_output`: gọi model một lần; structured output là phần việc được nộp. Đã có code (`modules/workflow/application/step_agents.py`) |
| `ToolLoopAgent` | Kiểu `tool_loop`: chạy `AgentLoop` với các tool của role; tool ghi vào change set, và tham số của tool kết thúc loop là phần việc được nộp |
| `ContextRecipe` của mỗi role | Danh sách `Section` tạo nên context của role ([context design](04-context-design.md) mục 6) |
| `TaskBriefBuilder` | Dựng task brief từ các chỉ thị mà node chưa xử lý ([context design](04-context-design.md) mục 3) |
| Tool gắn với domain (`entries_*`, `transcript_*`, `sources_*`, `change_*`, `step_submit`) | Gọi interface đọc dữ liệu và `ChangeSet` |
| `next_node` | Chọn node kế tiếp từ definition và state; là hàm thuần, không import LangGraph |

### 10.4 modules/execution

| Thành phần | Trách nhiệm |
|---|---|
| `RunExecution` | Điều phối một run: chạy graph qua `WorkflowWalker`, chạy các guard giữa hai bước, mở span `run` |
| `StepExecution` | Chạy một bước: kiểm tra khóa, chuẩn bị `StepContext`, gọi role, lưu kết quả trong một transaction, mở span `step` và `save` |
| `WorkflowWalker`, `CheckpointStore` | Interface để chạy graph và đọc state đã lưu (mục 6.1) |
| `GraphWalker`, `LangGraphCheckpointStore`, `CheckpointSaverFactory` | Implementation duy nhất dùng LangGraph; `GraphWalker` dựng `StateGraph` từ definition và nối mỗi conditional edge với `next_node` |
| Adapter của các interface mà workflow cần | Theo [target design](../target-design.md) mục 3 |

## 11. Luồng chạy của một bước

Mục này ghép các quyết định ở trên thành trình tự chạy của một bước.

```
StepExecution.run(step):
  1. Run the guards: cancel, step limit, new message
  2. Look up the key (run_id, step_seq); if the step succeeded, return its state_update
  3. snapshot = EntryReader.snapshot(project)         # read once
  4. brief    = TaskBriefBuilder(open directives of the node)
  5. changes  = ChangeSet(lookup = snapshot)
  6. context  = StepContext(state, snapshot, changes, brief, run_config)
  7. result   = role.execute(context)
       ContextBuilder builds the messages from the recipe of the role
       StructuredOutputAgent: one structured call, and its output is written to changes
       ToolLoopAgent: AgentLoop runs, each write tool changes `changes`
                  all or nothing, and step_submit hands in the rest
  8. In one short transaction:
       save changes (the rules and the stale check run again)
       save the report, the notes and the consumed directives
       save the run_steps row with its key and state_update
  9. Return state_update; LangGraph writes the checkpoint
```

Trình tự này khác với hiện tại ở ba điểm:

- Dữ liệu và chỉ thị được chuẩn bị một lần ở bước 3 và 4. Hiện nay mỗi node tự đọc dữ liệu và tự chọn chỉ thị.
- Role không ghi DB ở bước 7. Bước 8 là lúc duy nhất kết quả được lưu.
- Bước 2 cho phép chạy lại một bước đã xong mà không gọi model.

Usage là ngoại lệ duy nhất: usage của mỗi lần gọi model được ghi ngay sau lần gọi đó, trong một transaction riêng. Report quy định như vậy để chi phí của một lần chạy bị ngắt vẫn được tính.

## 12. Interface chính

```python
# shared/agents
class ModelClient(Protocol):
    def chat(self, messages: Messages, tools: Sequence[ToolSpec],
             cache_breakpoints: Sequence[int]) -> ModelTurn: ...
    def structured[T: BaseModel](self, messages: Messages, schema: type[T],
                                 cache_breakpoints: Sequence[int]) -> T: ...

@dataclass(frozen=True)
class LoopOutcome:
    reason: StopReason            # ANSWERED | FINISHED | MAX_TURNS | MAX_TOOL_CALLS
    turns: int
    tool_calls: int
    handed_in: BaseModel | None   # the arguments of the tool that ended the loop
    answer: str | None            # the last text, when the model answered without a call

class AgentLoop:
    def __init__(self, chat: Chat, tools: Sequence[LoopTool],
                 limits: LoopLimits, words: LoopWords) -> None: ...
    def run(self, messages: list[ChatMessage]) -> LoopOutcome: ...

# modules/workflow
@dataclass(frozen=True)
class StepContext:
    """The data of the current step, and nothing else."""
    project_id: str
    state: RunState
    snapshot: EntryLookup
    changes: ChangeSet
    brief: TaskBrief
    run_config: RunConfig

@dataclass(frozen=True)
class StepResult:
    status: StepStatus
    state_update: Mapping[str, Any]   # control information only
    changes: ChangeSet
    comment_answers: Sequence[CommentAnswer]
    messages_read: Sequence[UUID]
    report: str                       # the message to the user
    notes: Sequence[Note]
    review: ReviewBrief | None
    outcome: LoopOutcome | None       # only for a role that runs as a loop

class StepAgent[T: BaseModel](Protocol):
    def hand_in(self, messages: Sequence[ChatMessage]) -> T: ...
```

Các interface để đọc dữ liệu, như `EntryReader`, `UploadReader` hay `DocumentSearch`, được truyền vào constructor của role. Mỗi role chỉ nhận những interface mà việc của nó cần. `StepContext` chỉ chứa dữ liệu của bước hiện tại.

**Phần đã có trong code** (`modules/workflow/requirements_engineering/step.py`). `StepResult` hiện chỉ có các trường đã có nguồn: `status`, `state_update`, `changes`, `reports`, `notes` và `directives` (id của các chỉ thị mà bước là bước đầu tiên của node nhận được; `RunWalker` ghi `consumed_by_step_id` cho chúng khi lưu bước). Trường `report` của thiết kế thành `reports`, vì một bước báo cáo hai lần khi agent hỏi người dùng trước rồi mới viết. Các trường còn lại được thêm khi phần tạo ra chúng có code: `comment_answers` và `messages_read` khi agent xử lý comment (G34), `review` khi review brief không còn nằm trong state, `outcome` khi một role chạy dạng loop (G19).

`StepContext` hiện có `entries` (interface đọc `EntryReader`, đọc dữ liệu đã lưu cùng các thay đổi của bước) và `changes` (các thao tác ghi vào change set của bước). Node không ghi gì thì nhận `ReadingStep`, không có `changes`. Cả hai chỉ đọc và ghi các artifact kind mà definition cho node đó: `reads` và `writes` của role với agent node, các kind được review với checkpoint; đọc hay ghi kind khác làm bước thất bại. Cả hai còn nhận note và report của bước; [migration plan](08-migration-plan.md) mục 11, dòng 8.3, ghi việc chuyển chúng vào `StepResult`. Cả hai còn có `project_id` và `run_config` của run, nên node không đọc chúng từ state. `StepContext` của node ghi có thêm `brief`, task brief của bước ([context design](04-context-design.md) mục 3). `state` chưa nằm trong `StepContext`: node vẫn nhận state từ LangGraph tới khi executor được tách (G27).

Cho tới khi executor được tách (G27), LangGraph vẫn gọi node. Vì vậy node không trả `StepResult` trực tiếp cho bên chạy run: wrapper của node (`safe_node`, `safe_reading_node`) trả `state_update` cho LangGraph và trao `StepResult` qua `RunContext.keep_result`. `RunWalker` lưu change set và gửi report của kết quả đó khi bước thành công.

### 12.1 Đối chiếu với `../execution-classes.md`

[Execution classes](../execution-classes.md) có class diagram mà nhóm đã vẽ trước tài liệu này. Hai tài liệu mô tả cùng một thiết kế, và tài liệu này dùng tên class của diagram đó. Bảng dưới đây liệt kê các điểm mà diagram cần được cập nhật khi nhóm duyệt A1 đến A6.

| Trong `execution-classes.md` | Thay đổi theo tài liệu này |
|---|---|
| `ModelRole` là cách duy nhất để một role gọi model | Thay bằng `StepAgent` với hai kiểu `StructuredOutputAgent` và `ToolLoopAgent`. Messages được dựng bằng `ContextBuilder` theo công thức của role |
| `MeteredModelClient` xử lý budget, retry và usage | Tách thành `BudgetDecorator`, `TransientRetryDecorator`, `TracingDecorator` và `CacheDecorator` (mục 10.2) |
| `StepResult` có `entries`, `versions`, `links` | Ba trường này được thay bằng `changes: ChangeSet`; thêm `state_update`, `report`, `notes`, `review` và `outcome` |
| `StepContext` có `state` và `settings` | `settings` được thay bằng `run_config`; thêm `snapshot`, `changes` và `brief` |
| `RunState` có `step` và `returns` | `RunState` là state điều khiển trong checkpoint; thêm `step_seq` |
| `StepExecution` lưu kết quả bằng `commit_step` | Transaction này lưu thêm khóa của bước và `state_update`; `StepExecution` mở span `step` |
| Không có | Thêm `shared/observability/tracing`, `Tool`, `ContextBuilder` và `AgentLoop` |

## 13. Cây thư mục

Cây dưới đây chỉ ghi phần thêm vào cây thư mục của [target design](../target-design.md) mục 2.

```
backend/src/khoailanggraph/
├── shared/
│   ├── agents/                # AgentLoop, Tool, ContextBuilder, ModelClient
│   └── observability/         # logging, tracing (nơi duy nhất import OTel)
├── modules/
│   ├── artifacts/domain/      # + change_set.py
│   ├── modules/model_access/                   # + decorators: budget, cache, retry, tracing
│   ├── workflow/
│   │   ├── roles/             # StepAgent, StructuredOutputAgent, ToolLoopAgent, RoleExecution
│   │   ├── context/           # ContextRecipe từng role, TaskBriefBuilder
│   │   ├── tools/             # domain tool; mô tả <tool>.v<n>.md
│   │   └── ...                # definition, prompts, outputs, next_node (target-design)
│   └── execution/             # + StepContext factory
```

Runner, grader và bộ task của evaluation harness nằm trong thư mục `research/` ở gốc repo, cạnh `backend/` và `frontend/` ([target design](../target-design.md) mục 2), không nằm trong cây trên. Thư mục này chưa có.

## 14. Luật import bổ sung

Năm luật dưới đây được thêm vào các contract ở [target design](../target-design.md) mục 1. Chúng bảo đảm rằng mỗi thư viện ngoài chỉ được dùng ở một phần của hệ thống, nên đổi thư viện không ảnh hưởng các phần khác.

1. `shared.agents` và `shared.observability` không import `modules`, `api` hay `worker`.
2. Chỉ `shared.agents` và model access import `langchain_core` và `langchain`. `shared.agents` bọc agent, middleware và tool của LangChain, nên các module khác không phụ thuộc thư viện này.
3. Chỉ `shared.agents` (agent của LangChain là một graph của LangGraph) và adapter LangGraph trong `infrastructure` của `modules.execution` import `langgraph`.
4. Chỉ `modules.llm` import package của provider (`langchain_openai`, `langchain_anthropic`).
5. Chỉ `shared.observability` import `opentelemetry`.

Evaluation harness ở `research/` là package riêng; luật 6 của [target design](../target-design.md) mục 1 cấm backend import package này.

Trong giai đoạn chuyển tiếp, một phần code vẫn nằm ở `features/`. Vì vậy luật 3 và luật 4 được viết theo tên package hiện tại và được thêm vào `backend/pyproject.toml` ngay từ giai đoạn 0 của [migration plan](08-migration-plan.md).

## 15. Hướng mở rộng

Các hướng sau chưa thuộc đợt làm này. Cột "Điều kiện" nêu khi nào nên xét lại từng hướng.

| Hướng | Điều kiện | Nơi thêm |
|---|---|---|
| Subagent để đọc nhiều tài liệu | Trace cho thấy context của stakeholder miner hoặc corpus builder thường xuyên vượt ngân sách | Tool `delegate` trong `shared/agents` |
| Memory dùng chung giữa các project (bài học, sở thích của người dùng) | Có yêu cầu mới | Một store riêng |
| MCP server để client bên ngoài đọc project | Nhóm làm client dòng lệnh | Adapter của các operation đọc trong Artifacts |
| Các persona agent tranh luận với nhau (report chương 7) | Kế hoạch nghiên cứu cần tới | Role mới dùng `AgentLoop`, có tool đọc transcript của persona khác |
| Decision model (Jev, #10) | Được bật trong cấu hình | Lời gọi đi qua `ModelClient` và ghi event `decision` |
| Dùng model khác nhau cho từng lượt của loop | Eval cho thấy có lợi | `RoleSpec` thêm model cho lượt tóm tắt |

## 15A. Design pattern của harness

Bảng này bổ sung cho bảng pattern ở [target design](../target-design.md) mục 6 và theo cùng một luật: một pattern chỉ được dùng khi nó giải quyết một vấn đề đang có. Cột "Vấn đề" nêu vấn đề đó. Bảng dùng để tra cứu nên không cần đọc lần lượt.

| Pattern | Vấn đề | Chỗ dùng | Class | Tài liệu |
|---|---|---|---|---|
| Ports and Adapters | Code của run phụ thuộc trực tiếp LangGraph và loại saver | Chạy graph và state đã lưu | `WorkflowWalker`, `CheckpointStore`; `GraphWalker`, `LangGraphCheckpointStore` | Mục 6.1 |
| Factory | Chọn saver theo cấu hình của process | Composition root | `CheckpointSaverFactory` | Mục 6.1 |
| Memento | Retry và chạy lại từ một bước cần state của thời điểm đó mà không lộ cấu trúc bên trong của runtime | State điều khiển trong checkpoint, chép sang run mới | `Checkpoint`, `CheckpointStore.fork` | Mục 6.1 |
| Idempotent Receiver | Node bị chạy lại khi process dừng sau commit nhưng trước checkpoint; tài liệu [interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) của LangGraph yêu cầu việc có tác dụng phụ trước `interrupt()` là idempotent | Commit của bước | `StepExecution` tìm khóa (`run_id`, `step_seq`) trước khi chạy | Mục 6.1 |
| Template Method | Mọi bước đi qua cùng trình tự: kiểm tra khóa, dựng context, chạy role, kiểm tra domain, commit; chỉ phần chạy role khác nhau | Thực thi bước | `StepExecution.run` gọi `AgentRole.execute` | Mục 11 |
| Strategy | Hai kiểu chạy của role | Role | `StructuredOutputAgent` (`structured_output`), `ToolLoopAgent` (`tool_loop`), chọn theo `execution.mode` của definition | Mục 12.1, `14-role-spec-as-data.md` |
| Strategy | Xử lý khi một section vượt ngân sách | Dựng context | `Overflow`: `RefuseOverflow`, `LatestOverflow`, `IndexOverflow` | `04-context-design.md` mục 2 |
| Strategy | Phạm vi đọc ký ức theo role | Dựng ký ức | `MemoryScope`: `OwnScope`, `InputsScope`, `RunScope` | `13-agent-memory.md` mục 5 |
| Builder | Context có nhiều phần, thứ tự và ngân sách khác nhau, ghép từng bước rồi mới ra messages | Dựng request | `ContextBuilder`, `TaskBriefBuilder` | `04-context-design.md` mục 2, 3 |
| Registry | Definition gọi tên nguồn, tool, overflow, phạm vi; code phải tìm ra cài đặt theo tên và báo lỗi khi tên lạ | Catalog của role spec | danh mục tool của workflow, `SourceRegistry`, `OverflowRegistry`, `MemoryScopeRegistry` | `14-role-spec-as-data.md` mục 5 |
| Command và Unit of Work | Role đề xuất thay đổi; thay đổi được kiểm tra, trả lỗi về model, rồi áp một lần trong một transaction | Ghi kết quả | `ChangeSet` gồm lệnh `AddEntry`, `Supersede`, `SetLifecycle`, `AddLink`; áp trong commit của bước | `03-tools-design.md` mục 4 |
| Specification | Check của validator do code làm có danh sách cố định, mỗi check một id (R6 của [open points review](11-open-points-review.md)); luật cặp link và vòng link dùng lại ở nhiều chỗ | Check của code | `CheckSpec` theo id (`RequirementHasStory`, `EpicNotEmpty`, `LinkPairAllowed`, `NoCycle`), đăng ký trong registry | `11-open-points-review.md` mục 5 |
| Decorator | Thêm budget, retry, trace, cache quanh lời gọi model mà không sửa provider | Model gateway | `BudgetDecorator`, `TransientRetryDecorator`, `TracingDecorator`, `CacheDecorator` | Mục 10.2 |
| Composite | Gửi cùng một span tới nhiều nơi (file JSONL, OTLP) | Tracing | nhiều span processor trong `TracerProvider` của OTel | `05-tracing-design.md` |
| Null Object | Code mở span ở mọi chỗ, kể cả khi tắt trace | Tracing, test | API của OTel khi SDK chưa được cấu hình | `05-tracing-design.md` |
| Chain of Responsibility | Các kiểm tra trước mỗi bước (giới hạn bước, chi phí, hủy) | Giữa hai bước | `StepGuard` (đã có trong `../target-design.md`) | Mục 10.4 |
| Replay lời gọi (memoize theo key của request) | Loop dừng để hỏi người dùng hoặc process dừng giữa bước; chạy tiếp không được gọi lại model cho lượt đã xong, và change set phải giống hệt | Agent loop | Middleware `Replay` với port `CallStore`; các call ghi chạy lại theo thứ tự và dựng lại `ChangeSet` | `20-agent-loop.md` mục 4, 5 |
| Prompt chaining có cổng (theo [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents) của Anthropic: "add programmatic checks (see 'gate') on any intermediate steps") | Agent viết bản nháp xong mới hỏi, câu trả lời không tới bản nháp (S11 của `19-run-state.md`) | Role hỏi trước khi viết: planner, persona generator, requirement engineer | Một lần gọi hỏi với output nhỏ, node `ask_*` làm cổng, rồi lần gọi viết; `_ask_before_writing`, `_route_after_author`, `_back_to`. Đã áp dụng | `03-tools-design.md` mục 5.4 |
| Parameter Object | Ba role hỏi trước khi viết truyền cùng bốn thông tin (role, node hỏi, output câu hỏi, task) cho cùng một helper | Hỏi trước khi viết | `AskFirst` (`PLANNER_ASKS`, `PERSONAS_ASK`, `SPEC_ASKS`). Đã áp dụng | `03-tools-design.md` mục 5.4 |
| Externalized Configuration | Giới hạn câu hỏi (số câu hỏi, số lựa chọn) lặp lại ở prompt, mô tả field và phần kiểm tra câu hỏi | Definition của workflow | `question_rules` trong definition; `question_rules()` đọc cho review, output model và `_invoke`. Đã áp dụng | `../prompts.md` mục 5 |

Nhóm đã xét hai pattern sau và không dùng:

- **Observer cho event của run.** Event được ghi vào bảng `run_events` và stream đọc từ bảng này, nên bên ghi và bên đọc đã tách khỏi nhau. Thêm observer trong process chỉ tạo ra một đường truyền thứ hai cho cùng dữ liệu.
- **Singleton cho registry.** Registry được tạo ở composition root rồi truyền vào, nên mỗi test có thể dùng một registry riêng.

## 16. Decision record

Sáu quyết định dưới đây đang ở trạng thái đề xuất. Với A4 và A6, nhóm đã duyệt một phần, và phần đó được ghi ở cột cuối.

| Mã | Quyết định | Lý do chính | Phần đã duyệt |
|---|---|---|---|
| A1 | Thứ tự các bước cố định; mỗi role chọn chạy một lần hay chạy thành loop | Review point và chi phí vẫn biết trước, còn model tự sửa được lỗi trong bước | |
| A2 | Agent ghi vào change set; Execution lưu change set trong một transaction | Role không ghi DB; model nhận được lỗi; output chỉ gồm phần thay đổi | |
| A3 | Checkpointer lưu state điều khiển, database lưu dữ liệu domain, và hai nơi được nối bằng khóa của bước (S4) | Run tự chạy tiếp được và nhóm không phải bảo trì resume và retry tự viết. Cần sửa một tiêu chí trong report | |
| A4 | Agent loop là `create_agent` của LangChain, bọc trong `shared/agents` với middleware riêng; lời gọi được replay qua `CallStore` | Middleware giữ thứ tự ghi; replay giúp run chạy tiếp mà không gọi lại model, với checkpoint không tăng theo bình phương số lượt | O1 ngày 2026-12-16 (DR1, DR2); đổi sang O2 ngày 2026-12-28 sau các spike |
| A5 | Phần không biết domain nằm ở `shared/agents` và `shared/observability` | Nhiều module cùng dùng | |
| A6 | Không lưu trace trong database; gửi tới MLflow khi phát triển và ghi JSONL khi chạy eval | Chỉ nhóm phát triển cần trace, nên bảng và trang xem riêng là chi phí không cần thiết | Không có bảng trace, ngày 2026-12-16 (DR5) |

Các mã DR được giải thích ở [design review](21-design-review.md) mục 6.
