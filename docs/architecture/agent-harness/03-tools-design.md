# Thiết kế tool cho các agent role

- **Loại tài liệu:** thiết kế, bản nháp chưa duyệt chung.
- **Nội dung:** tool cho các role, change set, dùng lại read tool của assistant.
- **Căn cứ:** nguyên tắc về tool ở [agent harness concepts](../../learning/agent-harness-concepts.md) mục 5; hiện trạng ở [current state gap](02-current-state-gap.md) mục 4. Vị trí code theo cấu trúc module của `../target-design.md`. Mã nguồn trong ngoặc vuông, như [T1], tra ở [agent harness concepts](../../learning/agent-harness-concepts.md) mục 11.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Mục tiêu và ngoài phạm vi](#1-mục-tiêu-và-ngoài-phạm-vi)
- [2. Nguyên tắc áp dụng cho repo này](#2-nguyên-tắc-áp-dụng-cho-repo-này)
- [3. Phần trừu tượng: Tool và AgentLoop](#3-phần-trừu-tượng-tool-và-agentloop)
- [4. Change set: ghi từng phần thay cho viết lại toàn bộ](#4-change-set-ghi-từng-phần-thay-cho-viết-lại-toàn-bộ)
- [5. Danh mục tool](#5-danh-mục-tool)
- [6. Tool của từng role](#6-tool-của-từng-role)
- [7. Mô tả tool là dữ liệu, không có version](#7-mô-tả-tool-là-dữ-liệu-không-có-version)
- [8. Dùng lại read tool của assistant](#8-dùng-lại-read-tool-của-assistant)
- [9. Kiểm thử và đo](#9-kiểm-thử-và-đo)
- [10. Điểm cần quyết định](#10-điểm-cần-quyết-định)

---

## 1. Mục tiêu và ngoài phạm vi

Mục tiêu:

1. Role cần tra cứu thì tra cứu qua read tool, thay vì nhận toàn bộ dữ liệu trong prompt.
2. Role tạo kết quả ghi từng thay đổi nhỏ vào một change set. Domain rule kiểm tra từng thay đổi ngay khi role ghi, và lỗi được trả về cho model.
3. Bỏ dần các hàm sửa output (`_normalize_*`, `_keep_valid`, `_salvage_observations`) và fallback. Lỗi nào code phát hiện được thì trả về để model sửa.
4. Workflow và assistant dùng chung tool đọc; mỗi truy vấn chỉ có một cài đặt.

Tài liệu này không xét role mới, thay đổi khung workflow, và tool có tác động ra bên ngoài hệ thống, trừ tool tìm kiếm.

## 2. Nguyên tắc áp dụng cho repo này

| Nguyên tắc ([T1]) | Áp dụng |
|---|---|
| Ít tool, đúng việc | Mỗi role nhận từ 3 đến 8 tool; không bọc từng method của repository |
| Namespacing | Tiền tố theo nhóm: `entries_`, `transcript_`, `sources_`, `web_`, `change_`, `step_` |
| Trả ngữ cảnh có nghĩa | Tham chiếu bằng key của item (`RR-003`, `PER-001#4`), không bằng UUID; tiêu đề đi kèm key |
| Tiết kiệm token | Mặc định `concise`; danh sách có `limit` và báo số còn lại; nội dung dài cắt theo ký tự với thông báo |
| Lỗi có hướng dẫn | Lỗi nêu trường sai, giá trị nhận được, giá trị hợp lệ gần nhất |
| Mô tả như viết cho người mới | Mỗi tool một file `.md`, không có version, mọi role dùng chung (mục 7) |
| Cải thiện bằng eval | Trace ghi mọi tool call; eval đo lỗi tham số và lần gọi thừa (mục 9) |

Ràng buộc riêng của hệ thống:

- **Role không ghi DB.** Report chương 5 quy định step execution kiểm tra kết quả bằng domain rule rồi lưu trong một transaction khi bước kết thúc. Write tool vì vậy chỉ ghi vào change set trong bộ nhớ (mục 4).
- **Một luật, một nơi.** Change set được kiểm tra bằng chính domain rule của Artifacts, tức là cùng luật áp dụng cho request của người dùng.
- **Workflow không import module khác ngoài domain của Artifacts.** Tool của workflow đọc dữ liệu qua các required interface (`Entry reader`, `Upload reader`, `Message reader`, `Comment reader`, `Document search`) mà Execution cài đặt.

## 3. Phần trừu tượng: Tool và AgentLoop

Phần này không biết domain, nên thuộc shared code (`shared/agents/`, xem `07-target-architecture.md` mục 3). Nó không import module nào.

```python
# shared/agents/tools.py
class AgentTool(BaseTool):         # a tool of LangChain; its arguments model names it
    access: ToolAccess             # read or write
    ends_loop: bool = False        # a call that is taken hands in the work
    parallel: bool = False         # runs beside the other parallel reads of its turn
    recorded: bool = False         # its results are kept for a rerun of the step
    alone: bool = False            # must be the only call of its turn (ask_user)
    subjects: CallSubjects         # what a call that worked was about, for the notes

@read_tool(Args, parallel=..., recorded=..., subjects=lambda call: [...])
@write_tool(Args, ends_loop=...)
@ask_tool(Args)
def run(call: Args) -> str: ...    # returns what the model reads

class ToolError(Exception):        # raised by a tool; goes back to the model with its code
    def __init__(self, code: ToolErrorCode, message: str, hint: str | None = None) -> None: ...

# shared/agents/loop.py
class AgentLoop:                   # create_agent of LangChain with the middleware of the loop
    def __init__(self, client: ModelClient, tools: Sequence[AgentTool],
                 limits: LoopLimits, words: LoopWords, *,
                 keeping: LoopKeeping | None = None) -> None: ...
    def run(self, messages: Sequence[ChatMessage]) -> LoopOutcome: ...

@dataclass(frozen=True)
class LoopKeeping:                 # context size, the store of calls, where notes go
    context: LoopContext | None = None
    calls: CallStore | None = None
    notes: NoteSink | None = None
```

Phần này đã có code; mọi role chạy thành loop đều dùng nó, kể cả vòng tìm của corpus builder. `AgentLoop` bọc `create_agent` của LangChain; lý do chọn và thứ tự middleware ở [target architecture](07-target-architecture.md) mục 7. Các điểm chính:

- Tool được khai báo bằng decorator trên một hàm nhận tham số đã kiểm tra. Tool nhận dữ liệu của bước khi được tạo (closure), nên loop không cần biết kiểu của context.
- Tool ghi chạy theo thứ tự model viết và chờ các call viết trước nó; tool đọc có `parallel` chạy cùng lúc với các tool đọc song song khác của lượt. Tool có `ends_loop` chạy sau cùng.
- Tool có cờ `recorded` khi kết quả của call có thể khác nếu gọi lại (tool đọc entry, transcript và nguồn, tool tìm web). Middleware `Replay` giữ kết quả của call đó cho bước, nên lần chạy lại của bước trả đúng kết quả cũ ([agent loop](20-agent-loop.md) mục 4.2).
- Mỗi call thành công tạo một note `tool` cho mỗi subject của nó: tiêu đề của loại item, item hoặc tài liệu mà call đọc, hoặc câu tìm. Tool ghi tự tạo note cho từng item đã ghi hay đã bỏ, vì một call có thể ghi một phần danh sách. Câu model viết cạnh các call của một lượt thành note `doing`. Client hiện các note `tool` bằng tiêu đề và câu chữ của tool trong mục `tools` của definition.
- `LoopLimits.max_tool_calls` là giới hạn chung, chỉ đếm các call thành công của tool không kết thúc loop. Ở lượt cuối, hoặc khi hết call, model chỉ nhận các tool hand-in.
- Câu chữ của loop do bên gọi truyền vào, vì phần dùng chung không chứa câu chữ mà model đọc.

Tool kết thúc loop chỉ được nhận một lần trong một response, và chỉ khi mọi call khác của response đó không có lỗi mà model sửa được (tham số sai, tên tool không có, `ToolError`). Khi có lỗi như vậy, bài nộp bị từ chối, nên model đọc lỗi rồi nộp lại ở lượt sau. Call bị từ chối chỉ vì hết `max_tool_calls` không chặn việc nộp. Mỗi call được ghi một span `execute_tool` có tham số và nội dung model đọc; lý do dừng của loop được ghi vào log. Khi model trả lời mà không gọi tool, `LoopOutcome.answer` giữ câu trả lời đó.

Lỗi do model gây ra không làm bước thất bại: tham số sai schema, tham số không phải JSON, tên tool không có, và `ToolError` mà tool ném đều được trả về model dưới dạng tool result có `status="error"`, với nội dung `{"error": {"code", "message", "hint"}}` theo [error codes](18-error-codes.md) mục 5. Mã lỗi cũng được ghi vào attribute `error.type` của span `execute_tool`. Bước chỉ dừng trong hai trường hợp: loop chạm giới hạn, hoặc có lỗi không do model gây ra (ví dụ DB mất kết nối). Lỗi hạ tầng được ném lên như hiện tại để `safe_node` xử lý.

## 4. Change set: ghi từng phần thay cho viết lại toàn bộ

### 4.1 Hiện trạng

Ví dụ analyst: model trả `AnalystOutput` chứa mọi item mới và mọi item đổi; node gọi `ArtifactSink.add_item`, `supersede`, `add_link` cho từng phần; trước đó 5 hàm `_normalize_*` sửa enum, topic và link. Trên run demo, mỗi lần gọi analyst sinh khoảng 8.450 token output.

**Đã làm.** `ChangeSet` nằm trong `modules/artifacts/domain/change_set.py`, các loại thay đổi nằm trong `modules/artifacts/domain/changes.py`, và luật của từng loại thay đổi nằm trong `modules/artifacts/domain/entry_rules.py`. Node đọc qua `EntryReader` và ghi qua `StepChanges`, hai phần của `StepContext`; `StepChanges` chỉ ghi vào change set của bước. Node trao `StepResult` cho `RunWalker`, và `RunWalker` lưu change set khi bước thành công. Bước thất bại không để lại item, link hay report. Các tool ghi của analyst ở mục 4.3 đã có; `check_complete` chỉ có ở dạng tối thiểu (mục 4.3). Definition v2 cho analyst chạy `tool_loop` với prompt version 4; definition được sửa tại chỗ thay vì tạo version mới, vì mỗi lần chuyển một role sang loop mà tạo một version thì số definition tăng theo số role. Definition v2 cũng cho requirement_engineer chạy `tool_loop` với prompt version 4 và các tool `entries_overview`, `entries_read`, `change_add_spec_requirement`, `change_supersede`, `change_review`, `step_submit`. So với bảng ở mục 6, `entries_trace` và `ask_user` chưa có: engineer vẫn hỏi người dùng bằng một lượt gọi trước loop. Decision layer duyệt type và priority của mọi requirement trong một call của tool ghi, trong một lượt duyệt, ngay trước khi tool ghi chúng. `step_submit` của engineer từ chối khi specification chưa có requirement nào. Definition v2 cũng cho backlog_manager chạy `tool_loop` với prompt version 4 và các tool `entries_overview`, `entries_read`, `entries_coverage`, `change_add_backlog_item`, `change_supersede`, `change_review`, `step_submit`; `step_submit` của backlog_manager từ chối khi backlog chưa có item nào. Khi viết lại một item, tool giữ `delivery_status` của item cũ, vì trạng thái này do người dùng đặt; item mới có `todo`. Link tới key không có trong specification bị từ chối và trả lỗi về model, trong khi đường một lượt gọi của definition v1 bỏ qua link đó mà không báo. Tool ghi từ chối link `derived_from` tới item không phải analyzed requirement và trả lỗi về model. `_normalize_engineer_*` vẫn còn vì definition v1 chạy engineer bằng một lượt gọi.

### 4.2 Thiết kế

`ChangeSet` là đối tượng của bước, nằm trong `domain` của Artifacts (thuần, không I/O) để cả workflow và request dùng chung luật:

Đoạn code dưới đây là thiết kế cho role dạng loop. Code hiện có khác ở ba điểm: method nhận id thay cho key hoặc `ref`; thay đổi vi phạm luật ném `IntegrityError` thay vì trả danh sách `Violation`; và chưa có `remove`, `check_complete`. `summary` đã có; `all_or_nothing` bỏ mọi thay đổi của một khối khi khối đó ném lỗi bất kỳ, nên một tool gồm nhiều thay đổi (item và các link của nó) được ghi trọn hoặc không ghi gì.

```python
class ChangeSet:
    """Các thay đổi mà một bước dự định ghi lên artifact của project, chưa được lưu."""

    def add_item(self, artifact_kind: str, kind: str, ref: str, content: Mapping,
                 links: Sequence[LinkDraft], origin: Origin) -> list[Violation]
    def supersede(self, keys: Sequence[str], by_ref: str) -> list[Violation]
    def set_fields(self, key: str, fields: Mapping) -> list[Violation]   # chỉ trường lifecycle
    def add_link(self, source: str, link_type: str, target: str,
                 quote: QuoteDraft | None) -> list[Violation]
    def remove(self, ref: str) -> None                                       # bỏ thay đổi chưa lưu
    def summary(self) -> ChangeSummary                                       # cho model và trace
    def check_complete(self, rules: CompletenessRules) -> list[Violation]
```

Các thao tác đang có trong code:

| Thao tác | Kết quả |
|---|---|
| `create_artifact`, `change_artifact`, `summarize_artifact`, `approve_artifact` | Tạo artifact, đổi nội dung, đổi summary, duyệt artifact cùng các item còn `draft` |
| `add_item` | Item mới, ở cuối hoặc ở vị trí được chỉ định trong parent |
| `change_item` | Đổi trường lifecycle, item giữ nguyên key. Trường khác bị từ chối |
| `rewrite_item` | Nhận toàn bộ nội dung. Nội dung giống hệt thì không có thay đổi; chỉ khác trường lifecycle thì đổi tại chỗ; khác nội dung thì tạo item mới, đứng ở chỗ của item cũ và supersede item cũ |
| `move_item` | Đổi parent hoặc vị trí; các item bên trong đi theo. Vị trí chỉ tính các item hiện hành; item đã bị thay giữ chỗ cũ. Chưa có agent nào dùng, mới có endpoint di chuyển item dùng |
| `supersede_item` | Bỏ item mà không có item thay. Bị từ chối khi item còn chứa item khác |
| `add_link` | Link mới. Link `supersedes` đồng thời đánh dấu item đích là `superseded` và chuyển các item bên trong nó sang item nguồn |

Một thao tác vi phạm luật bị bỏ toàn bộ, kể cả khi nó gồm nhiều thay đổi như `rewrite_item`. Key do `ItemKeys` cấp: change set không biết cách đánh số, còn `SchemaItemKeys` đọc cách đánh số từ content schema.

- `Violation` là kiểu lỗi đã có trong `domain/errors.py`. Mỗi method chạy luật cục bộ ngay bằng các hàm đã có (`validate_content`, `check_link`, `check_quote`, `link_pair_allowed`, `has_cycle`): schema của kind, giá trị trong value list, link type hợp lệ giữa hai kind, key đích tồn tại (trong project hoặc trong change set), trích dẫn khớp nguyên văn với nội dung đích.
- `check_complete` chạy luật toàn cục khi model gọi `step_submit`: ví dụ mọi raw requirement có ít nhất một bằng chứng, không vòng `derived_from`.
- Để kiểm tra key đích và trích dẫn, `ChangeSet` nhận một `EntryLookup` (interface đọc). Hiện tại, `SqlEntryLookup` đọc thẳng từ database mỗi khi được hỏi, và `StagedEntryLookup` đặt các thay đổi của bước lên trên. Cách này giữ khoảng thời gian mà dữ liệu có thể cũ ngắn như trước. Khi bước dừng giữa loop và chạy lại ([20](20-agent-loop.md) mục 5.2), lookup cần đổi sang snapshot đọc lúc bắt đầu bước để áp lại cùng các call cho cùng kết quả.
- Step execution lưu change set trong một transaction khi bước kết thúc. Nếu lúc lưu một item đích đã đổi version (người dùng sửa trong lúc chạy), `StaleItemError` được ném, không thay đổi nào của bước được lưu và run kết thúc với mã `item_conflict`.
- Số của key được lấy từ bộ đếm của project ngay khi item được thêm vào change set. Bước thất bại vì vậy để lại khoảng trống trong dãy số; số đã cấp không được dùng lại.
- Report của bước được giữ lại và chỉ được gửi sau khi change set đã lưu. Note vẫn được gửi ngay trong lúc bước chạy. Event `artifact_created` và `artifact_delta` được gửi khi bước kết thúc.

### 4.3 Tool ghi tương ứng

| Tool | Gọi | Trả cho model |
|---|---|---|
| `change_add_<kind>`, một tool cho mỗi loại item (`change_add_raw_requirement`, `change_add_latent_need`, ...) | với mỗi draft trong `items`, theo thứ tự, trong một `all_or_nothing` riêng: `ChangeSet.add_item` hoặc `rewrite_item`, rồi `add_link` cho từng field link của draft | `Written (raw_requirement): r1 as RR-004, r2 as RR-005`; khi có item bị từ chối, call trả lỗi gồm các item đã ghi và vị trí, `ref`, lý do của từng item bị từ chối, để model chỉ gửi lại các item đó |
| `change_supersede` | `StepChanges.drop_item` cho mọi key, trong một `all_or_nothing`: item do chính bước thêm thì `ChangeSet.withdraw_item` rút khỏi change set cùng các link đi ra của nó, như chưa từng ghi; item mà link khác của bước trỏ tới, item đã thay chỗ item khác, và item của bước trước thì `ChangeSet.delete_item` xoá mềm: item rời khỏi danh sách, version mới có lý do `deleted`, các version cũ vẫn giữ. `rejected` vẫn chỉ là quyết định của người dùng, và không có xoá hẳn. Item được item khác thay chỗ (link `supersedes`) mới có trạng thái `superseded` | xác nhận, hoặc lỗi khi một key không phải item hiện hành của document |
| `change_review` | `ChangeSet.summary` | key của các item đã thêm, đã đổi, đã bỏ và số link đã thêm |
| `step_submit` | kiểm tra document có ít nhất một item hiện hành của mỗi loại bắt buộc của bước (analyst: `raw_requirement`, `analyzed_requirement`); node ghi `report`, `summary`, `key_findings`, `open_questions`, `review` sau khi loop kết thúc | kết thúc loop, hoặc lỗi `rule_violation` nêu loại item còn thiếu |

Output có cấu trúc của bước (report cho người dùng, summary của artifact, review brief) được truyền bằng tham số của `step_submit`, nên vẫn có schema và vẫn được kiểm tra.

So với thiết kế ban đầu, phần đã làm khác ở ba điểm:

- Mỗi loại item có tool riêng, với schema là draft của loại đó trong output của role. Schema riêng cho model biết đúng field của từng loại, và link nằm trong draft nên item và link được ghi cùng nhau; vì vậy không cần `change_add_link` riêng.
- Không có `change_set_status`. Model đổi trường lifecycle bằng cách ghi lại item với key làm `ref`; `rewrite_item` đổi tại chỗ khi chỉ trường lifecycle khác.
- Mỗi call của `change_add_<kind>` ghi một danh sách item cùng loại (`items`, tối đa `agents.write_tools.max_items`). Eval ngày 2026-12-28 cho thấy khi mỗi call chỉ ghi một item, analyst dùng hết giới hạn tool call cho raw requirement trong cả 12/12 run và không còn call nào cho analyzed requirement.
- Mỗi loại item có hai bước chuẩn bị tùy chọn trước khi ghi: `revision` nhận cả danh sách draft của call (ví dụ requirement engineer xét lại loại và độ ưu tiên của các requirement trong call), còn `preparation` nhận từng draft và có thể ném `ToolError` để từ chối riêng draft đó (ví dụ stakeholder miner trích bằng chứng đúng như tài liệu viết). Draft bị từ chối ở bước này được báo như các draft bị từ chối khác, và các draft còn lại vẫn được ghi.
- `check_complete` chỉ có ở dạng tối thiểu: `step_submit` từ chối khi document thiếu loại item bắt buộc của bước. Luật của từng call (schema, value list, link, trích dẫn, closed field như topic của plan) kiểm tra phần còn lại.

### 4.4 So sánh với cách hiện tại

| Tiêu chí | Một lần structured output (hiện tại) | Change set qua tool (đề xuất) |
|---|---|---|
| Token ra mỗi bước | tỷ lệ với toàn bộ artifact | tỷ lệ với số thay đổi |
| Lỗi của model | code sửa hoặc bỏ, model không biết | model nhận lỗi và sửa trong lượt sau |
| Số lần gọi model | 1 (tối đa 3 khi parse lỗi) | nhiều lượt; mỗi lượt input lớn dần. Số lượt tỷ lệ với số vòng sửa, không với số item, vì một lượt chứa nhiều tool call song song (mục 4.5) |
| Chi phí | thấp hơn khi artifact nhỏ | thấp hơn khi artifact lớn hoặc khi rework chỉ đổi vài item |
| Độ phức tạp code | node lớn, nhiều hàm sửa | thêm loop và change set; node nhỏ lại |
| Rủi ro | output dài dễ hỏng; code âm thầm sửa output làm ẩn lỗi của prompt | model gọi tool lặp; cần giới hạn lượt và đo |

Chi phí theo số lượt là điểm cần đo trước khi chọn cho từng role (mục 10, D-T1). Với rework (sửa vài item theo lỗi validator), change set gần như chắc chắn rẻ hơn viết lại toàn bộ.

### 4.5 Nhiều tool call trong một lượt

Model có thể trả nhiều tool call trong một response. Theo tài liệu [parallel tool use](https://platform.claude.com/docs/en/agents-and-tools/tool-use/parallel-tool-use) của Anthropic, tính năng này bật mặc định và tắt bằng `disable_parallel_tool_use` trong `tool_choice`. Kết quả của mọi call được trả trong một user message duy nhất, mỗi call một `tool_result`, và các `tool_result` đứng trước mọi text của message đó. Provider tương thích OpenAI có tính năng tương ứng (`parallel_tool_calls`); model đang dùng cần được thử trước (D-T4).

Một lượt ghi của analyst vì vậy có dạng: một response chứa ba `change_add_raw_requirement`, mỗi call ghi raw requirement của một persona; harness chạy cả ba call theo thứ tự và trả ba kết quả trong một message. Model nhận mọi lỗi cùng lúc và sửa trong lượt sau. Ở lượt cuối, và khi đã hết tool call, model chỉ nhận tool nộp bài, để không dùng lượt đó cho một call khác.

Quy tắc của harness:

- Chạy các call của một response theo đúng thứ tự model viết. Tài liệu của Anthropic để thứ tự chạy cho harness quyết định; chạy theo thứ tự viết cho phép một `change_add_link` dùng `ref` của item vừa thêm ở call trước trong cùng response.
- Một call lỗi không dừng các call sau. Call phụ thuộc vào call lỗi (link tới `ref` không được thêm) nhận lỗi riêng, nêu rõ call nào nó phụ thuộc. Tài liệu của Anthropic hướng dẫn cùng cách: call không được chạy vẫn nhận một `tool_result` có `is_error`.
- `max_tool_calls` (D-T2) đếm từng call, không đếm từng lượt.
- Prompt của role có loop ghi rõ: các thay đổi độc lập với nhau gửi trong một response; chỉ chờ kết quả khi call sau cần kết quả của call trước. Tài liệu của Anthropic có câu mẫu cùng ý ("invoke all relevant tools simultaneously rather than sequentially").
- `step_submit` và `ask_user` (mục 5.4) chạy sau mọi call khác của cùng response.

### 4.6 Bước trung gian: lượt sửa trên structured output

Trước khi chuyển một role sang loop, có thể giữ một lần structured output nhưng bỏ việc sửa âm thầm: node chạy luật của `ChangeSet` trên output, và khi có lỗi thì gọi model thêm một lượt với output cũ và danh sách lỗi, yêu cầu trả bản đã sửa. Cách này cho model nhận lỗi và sửa mà chưa cần agent loop, dùng lại được `ChangeSet` của mục 4.2, và tạo một baseline để so sánh với loop ở D-T1. Hạn chế của cách này là lượt sửa vẫn phải viết lại toàn bộ output.

### 4.7 Câu trả lời sai của model: phần chung và phần riêng

Model trả giá trị sai ở nhiều chỗ: field của structured output, tham số của tool, key của item, lựa chọn của router, lời gọi của assistant. Hiện mỗi chỗ tự xử lý: có chỗ code đoán giá trị gần đúng, có chỗ lặng lẽ bỏ, có chỗ gọi lại model mà không nói lỗi gì. Thiết kế dùng một luật và một cơ chế cho mọi chỗ; mỗi chỗ chỉ khai báo phần riêng của nó.

**Luật.** Code tự nhận một giá trị khi nó chỉ khác hình thức với giá trị hợp lệ, vì trả lỗi trong trường hợp đó tốn thêm một lượt model mà không thêm thông tin. Khi phải đoán ý của model thì trả lỗi kèm giá trị gần nhất, vì đoán sai sẽ gắn item vào chủ đề khác mà không ai biết. Bảng sau áp dụng luật này cho năm mức so khớp của `match_plan_value` trong `nodes.py`:

| Mức hiện tại | Ví dụ, với thuật ngữ `Library staff.` | Trong target design |
|---|---|---|
| 1. Giống hệt | `Library staff.` | Nhận |
| 2. Khác chữ hoa, khoảng trắng, dấu câu ở đầu hoặc cuối | `library staff` | Nhận, lưu theo cách viết của danh sách |
| 3. Thuật ngữ nằm trong giá trị | `Library staff on night shifts` | Trả lỗi kèm giá trị gần nhất |
| 4. Giá trị là một phần của thuật ngữ | `Library` | Trả lỗi kèm giá trị gần nhất |
| 5. Trùng từ 70% từ có nghĩa | `Staff in the library` | Trả lỗi kèm giá trị gần nhất |

**Phần chung**, không biết domain:

| Thành phần | Vị trí | Trách nhiệm |
|---|---|---|
| `Vocabulary` | `shared/types`, vì `domain` của Artifacts cũng dùng | một danh sách giá trị hợp lệ: tìm giá trị cùng nghĩa và giá trị gần nhất |
| `ValidationIssue` | `shared/types` | một lỗi của câu trả lời: đường dẫn field, giá trị nhận được, lý do, giá trị gần nhất. Lỗi của Pydantic và `Violation` của domain đều đổi được sang kiểu này |
| `describe_issues` | `shared/agents` | viết danh sách lỗi thành một thông báo cho model, cùng một định dạng ở mọi nơi |
| Lượt sửa của structured output | `shared/agents` | chạy schema, rồi các check được đưa vào; có lỗi thì gọi lại model với câu trả lời cũ và thông báo lỗi. Lỗi schema và lỗi của check dùng chung một giới hạn số lần |
| `AgentLoop` | `shared/agents` (mục 3) | cùng việc đó cho tham số của tool; thông báo trả về trong tool result có `status="error"` |

```python
@dataclass(frozen=True)
class Vocabulary:
    """Các giá trị hợp lệ của một field, theo đúng cách viết của danh sách."""

    values: tuple[str, ...]
    form: Callable[[str], str] = plain_form   # bỏ chữ hoa, khoảng trắng thừa, dấu câu ngoài cùng

    def same_as(self, value: str) -> str | None:
        """Giá trị có cùng dạng với `value`; None khi không có hoặc khi có nhiều hơn một."""

    def closest_to(self, value: str) -> str | None:
        """Giá trị gần nhất, chỉ để đưa vào thông báo lỗi, không dùng để thay `value`."""

type Check[T] = Callable[[T], Sequence[ValidationIssue]]
```

**Phần riêng**, do module sở hữu khai báo: danh sách giá trị lấy từ đâu, hai cách viết nào là cùng một giá trị, check nào chạy thêm, và làm gì khi hết số lần sửa.

| Chỗ dùng | Phần riêng | Khi hết số lần sửa |
|---|---|---|
| Chủ đề, loại stakeholder | danh sách từ plan | field optional thì để trống và ghi event `repair`; field bắt buộc thì bước thất bại |
| Tên nhóm stakeholder | tên các nhóm đã có; tên không khớp là nhóm mới, không phải lỗi | không áp dụng |
| Field có value list (priority, loại mâu thuẫn, kết quả check, loại nguồn) | value list của definition; bỏ các bảng từ đồng nghĩa và giá trị mặc định trong `nodes.py` | như hàng đầu, trừ field khai báo giá trị dự phòng (`last_resort` của `ClosedField`, đặt cạnh nơi khai báo field): field đó nhận giá trị dự phòng, ghi warning vào log và event vào span. Mặc định vẫn là lỗi. Hiện có hai field: kết quả check (`failed`) và category của issue validation (`other`) |
| Key của item trong link | key của item đang có và item trong change set; `form` riêng, vì `RR-3` và `RR-003` cùng một key. Kind của đích do `link_pair_allowed` kiểm tra | bỏ link đó và ghi event `repair`; bước thất bại nếu thiếu link bắt buộc |
| Trích dẫn | `check_quote` của Artifacts, không dùng `Vocabulary` vì trích dẫn phải khớp với văn bản | như hàng trên |
| Tham số của tool | schema của tool | model nhận lỗi và tự quyết định; giới hạn của loop áp dụng |
| Assistant | schema của `AssistantStep`, tên tool, key | chuyển message cho workflow như hiện nay |
| Chấm trang tìm được | schema của `PageLabels`, trích dẫn phải có trong trang | không gọi lại: nhãn là `unknown`, vì nhãn chỉ dùng để xếp thứ tự |

Các chỗ sau không thuộc cơ chế này:

- `_reachable_target` đổi node mà router chọn khi project chưa có dữ liệu cho bước đó. Lựa chọn của model đã đúng định dạng, nên đây là luật của workflow, không phải việc sửa câu trả lời sai.
- Ghi chú quá dài được cắt ở ranh giới từ (`fit_note`), vì nội dung không bị đổi nghĩa.
- Văn bản tự do không có danh sách để so; chất lượng của nó do eval đo.

Cách chia này giống Pydantic AI: lỗi của structured output và lỗi của tham số tool đều quay về model qua `ModelRetry` và có giới hạn số lần, còn ứng dụng chỉ thêm hàm kiểm tra của nó ([output](https://pydantic.dev/docs/ai/core-concepts/output/), [tools](https://pydantic.dev/docs/ai/tools-toolsets/tools-advanced/)). Luật "khác hình thức thì nhận" và bảng phần riêng là quyết định của thiết kế này.

**Cổng gọi model.** Mọi lần gọi model đi qua `ModelClient` (`CheckedModelClient` trong `modules/model_access/application/client.py`), để không chỗ nào bỏ qua được việc kiểm câu trả lời:

- `structured` bắt buộc nhận danh sách `ClosedField`: field nào lấy giá trị từ danh sách, danh sách đó là gì, và làm gì khi không có giá trị phù hợp. Chỗ gọi không có field như vậy phải ghi rõ `SCHEMA_SAYS_ALL`.
- Package `llm` chỉ đưa ra `ModelClient`, không đưa ra chat model của LangChain. Một import contract cấm mọi module khác import `llm.factory`, nên việc gọi model ngoài cổng làm CI thất bại.
- Mỗi lần gửi lỗi về model và mỗi lần hết lượt sửa được ghi vào log và vào span hiện tại, kèm đường dẫn field và giá trị nhận được.

**Phân loại lỗi.** Chỉ lỗi do model gây ra mới được gửi về model:

| Lỗi | Xử lý |
|---|---|
| Câu trả lời sai schema, không phải JSON, hoặc bị cắt vì quá dài | Gọi lại, kèm danh sách lỗi; model viết lại toàn bộ, vì không có câu trả lời đọc được để giữ |
| Câu trả lời đúng schema nhưng có giá trị ngoài danh sách | Giữ câu trả lời; model chỉ chọn lại các giá trị đó qua một schema nhỏ (`Choices`), nên phần còn lại không đổi và lượt sửa ngắn |
| Mất kết nối hoặc lỗi khác của provider | Gọi lại với cùng message, không báo lỗi cho model |
| Hết budget | Dừng, không gọi lại |

**Giới hạn.** `llm.answer_max_attempts` là tổng số lần gọi cho một câu trả lời, gồm lần viết và các lần sửa. Mỗi lần gọi đều được kiểm budget trước và ghi usage sau. Thông báo lỗi cắt mỗi giá trị ở 200 ký tự và nêu tối đa 20 lỗi, vì câu trả lời hỏng có thể rất dài.

**Trạng thái.** Đã có trong code: `Vocabulary`, `ValidationIssue`, `describe_issues`, `ClosedField`, `ModelClient`, và các field lấy giá trị từ plan hoặc value list của analyst, requirement engineer, persona generator, corpus builder và validator. Mức 3 đến 5 của `match_plan_value` đã bỏ. Chưa có: key trong link và trích dẫn (chờ `ChangeSet`). `AgentLoop` đã trả lỗi của tham số tool về model (mục 3). Phần này được làm trước eval baseline của [migration plan](08-migration-plan.md); test hiện chỉ xác nhận cơ chế, chưa có số liệu về ảnh hưởng tới chất lượng và chi phí.

## 5. Danh mục tool

Mọi tool đọc trả mặc định dạng gọn (`concise`): key, kind, tiêu đề hoặc dòng đầu; `detailed` trả toàn bộ prompt view của item (cùng định dạng `views.prompt_view` hiện có).

### 5.1 Đọc entry

| Tool | Tham số | Trả về | Cài đặt qua |
|---|---|---|---|
| `entries_overview` | không | số item theo kind của mỗi artifact, version, trạng thái review | Entry reader |
| `entries_list` | `kind`, `after_key?`, `response_format` (`concise` hoặc `detailed`) | item hiện hành của kind theo thứ tự key, mỗi lần một trang gồm các item trọn vẹn trong giới hạn `agents.read_tools.max_chars`; trang chưa hết kết thúc bằng dòng nói số item còn lại và key để đọc tiếp | Entry reader. Đã làm: số item mỗi trang lấy từ `agents.read_tools.max_keys` thay cho tham số `limit`, key của item cuối thay cho `cursor`; chưa có `status?` |
| `entries_read` | `keys` (tối đa 20), `response_format` | item trọn vẹn theo key, trong giới hạn `agents.read_tools.max_chars`; các key bị để lại được nêu ở cuối để đọc ở lần gọi sau | Entry reader |
| `entries_read_artifact` | `artifact_kind` | nội dung của artifact (cả phần không phải item, ví dụ plan và definitions), danh sách key của item | Entry reader; đóng #137 |
| `entries_search` | `query`, `kinds?`, `response_format` | item hiện hành chứa mọi từ của truy vấn, tốt nhất ở trên, kèm đoạn trích quanh chỗ khớp; tối đa `agents.read_tools.max_matches` item, và một dòng nói còn bao nhiêu item khớp | Thiết kế chi tiết ở [22 Item search](22-item-search.md). Mọi role chạy loop có tool này qua `tools_of_every_loop_role` của definition |
| `entries_trace` | `key`, `direction` (`backward`: về các item nguồn, hoặc `forward`: tới các item làm ra từ nó) | link và trích dẫn của item | Entry reader; Execution cài bằng `Traceability` của Trace links, vì Workflow không import Trace links |
| `entries_coverage` | `from_kind`, `to_kind`, `link_type` | item hiện hành của `to_kind` mà chưa item hiện hành nào của `from_kind` link tới bằng `link_type` (ví dụ requirement chưa có user story: `from_kind` là backlog_item, `to_kind` là spec_requirement, `link_type` là derived_from) | Entry reader; tính bằng code, gồm cả link mà bước đang ghi |

### 5.2 Transcript, nguồn và tài liệu

| Tool | Tham số | Trả về | Cài đặt qua |
|---|---|---|---|
| `transcript_read` | `persona`, `from?`, `to?` | message theo key `PER-001#n` | Entry reader |
| `transcript_search` | `query`, `personas?` | message chứa các từ của cụm theo đúng thứ tự, có dấu hay không dấu đều khớp, từ cuối khớp cả phần đầu của từ dài hơn; kèm key | Entry reader; dùng chung phép khớp với `entries_search` |
| `sources_read` | `key`, `first_char?` | một trang của văn bản tài liệu dưới dạng JSON: `content`, `length` và `next_char` (null ở trang cuối) | Entry reader. Đã làm: độ dài trang lấy từ `agents.read_tools.max_chars` thay cho tham số `length`, trang được cắt sau một từ trọn vẹn |
| `sources_find_quote` | `key`, `quote` | JSON: `verbatim` true kèm cụm từ đúng như tài liệu viết, hoặc `verbatim` false kèm câu gần nhất của tài liệu | Entry reader. Đã làm bằng `find_words` (không phân biệt hoa thường và khoảng trắng) và `nearest_sentence` của `shared/texts` |
| `web_search` | `query`, `source_type?`, `preferred_domains?`, `blocked_domains?` | tiêu đề, URL, nhà xuất bản và đoạn đầu của mỗi trang, kèm nhãn ai lên tiếng | Document search. Đã làm: tên trùng key của tool trong mục `tools` của definition; bỏ tham số `note`, vì câu model viết cạnh các lượt tìm là note `doing` và câu tìm là note `tool` |

### 5.3 Ghi và kết thúc

Xem mục 4.3. Ngoài ra:

| Tool | Dùng bởi | Ghi chú |
|---|---|---|
| `sources_select` | corpus builder | Chọn theo `hit_id` thay cho URL tự do: model không thể chọn tài liệu không có trong kết quả tìm (thay cho kiểm tra "invented documents" ở `nodes.py`) |
| `interview_ask` / `interview_answer` | interviewer, persona agent | Kết thúc lượt bằng câu hỏi hoặc câu trả lời; giữ cấu trúc hỏi đáp do graph điều khiển. Phần đã làm: interviewer nộp lượt bằng `step_submit`, persona agent giữ một lượt gọi (mục 6) |
| `route_to` | intent router | Kết thúc bằng quyết định định tuyến (giữ `IntentDirectiveOutput` làm schema) |
| `ask_user` | planner, intent router, persona generator, requirement engineer | Hỏi người dùng; run dừng đến khi có câu trả lời (mục 5.4) |

### 5.4 Hỏi người dùng bằng tool

**Hiện trạng trước khi có `ask_user`.** Planner, persona generator và requirement engineer hỏi trước khi viết, bằng một task hỏi riêng của cùng prompt (`PlannerQuestionsOutput`, `PersonaQuestionsOutput`, `SpecificationQuestionsOutput`); analyst hỏi bằng field `review.questions` sau khi viết, và intent router bằng field `questions`. Graph có node `ask_*` riêng để đưa câu hỏi cho người dùng, rồi chạy agent với câu trả lời trong chỉ thị. Task hỏi riêng là cách hỏi trước khi làm trong giới hạn một lần gọi model, theo mẫu prompt chaining có cổng của [Building effective agents](https://www.anthropic.com/engineering/building-effective-agents); `open_deep_research` của LangChain có bước tương tự (`clarify_with_user`, tắt được bằng cấu hình). Chi phí của cách này được so sánh với phương án một lần gọi ở [21 design review](21-design-review.md) mục 3.4. Khi role chuyển sang loop, các lượt đầu của loop gọi `ask_user` thay cho task này. Hiện agent không biết câu trả lời ứng với câu hỏi nào của nó, nên có thể hỏi lại câu đã được trả lời ([19 run state](19-run-state.md#3-vấn-đề), S1 đến S3).

**Thiết kế.** `ask_user` là một tool của loop, như các tool khác của role:

| Tham số | Nội dung |
|---|---|
| `questions` | Tối đa `max_questions` câu hỏi (`question_rules` của definition, hiện là 3) |
| `questions[].key` | Key của câu hỏi dạng `snake_case`; hỏi lại với key cũ thì câu trả lời mới thay câu trả lời cũ trong sổ quyết định |
| `questions[].prompt` | Câu hỏi, một câu đầy đủ |
| `questions[].kind` | `single_select`, `multi_select` hoặc `free_text` |
| `questions[].choices` | Từ `min_choices` đến `max_choices` lựa chọn (hiện là 2 đến 4), mỗi lựa chọn có tiêu đề và mô tả |
| `questions[].default_choice_keys` | Lựa chọn agent đề xuất |

Khi model gọi `ask_user`:

1. Trước khi hỏi, agent đọc sổ quyết định ([19](19-run-state.md#6-thiết-kế-sổ-quyết-định-của-người-dùng)) bằng hai read tool: `decisions_overview` liệt kê câu trả lời còn hiệu lực, `decisions_read` đọc câu hỏi, lựa chọn và mọi câu trả lời theo `key`. Agent tự xét câu hỏi của mình đã được trả lời hay chưa, vì hai câu hỏi khác chữ có thể cùng nghĩa và code không nhận ra được. `ask_user` chỉ hỏi, không tra sổ.
2. `ask_user` chỉ chạy khi là call duy nhất của lượt. Khi lượt có call khác, middleware `AskAlone` từ chối call `ask_user` bằng lỗi `rule_violation`, và lời nhắn bảo model gọi các call khác trước rồi hỏi trong một lượt riêng. Lý do: câu trả lời làm bước chạy lại từ đầu, nên các call khác của cùng lượt sẽ chạy lần thứ hai, và kết quả của chúng có thể làm câu hỏi không còn cần. Các câu hỏi thành một `interrupt()` trong node; run dừng. Khi node của agent không có trong `review_checkpoints` của run (run không dừng ở đó), `ask_user` không dừng mà trả giá trị mặc định của từng câu hỏi, ghi rõ là không ai được hỏi. Câu trả lời của model và kết quả của tool đọc có cờ `recorded` trước đó đã được middleware `Replay` giữ theo run và bước ([agent loop](20-agent-loop.md) mục 4).
3. Khi người dùng trả lời, câu trả lời được ghi vào sổ quyết định, và node chạy lại: `Replay` trả các kết quả đã giữ thay cho lời gọi mới, `interrupt()` trả câu trả lời làm `tool_result` của `ask_user`. Câu để trống được ghi là giá trị mặc định đã được chấp nhận. Kết quả đã giữ của run bị xóa khi lượt walk kết thúc mà không dừng chờ người dùng, hoặc khi run đang chờ bị hủy.

API của provider không giữ state, nên chạy tiếp sau vài giờ chỉ cần lịch sử đã lưu. Tài liệu của Anthropic không nói về việc dừng giữa `tool_use` và `tool_result`; điều này là suy luận từ việc mỗi request gửi lại toàn bộ lịch sử. Hệ quả là prompt cache đã hết hạn khi chạy tiếp, nên lượt đầu sau khi dừng tốn giá input đầy đủ.

So với cách hỏi bằng node riêng: agent nhận câu trả lời ngay trong loop của nó, không cần chạy lại bước; output câu hỏi riêng (`SpecificationQuestionsOutput`) và trường `review.questions` không còn cần thiết. Node `ask_spec`, `ask_analysis`, `checkpoint_plan`, `ask_message` và `ask_personas` đã bỏ, cùng field `purpose` và `asks_before` của checkpoint trong definition: interrupt ở checkpoint là review, interrupt ở node agent là câu hỏi của agent. Điểm dừng mà `review_checkpoints` chọn gồm các review point của definition và node của các agent có tool `ask_user`. Review có option (duyệt, từ chối) vẫn là review point của graph do definition khai báo, vì review point là điểm workflow chờ người dùng quyết định, không phải câu hỏi do agent quyết định.

Role nào dùng `ask_user`: planner và intent router (hỏi trước khi làm), persona generator và requirement engineer (hỏi khi gặp chỗ trống trong lúc làm, để bản nháp đưa ra review đã theo câu trả lời). Analyst không dùng `ask_user`, vì câu hỏi của analyst là về conflict mà spec phải chốt, và câu trả lời dành cho requirement engineer. Analyst ghi mỗi conflict mà người dùng phải chốt thành câu hỏi mở của analysis (ambiguity issue hoặc conflict có trạng thái `open`); requirement engineer đọc các câu hỏi mở cùng sổ quyết định, và hỏi bằng `ask_user` khi câu trả lời làm đổi requirement. Review của analysis vẫn cho thấy các câu hỏi mở qua item của analysis.

Cách loop dừng và chạy tiếp mà không gọi lại model nằm ở [agent loop](20-agent-loop.md) mục 5. Role chưa chuyển sang loop vẫn đọc sổ quyết định trong brief; không có bước code lọc câu hỏi trùng theo key ([19](19-run-state.md#63-đề-xuất-3-code-bỏ-câu-hỏi-trùng)).

### 5.5 Planning

`notes_write` và `notes_read`: ghi chú làm việc của bước (todo, điều đã kiểm tra), lưu trong `StepContext`, đưa vào trace, không lưu vào entry. Chỉ cấp cho role có loop dài (analyst, requirement engineer) và chỉ khi eval cho thấy ghi chú giúp kết quả tốt hơn (D-T3).

## 6. Tool của từng role

Thứ tự triển khai theo cột cuối: role có output lớn và nhiều hàm sửa nhất làm trước. Ngoài tool trong bảng, mọi role chạy loop của workflow có thêm `entries_search`, khai báo một lần trong `tools_of_every_loop_role` của definition và đứng trước tool riêng của role.

| Role | Kiểu bước theo target design | Tool | Thay cho | Thứ tự |
|---|---|---|---|---|
| analyst | loop | `entries_overview`, `entries_read`, `transcript_read`, `transcript_search`, `change_add_<kind>` cho sáu loại item, `change_supersede`, `change_review`, `step_submit` | prompt chứa mọi transcript; 5 hàm `_normalize_*` | 1 (pilot) |
| requirement_engineer | loop | `entries_list`, `entries_read`, `entries_trace`, `change_*`, `decisions_overview`, `decisions_read`, `ask_user`, `step_submit` | prompt chứa toàn bộ analysis và spec; `_normalize_engineer_*` | 2 |
| backlog_manager | loop | `entries_list`, `entries_read`, `entries_coverage`, `change_*`, `step_submit` | prompt chứa toàn bộ spec và backlog | 3 |
| validator | loop | `entries_overview`, `entries_list`, `entries_read`, `entries_trace`, `entries_coverage`, `change_add_validation_issue`, `change_review`, `step_submit` (verdict và các check) | `_fail_on_untestable`, `_normalized_check` | đã làm. Prompt chỉ còn tiêu đề của câu hỏi mở của analysis; spec và backlog được đọc bằng tool. Bước tạo report trước, issue được ghi vào report cùng link `flags`. `step_submit` bị từ chối khi một requirement không kiểm thử được (thiếu acceptance criterion, hoặc NFR thiếu fit criterion có số) chưa có issue nào flag nó, và khi verdict là `pass` trong lúc có issue severity `high`; nhờ đó code không còn tự thêm issue bằng tiếng Anh như `_fail_on_untestable`. Giá trị sai của `checks.result` và `issues.category` bị từ chối để model chọn lại, thay cho giá trị dự phòng của đường một lượt gọi. `_fail_on_untestable` còn cho definition v1 |
| stakeholder_miner | loop theo tài liệu | `sources_read`, `sources_find_quote`, `change_add_stakeholder_observation`, `change_review`, `step_submit` | `_salvage_observations` (#129) | đã làm. Mỗi tài liệu chưa mine là một loop; prompt có metadata của tài liệu mà không có văn bản. Observation có `evidence` không nằm nguyên văn trong tài liệu bị từ chối, lỗi kèm câu gần nhất; tên nhóm được viết như tài liệu trước đã viết; link `evidenced_by` tới tài liệu được bước ghi cùng observation. Khi không tài liệu nào có observation, run dừng với thông báo nói thiếu lời của người liên quan, thay cho `_salvage_observations` (còn cho definition v1) |
| persona_generator | loop (đã có) | `entries_list`, `entries_read`, `change_add_persona`, `change_supersede`, `change_review`, `decisions_overview`, `decisions_read`, `ask_user`, `step_submit` | task hỏi riêng và node `ask_personas`; kiểm tra trích dẫn sau khi nhận; observation trong prompt | đã làm. Observation không còn nằm trong prompt, vì project càng lớn thì số observation càng nhiều; model đọc chúng bằng `entries_list` với format `detailed`. Model chỉ ghi key của observation trong `grounded_in`; code điền `evidence` (observation, source, quote) từ observation đã lưu, nên không còn trích dẫn nào để sai. Link `grounded_in` được ghi cùng persona, không qua `change_add_link` |
| corpus_builder | loop | `web_search`, `sources_select`, `step_submit` | fallback giữ hit đầu (#129); kiểm tra URL tự do; lượt gọi chọn nguồn sau vòng tìm | đã làm. Vòng tìm và việc chọn nguồn là một loop: mỗi trang trong kết quả của `web_search` và mỗi tài liệu upload có một `hit_id` (`H1`, `H2`, ...), và `sources_select` giữ trang theo id đó; code chép tiêu đề, địa chỉ và văn bản từ trang đã tìm được, nên model không gõ URL. Id không có trang nào bị từ chối với `not_found`, trang mà corpus đã có bị từ chối với `rule_violation`. Tài liệu upload mà loop không giữ vẫn được code thêm vào corpus. Khi không có upload, `step_submit` từ chối corpus chưa có tài liệu nào, thay cho fallback giữ hit đầu; fallback và kiểm tra URL tự do còn cho definition v1 |
| interviewer | loop ngắn mỗi câu hỏi (graph lặp) | `transcript_read`, `entries_read`, `step_submit` | phần đuôi 8 message cố định | đã làm. Mỗi lần node chạy là một loop ngắn với giới hạn mặc định 3 lượt và 6 tool call. Prompt giữ nguyên các phần của đường một lượt gọi (plan, coverage, persona, summary và các message mới nhất); tool chỉ đọc phần prompt không có: message cũ mà summary chỉ nêu ý, toàn bộ interview khi viết summary, và item mà directive hoặc assumption nêu bằng key. `step_submit` nộp câu hỏi hoặc lệnh dừng cùng summary, report, `covered_by_last_answer`, topic, loại câu hỏi và message được hỏi tiếp; giá trị ngoài plan hoặc ngoài transcript bị từ chối để model chọn lại. Thiết kế ban đầu đặt tên tool là `interview_ask`; phần đã làm dùng `step_submit` như planner và intent router, vì tool này đã nộp một schema bất kỳ |
| persona_agent | một lượt mỗi node | không có tool | | giữ một lượt gọi. Persona chỉ viết một câu trả lời; kiến thức của persona đã có giới hạn số dòng và số ký tự trong prompt (`agents.persona.max_knowledge_lines`, `max_knowledge_chars`) và đã kèm câu trích nguyên văn, nên tool `entries_read` không cho persona thêm điều gì mà lại cần một phạm vi đọc riêng để persona không đọc observation của nhóm khác |
| planner | loop ngắn (đã có) | `decisions_overview`, `decisions_read`, `ask_user`, `step_submit` | task hỏi riêng và node `checkpoint_plan` | đã làm |
| intent_router | loop ngắn (đã có) | `entries_list`, `entries_read`, `entries_trace`, `decisions_overview`, `decisions_read`, `ask_user`, `step_submit` | trường `questions` và node `ask_message` | đã làm. Prompt chỉ cho thấy mỗi item của specification và backlog bằng một dòng, các document khác bằng số đếm, nên router đọc field và nguồn của item bằng `entries_*` khi cần biết một thay đổi lùi về bước nào. Các bước router được chọn lấy từ edge rời intent_router trong definition, theo thứ tự stage; field `when` của mỗi edge ghi khi nào chọn bước đó và vào prompt qua input `targets`, thay cho danh sách viết cứng trong prompt. Giới hạn mặc định là 4 lượt và 10 tool call |
| assistant | loop | `entries_*` dùng chung, `runs_latest`, `runs_settings`, `budget_left`, `step_info`, `answer_submit` | vòng lặp riêng trong `reply.py` với schema `AssistantStep`; lượt gọi xin lời cho câu trả lời rỗng | đã chuyển sang `AgentLoop` với prompt version 6. Mỗi read tool của assistant là một `AgentTool` có tên và mô tả của read đó; model nộp quyết định bằng `answer_submit`, và tool này từ chối quyết định `general` hoặc `out_of_scope` không có lời, thay cho lượt gọi xin lời riêng. Số read tối đa của một message vẫn là `max_reads`. Loop chạy trong worker thread vì middleware của thư viện chỉ có hook sync; mỗi read chạy lại trên event loop của request và chờ read trước xong, nên session của request không phục vụ hai read cùng lúc. Message đến trong lúc assistant làm việc được gắn vào kết quả của read kế tiếp. Read tool vẫn là bản riêng của assistant; phần dùng chung với `entries_*` của workflow là mục 8, chưa làm |

Planner và intent router có context và output nhỏ (dưới 3.000 token input trên run demo), nên phần việc chính của hai role này vẫn nộp trong một lần gọi `step_submit`. Loop của planner chỉ dùng tool để đọc quyết định của người dùng và để hỏi, với giới hạn mặc định 3 lượt và 6 tool call; loop của intent router đọc thêm item của project, với giới hạn mặc định 4 lượt và 10 tool call.

Giới hạn mặc định của loop (đọc từ `run_parameters_schema` của definition, mục 10 D-T2): `max_tool_calls` là ngân sách của một bước (40 với analyst, requirement engineer, validator và stakeholder miner; 60 với backlog manager; 16 với corpus builder, tính cả search và lần giữ trang), cộng với kiểm tra chi phí trước mỗi lần gọi đã có. `max_turns` chỉ là giới hạn an toàn để dừng một loop không kết thúc, không phải số lượt dự tính cho từng việc: mỗi giới hạn lớn hơn `max_tool_calls` của role 10 lượt, vì một model chỉ gọi một tool mỗi lượt vẫn phải dùng hết ngân sách tool call trước khi chạm giới hạn này. Agent đọc, hỏi và sửa một lần gọi bị từ chối bao nhiêu lần tùy cần trong giới hạn `max_tool_calls`; một giới hạn lượt vừa khít đường đi lý tưởng làm bước thất bại ngay khi model gửi sai một lần.

## 7. Mô tả tool là dữ liệu, không có version

- File `modules/workflow/requirements_graph/prompts/tools/<tool>.md`, cùng quy ước với file prompt: comment cho người sửa không tới model, placeholder viết `{{ name }}`. Hiện đã có `search.md`, đọc bằng `load_tool_description`.
- Mỗi tool có một mô tả duy nhất, mọi role gọi tool đó đọc cùng mô tả. Definition khai báo cho mỗi role, trong `execution.tools`, danh sách tên tool, cạnh `prompt_version`:

```json
{ "key": "analyst", "prompt_version": 4,
  "execution": {
    "mode": "tool_loop",
    "tools": [ { "name": "transcript_search" }, ... ],
    "max_turns_parameter": "analyst_max_turns",
    "max_tool_calls_parameter": "analyst_max_tool_calls",
    "result_max_tokens": 7000,
    "clear_above_tokens": 42000 } }
```

- Mô tả tool không có version. Lý do: nếu có version, mỗi lần sửa mô tả một tool phải nâng version của mọi definition dùng tool đó, trong khi mô tả tool chỉ nói tool làm gì và schema của tool đã cố định phần hợp đồng. Một thay đổi về hành vi của role nằm ở prompt của role, vốn có version. Hệ quả: run cũ đọc mô tả mới nhất của tool khi chạy lại.
- Thứ tự tool trong danh sách cố định theo definition, để phần tool definitions của request không đổi giữa các lượt (prompt cache).

## 8. Dùng lại read tool của assistant

Hiện có 14 read tool trong `modules/assistant/infrastructure/tools/`, chạy async trên `AsyncSession`, mỗi tool nhận một tham số `key` chung. Từ ngày 2026-12-28, model gọi chúng như tool của `AgentLoop` (mục 6), không còn qua danh sách tool trong prompt. Trong target design:

1. Truy vấn đọc entry chuyển về `application` của Artifacts thành các operation đọc (list, read by key, search, trace, coverage, read artifact content). Đây là phần dùng chung thật (2 caller: workflow và assistant), nên đặt ở module sở hữu dữ liệu.
2. Tool `entries_*` của workflow và của assistant là hai adapter chỉ gọi cùng một operation; khác nhau ở cách truy cập DB (sync trong bước của run, async trong request) và ở `CtxT`.
3. Tool không thuộc Artifacts của assistant (`latest_run`, `run_settings`, `budget_left`, `step_info`) giữ trong module Assistant, gọi qua `Project reader`.
4. Catalog hiển thị (`uses`, `icon`, `acts`) giữ trong definition, áp dụng cho cả tool của workflow để trang playground hiển thị tool call của mọi role bằng một cách.

Hai phiên bản sync và async của cùng truy vấn là chi phí của việc node chạy đồng bộ. Khi worker chạy bước trên event loop (nấc 2 của [target design](../target-design.md) mục 5), có thể bỏ bản sync.

## 9. Kiểm thử và đo

| Mức | Nội dung |
|---|---|
| Unit | mỗi tool: tham số hợp lệ, tham số sai (thông báo lỗi), giới hạn kích thước output, `max_calls` |
| Unit | `ChangeSet`: mỗi luật cục bộ và toàn cục; dùng lại case của `tests/support/quote_cases.py` |
| Contract | adapter của Entry reader trên SQLite và bản in-memory trả cùng kết quả cho cùng dữ liệu |
| Workflow | `fake_llm` có kịch bản gọi tool: một lượt sai, nhận lỗi, lượt sau đúng |
| Eval (`06-evaluation-loop.md`) | tỷ lệ tool call lỗi tham số; số tool call mỗi bước; số lượt; tỷ lệ `step_submit` bị từ chối; token vào và ra mỗi bước, so với baseline một lần gọi |

## 10. Điểm cần quyết định

- **D-T1. Role nào chuyển sang loop.** Đã chọn: pilot analyst, đo token, chi phí, thời gian và metric chất lượng so với baseline trên cùng bộ task. Một role chuyển sang loop khi chất lượng không thấp hơn baseline và chi phí không quá 1,5 lần baseline.
- **D-T2. Giới hạn loop mặc định** (`max_turns`, `max_tool_calls`) và có cho người dùng chỉnh không. Đề xuất: tham số của run như `max_steps`, không hiện trên trang ở đợt đầu.
- **D-T3. Có cấp `notes_*` không.** Chỉ thêm khi trace cho thấy model quên việc trong loop dài.
- **D-T4. Model của loop.** Loop nhiều lượt nhạy với khả năng gọi tool của model. Đã thử model hiện dùng trong demo (`deepseek-v4.1-flash` qua gateway OpenAI-compatible) với hai tool đọc: cả ba lần gọi, model trả bốn tool call song song trong một response, đúng tham số. Model này vì vậy được dùng cho pilot.
- **D-T5. `ask_user` thay cho câu hỏi trong output.** Đã chọn: sau A3, khi lời gọi trong loop được replay qua `CallStore` ([agent loop](20-agent-loop.md) mục 9); trước đó giữ task hỏi riêng. Lý do phải chờ A3 là loop cần lưu lịch sử khi dừng, và việc này phụ thuộc checkpointer của A3.
