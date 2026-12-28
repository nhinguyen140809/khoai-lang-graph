# Thiết kế quản lý context của agent

- **Loại tài liệu:** thiết kế, bản nháp chưa duyệt chung.
- **Nội dung:** context builder, task brief, độ mới của dữ liệu, prompt cache, công thức context của từng role, compaction.
- **Căn cứ:** [agent harness concepts](../../learning/agent-harness-concepts.md) mục 6; hiện trạng ở [current state gap](02-current-state-gap.md) mục 5; bảng "Material of Each Agent" của report chương 5. Mã nguồn trong ngoặc vuông, như [T1], tra ở [agent harness concepts](../../learning/agent-harness-concepts.md) mục 11.
- **Trạng thái:** đã có trong code: context builder và task brief, ngân sách section ở analyst, clear tool result cũ trong loop (mục 7), tóm tắt phỏng vấn (mục 8), compaction cho chat của assistant (mục 9A). Chưa làm: ngân sách section cho các role trả output có cấu trúc, vì các role này chưa đọc lại dữ liệu bằng tool.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Mục tiêu](#1-mục-tiêu)
- [2. ContextBuilder: phần trừu tượng](#2-contextbuilder-phần-trừu-tượng)
- [3. Task brief: một nguồn cho chỉ thị của bước](#3-task-brief-một-nguồn-cho-chỉ-thị-của-bước)
- [4. Độ mới của dữ liệu](#4-độ-mới-của-dữ-liệu)
- [5. Thứ tự và prompt cache](#5-thứ-tự-và-prompt-cache)
- [6. Công thức context của từng role](#6-công-thức-context-của-từng-role)
- [7. Context trong loop nhiều lượt](#7-context-trong-loop-nhiều-lượt)
- [8. Cuộc phỏng vấn dài](#8-cuộc-phỏng-vấn-dài)
- [9. Kiểm thử](#9-kiểm-thử)
- [9A. Compaction, lưu context và các cơ chế khác](#9a-compaction-lưu-context-và-các-cơ-chế-khác)
- [10. Điểm cần quyết định](#10-điểm-cần-quyết-định)

---

## 1. Mục tiêu

1. Một thành phần dựng context cho mọi role, thay cho 11 node tự ghép `prompt_values`.
2. Mỗi phần của context có nguồn, thứ tự, ngân sách token và cách xử lý khi vượt ngân sách, khai báo ở một nơi cho mỗi role.
3. Chỉ thị của bước lấy từ một nguồn có thứ tự ưu tiên rõ (đóng #136).
4. Dữ liệu đọc tại thời điểm dựng context, không đọc từ bản sao trong state (đóng #139).
5. Phần đầu của request ổn định để prompt cache có tác dụng với mọi provider (đóng #126).
6. Mỗi lần dựng context để lại các `SectionRecord` trong trace: phần nào, bao nhiêu token, từ item nào, có bị cắt không.

## 2. ContextBuilder: phần trừu tượng

Phần này không biết domain (shared code, `shared/agents/context.py` và `tokens.py`). Mọi role của workflow và assistant đã dựng context qua phần này (PR 4.4, mục 6).

```python
class Stability(IntEnum):
    FIXED = 1              # changes with the version of the prompt and the tools
    SLOW = 2               # rarely changes in a run
    STEP = 3               # changes with each step
    TURN = 4               # changes with each turn of the loop

@dataclass(frozen=True)
class Part:                # kept or left out as a whole
    text: str
    key: str | None

@dataclass(frozen=True)
class Section:
    name: str              # the tag in the prompt, for example "transcripts"
    stability: Stability
    parts: Sequence[Part]
    budget_tokens: int | None        # None: no limit
    overflow: Overflow               # RefuseOverflow | LatestOverflow | IndexOverflow

class Overflow(Protocol):
    def fit(self, parts, budget, estimator) -> Fitted | None: ...

@dataclass(frozen=True)
class SectionRecord:       # name, stability, tokens, source_keys, left_out, is_cut
    ...

class ContextBuilder:
    def build(self, sections: Sequence[Section]) -> BuiltContext:
        """The text of each section by its name, and a record of each."""

class BuiltContext:
    def check_order(self, template: str) -> None:
        """ValueError when the template places a section before one that changes less often."""

@dataclass(frozen=True)
class SectionRule:         # stability, budget_tokens, overflow of one section of a recipe
    ...

@dataclass(frozen=True)
class Recipe:              # the sections that one reader is given, by name
    name: str
    sections: Mapping[str, SectionRule]
    withheld: frozenset[str]         # names the reader must never be given

    def sections_of(self, texts: Mapping[str, str]) -> list[Section]:
        """ValueError when the texts are not for exactly the sections of the recipe."""
```

- Mỗi cách xử lý khi vượt ngân sách là một class (pattern Strategy), nên thêm một cách mới không phải sửa `ContextBuilder`.
- `IndexOverflow`: khi vượt ngân sách, thay nội dung bằng danh mục (key và tiêu đề) và một dòng hướng dẫn dùng read tool. Đây là restorable compression của [C3]: không mất thông tin, chỉ chuyển sang lấy theo nhu cầu. Chỉ dùng được cho role có read tool.
- `LatestOverflow`: giữ các phần mới nhất và thêm một dòng báo đã bỏ bao nhiêu phần cũ hơn. Khi phần mới nhất cũng dài hơn ngân sách, phần đó được giữ đoạn đầu.
- `RefuseOverflow`: bước dừng với mã lỗi `context_overflow`; dùng cho phần không được phép thiếu (ví dụ persona của persona agent). Đây là mặc định. Bước cũng dừng như vậy khi danh mục vẫn dài hơn ngân sách.
- Câu chữ mà model đọc (dòng báo, danh mục) do bên gọi truyền vào; phần dùng chung không chứa câu chữ nào.
- Đếm token: ước lượng bằng số ký tự chia `chars_per_token`, khai báo trong `models.yaml` (một giá trị mặc định, và giá trị riêng của từng model khi cần). Giá trị mặc định là 2,5. Số đo trên request thật của baseline ngày 2026-12-21 (model `deepseek-v4.1-flash`, trung vị) là khoảng 4,3 ký tự một token với case tiếng Anh và 3,1 với case tiếng Việt; 34,8% request của case tiếng Việt có dưới 3 ký tự một token, nên giá trị mặc định thấp hơn trung vị. Do đó, ước lượng cao hơn thực tế với tiếng Anh, và một số request tiếng Việt vẫn bị ước lượng thấp. Ước lượng này đủ để kiểm soát ngân sách; số chính xác lấy từ usage của provider và được ghi trong trace.
- `assemble_prompt` hiện có (`modules/workflow/prompts.py`) vẫn là nơi điền placeholder: `BuiltContext.texts` là giá trị của các placeholder. Quy tắc hiện tại (phần System cố định, phần User có tag dữ liệu) được giữ nguyên. Thứ tự của các tag do file prompt quyết định; `BuiltContext.check_order` báo lỗi khi file prompt đặt một section hay đổi trước một section ít đổi hơn, vì khi đó phần đầu của request không được cache.
- `Recipe` là công thức của một role: tên section và `SectionRule` của từng section. `sections_of` từ chối text cho section mà công thức không khai báo và báo thiếu section đã khai báo, nên role không nhận được gì ngoài công thức. `withheld` khai báo những gì role không bao giờ được nhận; công thức có section trùng tên trong `withheld` thì báo lỗi ngay khi tạo.
- `ContextBuilder.build` ghi event `context` vào span đang mở, gồm tên công thức, tổng số token ước lượng, `khoai.context.truncated` và bản ghi của từng section dạng JSON (`05-tracing-design.md` mục 3.2).
- Vị trí đặt cache (mục 5) chưa có trong `BuiltContext`; PR 3.5 thêm phần này cùng với adapter dùng nó.
- Tên của các mức stability nói về tần suất thay đổi, không gọi tên domain object, vì đây là shared code.
- Đọc và kiểm tra file prompt (`load_prompt`) là cơ chế, nhưng hiện giữ quy ước của sản phẩm: danh sách heading bắt buộc của phần System và mẫu tên file `<role>.v<n>.md`. Khi phần này chuyển vào `shared/agents/`, các quy ước đó được truyền vào dưới dạng cấu hình từ workflow; việc chuyển chỉ làm khi có caller thứ hai.
- Phần trừu tượng chỉ nhận `parts` của section. Cách hiển thị một entry, một transcript hay một plan cho model thuộc workflow (xem mục 6 và `14-role-spec-as-data.md` mục 5).

## 3. Task brief: một nguồn cho chỉ thị của bước

### 3.1 Vấn đề

`_directive_for` (`nodes.py:675`) lấy feedback mới nhất của review point, chỉ xem rework directive khi không có feedback. `checkpoint_outcomes` chỉ tăng trong run, nên feedback cũ được đưa lại ở mọi lần sau và được dùng thay cho message mới (#136). `_decisions_of` và `validation_directive` là hai đường khác cùng đưa chỉ thị vào prompt.

### 3.2 Thiết kế

Mỗi chỉ thị là một bản ghi `Directive` (bảng `directives` đã có: `kind`, `target_node`, `iteration`, `instruction`, `human_decision_id`, `issued_by_step_id`) với thêm hai trường:

- `source`: `message`, `review_feedback`, `review_answers`, `rework`, `validation`, `comment`.
- `consumed_by_step_id`: bước đã nhận chỉ thị này; null khi chưa.

Mọi nơi tạo chỉ thị (router khi định tuyến message, executor khi người dùng trả lời review, analyst khi yêu cầu phỏng vấn lại, validator khi báo lỗi, comment khi được giao cho bước) đều ghi một `Directive`. `TaskBrief` của một bước gồm:

| Phần | Nguồn | Quy tắc |
|---|---|---|
| Việc của bước | role và lý do bước chạy (`start`, `rework`, `message`, `review`) | luôn có |
| Chỉ thị | các `Directive` có `target_node` là node này và `consumed_by_step_id` null | sắp mới nhất trước; mỗi dòng ghi nguồn và thời điểm |
| Quyết định đã có của người dùng | sổ quyết định của project ([19 run state](19-run-state.md#6-thiết-kế-sổ-quyết-định-của-người-dùng)) | để agent không hỏi lại; không phải chỉ thị |
| Giới hạn | số lượt còn lại, vòng thứ mấy | từ run config và state |

Khi bước lưu thành công, step execution gán `consumed_by_step_id` cho các chỉ thị đã đưa vào brief, trong cùng transaction. Bước chạy lại sau đó không nhận lại chỉ thị cũ. Nếu một chỉ thị cần áp dụng tiếp, nơi tạo chỉ thị phải tạo một chỉ thị mới.

**Phần đã có trong code** (`modules/workflow/requirements_engineering/task_brief.py`, PR 4.1). Khác với bảng trên ở ba điểm:

- Việc các bước trước đã làm được đưa vào một phần riêng sau các chỉ thị mới, dựng từ recap của bước ([agent memory](13-agent-memory.md) mục 4), để bước giữ những gì đã đổi và không làm lại. Một run mà các bước của nó không có recap thì nhận danh sách chỉ thị đã nhận trước đó, ghi là đã làm.
- Danh sách chỉ thị của run là các id trong `rework_directives` của state, không phải mọi bản ghi của bảng `directives`. Vì vậy chỉ thị của message đầu tiên (chính là ý tưởng) không đến planner như một chỉ thị, và lần retry từ một state đã lưu thấy đúng các chỉ thị của run lúc đó.
- Quyết định của người dùng đọc từ sổ quyết định của project ([19 run state](19-run-state.md#6-thiết-kế-sổ-quyết-định-của-người-dùng)): lời người dùng viết ở review mới nhất, rồi các câu trả lời còn hiệu lực của mọi run. Run không có sổ vẫn đọc từ `checkpoint_outcomes` của state. Phần này gồm cả feedback khi người dùng duyệt, vì feedback đó không tạo chỉ thị.

`source` hiện có bốn giá trị: `message`, `review_feedback`, `rework`, `validation`. Validator thất bại tạo hai chỉ thị, cho `requirement_engineer` và `backlog_manager`, thay cho `validation_directive` đọc report trong state. `comment` được thêm cùng PR CM.4.

Cách làm này có các tác dụng sau:

- #136: message mới tạo một chỉ thị mới; feedback review cũ đã được tiêu thụ ở lần trước nên không xuất hiện.
- #130: chỉ thị `rework` của analyst ghi `addressed_to` (persona cần hỏi lại); brief của interviewer đưa danh sách đó, và orchestrator chỉ mở lại phỏng vấn cho các persona này.
- #133, #134: comment và yêu cầu của người dùng đi vào brief bằng cùng đường, có `source` để agent ghi `origin` khi tạo item.
- Trace ghi brief của mỗi bước, nên nhóm trả lời được câu hỏi "vì sao bước này làm X" bằng cách đọc brief.

## 4. Độ mới của dữ liệu

Quy tắc: **context đọc entry qua Entry reader khi dựng, không từ danh sách tham chiếu trong state.**

- State giữ thông tin điều khiển (bước hiện tại, persona đang phỏng vấn theo key, số vòng). Danh sách như `state["personas"]` được thay bằng truy vấn các persona còn hiệu lực (chưa bị supersede hay xóa) của project lúc dựng context.
- Khi state tham chiếu một item đã bị xóa, builder bỏ qua tham chiếu đó và ghi vào `SectionRecord`, thay vì `read_item` ném `KeyError` làm bước lỗi (#139).
- `_resumed_state` và `_retried_state` không cần gọi lại `_project_refs`, vì state không còn chứa dữ liệu nào cần làm mới.
- Snapshot dùng cho một bước (cũng là `EntryLookup` của change set, `03-tools-design.md` mục 4.2) đọc một lần ở đầu bước; read tool trong loop đọc snapshot đó cộng thay đổi trong change set, để model thấy nhất quán trong suốt bước.

## 5. Thứ tự và prompt cache

Thứ tự request của mọi role:

```
[tools]   định nghĩa tool theo thứ tự của definition          FIXED
[system]  phần chung của app + System của role               FIXED    <- breakpoint 1
[user]    ngữ cảnh project (plan, thuật ngữ, danh mục item)   SLOW     <- breakpoint 2
          task brief                                          STEP
          dữ liệu làm việc                                    STEP
[loop]    assistant / tool_result ...                         TURN (chỉ append)
```

Anthropic tính prefix theo thứ tự `tools`, `system`, `messages`, nên breakpoint 1 đặt cuối phần System đã bao cả định nghĩa tool ([prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)).

Theo provider:

| Provider | Cách cache | Việc của harness |
|---|---|---|
| Anthropic | chỉ khi request có `cache_control`, đặt ở từng block hoặc một lần ở cấp request (automatic caching); tối đa 4 breakpoint; prefix ngắn hơn 512 đến 4.096 token (tùy model) không được cache và không báo lỗi | model gateway đặt `cache_control` theo vị trí cache của `BuiltContext`; đóng #126 |
| OpenAI và gateway tương thích OpenAI | tự động theo prefix khi prefix đủ dài (1.024 token với GPT-5.6 trở đi) | giữ prefix ổn định là đủ; run demo đã có `cache_read_tokens` lớn hơn 0 |

Các quy tắc giữ prefix ổn định (theo [C3]):

- Không chèn thời gian, id của run hay số lần thử vào phần FIXED và SLOW.
- Serialize theo thứ tự cố định (đã có ở `views.py`: item theo key, field theo schema).
- Không đổi danh sách tool giữa các lượt. Nếu một tool không còn được dùng, handler của tool đó từ chối lời gọi.
- Trong loop chỉ append; khi phải nén (mục 7), nén một lần thành khối mới rồi tiếp tục append, chấp nhận mất cache một lần.

Metric: tỷ lệ `cache_read_tokens` trên tổng token vào của mỗi role, đo trong eval (`06-evaluation-loop.md`).

## 6. Công thức context của từng role

Ngân sách là đề xuất ban đầu, cần chỉnh theo trace của bộ task. "Index" nghĩa là danh mục key và tiêu đề, còn chi tiết được lấy qua read tool.

**Phần đã có trong code (PR 4.4).** Công thức của 11 role nằm ở `modules/workflow/requirements_engineering/context_recipes.py`, công thức của assistant ở `modules/workflow/assistance/context_recipe.py`. Mỗi section là một placeholder của file prompt và chứa một `Part` duy nhất; input của phần System (ngôn ngữ, giới hạn câu hỏi, category của validator) là `FIXED`. Chưa section nào có ngân sách, nên không có gì bị cắt và messages giữ nguyên từng byte; cột ngân sách và overflow của bảng dưới đây làm ở PR 4.5, cùng với việc chia section thành nhiều `Part`. Text của từng section vẫn do node viết. Thứ tự placeholder của prompt hiện tại khác bảng ở hai chỗ, nên công thức theo prompt để messages không đổi: observation của persona_generator là `SLOW` (prompt đặt trước aspect và face catalog; observation chỉ đổi khi stakeholder_miner chạy lại), còn coverage của interviewer là `STEP` (prompt đặt sau transcript; coverage đổi sau mỗi lượt). Test `test_context_recipes.py` kiểm tra section của công thức trùng input khai báo trong prompt, thứ tự placeholder qua `check_order`, `withheld` của persona agent, validator và interviewer, và persona agent chỉ nhận persona của chính nó trong cả một run.

| Role | SLOW | STEP: brief | STEP: dữ liệu làm việc | Ngân sách dữ liệu | Overflow |
|---|---|---|---|---|---|
| intent_router | tên project, số item theo kind | message chờ, 8 message gần nhất (giữ `runs.message_history.max_messages`) | index của spec và backlog | 4.000 | `IndexOverflow` bằng cách bỏ index, giữ `entries_search` |
| planner | không | ý tưởng, chỉ thị | plan hiện tại | 4.000 | `RefuseOverflow` |
| corpus_builder | plan | chỉ thị | danh sách upload (tên, độ dài) | 2.000 | `LatestOverflow` |
| stakeholder_miner | plan, nhóm đã biết | tài liệu đang xử lý | nội dung tài liệu theo đoạn | 12.000 mỗi đoạn | chia tài liệu thành nhiều đoạn, mỗi đoạn một loop |
| persona_generator | plan, aspect, face catalog | chỉ thị, số persona | index của observation theo nhóm | 8.000 | `IndexOverflow` |
| interviewer | plan, coverage | chỉ thị (persona cần hỏi), lượt thứ mấy | profile persona, tóm tắt cuộc phỏng vấn, 8 lượt cuối | 6.000 | mục 8 |
| persona_agent | không | câu hỏi | profile, observation của persona, tóm tắt, 8 lượt cuối | 6.000 | `RefuseOverflow` với profile; `LatestOverflow` với lượt cũ |
| analyst | plan topics, index persona | chỉ thị | index transcript (persona, số message, chủ đề), index analysis hiện có | 6.000 | `IndexOverflow`; chi tiết qua `transcript_*`, `entries_read` |
| requirement_engineer | index analysis | chỉ thị, lỗi validation đang mở | index spec hiện có | 6.000 | `IndexOverflow` |
| backlog_manager | index spec | chỉ thị | index backlog, danh sách requirement chưa có story | 6.000 | `IndexOverflow` |
| validator | không | vòng thứ mấy | index spec, backlog, issue mở | 6.000 | `IndexOverflow` |
| assistant | tên project, số item | message, lịch sử 8 message | không (đọc qua tool) | 3.000 | `LatestOverflow` |

Ràng buộc của report được giữ: persona agent chỉ nhận persona của chính nó, statement của nhóm stakeholder mà nó thuộc về và cuộc phỏng vấn của chính nó, không nhận message của người dùng hay comment; validator không nhận comment; interviewer chỉ nhận comment được giao. Ràng buộc này được khai báo trong công thức của role (`withheld`: `comments` với validator và interviewer, thêm `messages`, `history`, `message` với persona agent) và được test kiểm tra (mục 9).

**Ngân sách đã có trong code.** Ngân sách nằm trong `material.sections` của role trong definition: mỗi mục gồm `section` (placeholder của prompt), `budget_tokens` và `overflow` (`refuse`, `latest`, `index`); stability vẫn nằm trong công thức. `prompt_messages` áp ngân sách lên công thức bằng `Recipe.limited`; lời thông báo của `latest` và `index` nằm trong `prompts/_section_latest.v1.md` và `prompts/_section_index.v1.md` (`context/section_overflows.py`). Một section có thể nhận danh sách `SectionChunk` có key và title, nên `index` liệt kê title rồi key của từng entry. Definition v2 hiện chỉ đặt ngân sách cho analyst, role duy nhất đọc lại được phần bị lược bằng tool: `personas` 9.400 token (1,5 lần mức lớn nhất trong trace baseline 2026-12-21) và `current_analysis` 6.000 token theo bảng trên, cả hai `index`. Test kiểm tra mỗi section có ngân sách là section của công thức và chỉ role chạy `tool_loop` được dùng `index`.

Role giữ kiểu một lần gọi (planner, router) và role chưa chuyển sang loop dùng cùng `ContextBuilder` với overflow `LatestOverflow` hoặc `RefuseOverflow`; hành vi giống hiện tại nhưng có ngân sách và có `SectionRecord`.

## 7. Context trong loop nhiều lượt

| Kỹ thuật | Áp dụng | Khi nào |
|---|---|---|
| Append-only | mọi loop | luôn |
| Giới hạn kích thước tool result | mỗi role có giới hạn `result_max_tokens` (mặc định 7.000 token, lớn hơn một lần đọc của tool đọc khoảng 6.000 token), trả thông báo khi cắt; tool đọc item tự dừng giữa hai item, nên giới hạn này chỉ là lớp an toàn | luôn |
| Clear tool results cũ | khi tổng context vượt ngưỡng (ví dụ 70% ngân sách của role), thay nội dung các tool result cũ nhất bằng một dòng `[đã đọc PER-001#1..#12, gọi lại transcript_read nếu cần]` | theo ngưỡng |
| Change set summary | sau mỗi lần ghi, tool result ghi số thay đổi hiện có; model gọi `change_review` khi cần danh sách | luôn |
| Recitation | không thêm ở đợt đầu; task brief nằm ngay trước dữ liệu làm việc | xem lại khi trace cho thấy model quên mục tiêu |
| Subagent | không dùng ở đợt đầu; workflow đã chia bước | xem lại nếu stakeholder miner cần đọc nhiều tài liệu dài |

**Phần đã có trong code.** `shared/agents/middleware/loop_context.py` chứa middleware `LoopContext` của agent LangChain: `wrap_tool_call` cắt từng tool result, `before_model` dọn các tool result cũ trước mỗi lần gọi model và ghi kết quả dọn vào state của loop, không chỉ vào một request. `ContextEditingMiddleware` có sẵn của LangChain không được dùng, vì nó dọn trên bản sao của từng request: khi hội thoại đã vượt ngưỡng, request nào cũng dọn lại phần cuối, còn state vẫn giữ nguyên các result cũ. Giới hạn nằm trong `execution` của role trong definition: `result_max_tokens` (phần tool result model được đọc) và `clear_above_tokens` (ngưỡng kích thước của hội thoại). Khi vượt ngưỡng, mọi tool result trước message cuối của model được thay trong một lần bằng một dòng nêu tên tool và argument của lời gọi, nên cache chỉ mất một lần. Lời thông báo nằm trong `prompts/_tool_result_cut.v1.md` và `prompts/_tool_result_cleared.v1.md`; mỗi lần dọn ghi event `loop_context_cleared` vào span đang mở. Definition v2 đặt cho analyst `result_max_tokens` 2.000 theo bảng trên và `clear_above_tokens` 42.000, tức 1,5 lần context lớn nhất của analyst trong run thử 2026-12-27 (28.237 token), để không run nào hiện tại bị cắt. Loop tìm kiếm của corpus builder chưa có giới hạn này, vì giới hạn của nó chưa nằm trong definition.

## 8. Cuộc phỏng vấn dài

Hiện tại interviewer và persona agent nhận 8 message cuối (`runs.message_history.max_interview_messages = 8`), phần trước bị bỏ hẳn. Trong target design:

- **Coverage do code tính**: chủ đề của plan đã được hỏi hay chưa, tính từ các lượt trước (đã có `coverage` trong input của interviewer). Không cần model tóm tắt.
- **Tóm tắt cuộc phỏng vấn**: sau mỗi 8 lượt, một lần gọi ngắn (model rẻ của role, cấu hình trong `models.yaml`) viết tóm tắt các lượt cũ hơn phần đuôi: điều persona đã nói theo chủ đề, kèm key message. Tóm tắt lưu như một bản ghi làm việc của run (không phải entry), đưa vào context của cả interviewer và persona agent.
- **Phần đuôi** giữ 8 lượt nguyên văn.
- Persona agent vẫn có thể đọc lại lời mình đã nói qua `transcript_read` giới hạn ở cuộc phỏng vấn của chính nó, để trả lời nhất quán.

Cách này đổi một lần gọi thêm mỗi 8 lượt lấy việc agent không mất các câu trả lời cũ. Cần đo trong eval: số câu hỏi lặp lại và số câu trả lời mâu thuẫn của persona (`06-evaluation-loop.md` mục 4).

## 9. Kiểm thử

| Test | Nội dung |
|---|---|
| Snapshot của context | với dữ liệu mẫu cố định, messages dựng ra của mỗi role khớp bản đã duyệt; đổi công thức thì cập nhật snapshot trong cùng PR |
| Ngân sách | dữ liệu lớn hơn ngân sách: overflow đúng kiểu, `left_out` và `is_cut` của `SectionRecord` đúng |
| Ràng buộc material | persona agent không có message của người dùng hay comment; validator không có comment |
| Task brief | review có feedback, sau đó một message: lần chạy sau nhận message, không nhận feedback (#136) |
| Độ mới | persona thêm và xóa trong lúc review: bước sau thấy danh sách mới, không lỗi (#139) |
| Prefix ổn định | hai lần dựng liên tiếp của cùng role trong một run có phần FIXED và SLOW giống nhau từng byte |
| Cache với Anthropic | request có `cache_control` tại các breakpoint (#126) |

## 9A. Compaction, lưu context và các cơ chế khác

### 9A.1 Compaction là gì

Compaction là việc thay phần cũ của một cuộc hội thoại bằng một bản tóm tắt khi context sắp đầy. Ba cách làm phổ biến (compaction ở harness, compaction phía server, context editing) và cách Claude Code làm compaction được trình bày ở [agent harness concepts](../../learning/agent-harness-concepts.md#65-compaction) mục 6.5. Mục này chỉ giữ phần áp dụng cho project.

### 9A.2 Áp dụng cho project này

Khác với một phiên Claude Code, workflow ở đây không có một cuộc hội thoại kéo dài qua cả run: mỗi bước dựng context mới từ dữ liệu trong database (mục 2, mục 4). Entry, chỉ thị và quyết định của người dùng đã là bộ nhớ lâu dài của run. Do đó compaction chỉ cần ở ba chỗ có hội thoại dài:

| Chỗ | Vì sao dài | Cách xử lý | Ghi chú |
|---|---|---|---|
| Loop nhiều lượt của một bước | Tool result tích lũy | Trước hết clear tool result cũ (mục 7, không tốn lời gọi model); chỉ compaction khi vẫn vượt ngưỡng | Compaction một lần thành một khối, rồi append tiếp (mục 5) |
| Phỏng vấn dài | Mỗi persona nhiều lượt | Tóm tắt cuốn chiếu mỗi 8 lượt, giữ 8 lượt cuối nguyên văn (mục 8) | Đây là compaction theo lịch, không theo ngưỡng |
| Chat với assistant trong một thread | Thread kéo dài qua nhiều run | Tóm tắt các message cũ hơn phần đuôi khi lịch sử vượt ngân sách; phần đuôi giữ nguyên văn | Thiết kế chi tiết, cùng recap của bước và cách lưu theo safe point, ở `13-agent-memory.md` |

Luật cho mọi bản tóm tắt, rút từ cách Claude Code làm compaction:

1. Khung cố định theo loại hội thoại, khai báo cùng prompt của role (ví dụ phỏng vấn: điều persona đã nói theo chủ đề, câu hỏi chưa được trả lời, mâu thuẫn đã thấy), kèm key của message nguồn.
2. Không tóm tắt dữ liệu đọc lại được: entry, tài liệu upload và transcript gốc vẫn ở database; bản tóm tắt chỉ trỏ tới chúng, agent đọc lại bằng read tool.
3. Lời của người dùng không bị tóm tắt mất: chỉ thị và quyết định đi qua task brief (mục 3), không phụ thuộc lịch sử chat.
4. Tóm tắt do code kích hoạt theo ngưỡng của context builder, không do model tự quyết; ngưỡng là dữ liệu cấu hình theo role.
5. Tự làm trong loop của harness (A4), không dùng compaction hay context editing phía server: các tính năng đó chỉ có ở một provider và đang ở beta, trong khi project chạy cả qua gateway tương thích OpenAI. Cách tự làm cũng cho trace ghi lại thời điểm tóm tắt và phần nội dung bị tóm tắt.

### 9A.3 Có nên lưu context sau mỗi lượt không

Cần phân biệt ba loại dữ liệu:

| Loại dữ liệu | Có lưu không | Lý do |
|---|---|---|
| Dữ liệu nguồn (entry, message, transcript, chỉ thị) | Đã lưu, là nguồn sự thật | Context dựng lại được từ chúng |
| Context đã gửi cho model ở mỗi lần gọi | Có, nhưng là trace, không phải state: payload của span `llm` (`05-tracing-design.md`), theo thời hạn lưu `TRACE_PAYLOAD_RETENTION_DAYS` | Để debug và eval; không đọc lại để chạy tiếp, vì bước sau dựng context mới từ dữ liệu mới nhất (#139) |
| Bản tóm tắt | Có, như một bản ghi làm việc của run hoặc thread: nội dung, khoảng message đã tóm tắt (từ id, đến id), model, version của prompt tóm tắt | Tạo ra tốn một lần gọi; lưu lại thì lần dựng sau dùng lại đúng bản cũ, nên prefix không đổi và prompt cache còn tác dụng; chạy lại hay retry cũng nhận cùng context |

Không lưu "context" thành state để chạy tiếp, vì như vậy lặp lại lỗi #139 (bản sao trong state cũ hơn database). Bản tóm tắt được lưu vì nó không dựng lại được mà không gọi model, và nó luôn kèm khoảng message nguồn để kiểm tra và làm lại.

### 9A.4 Các cơ chế khác áp dụng được

| Cơ chế | Mô tả | Áp dụng ở đây | Trạng thái |
|---|---|---|---|
| Clear tool result cũ | Thay nội dung tool result cũ bằng một dòng nhắc đọc lại | Loop của analyst, engineer, corpus builder | Đã có trong mục 7 |
| Restorable compression | Thay nội dung bằng danh mục và để agent đọc theo nhu cầu | `IndexOverflow` | Đã có trong mục 2 |
| Truy xuất theo nhu cầu | Không nạp sẵn mọi dữ liệu, mà cung cấp read tool và search | `entries_read`, `entries_search`, `transcript_read` | Đã có trong `03-tools-design.md` |
| Ghi chú có cấu trúc | Agent ghi chú bằng tool vào một nơi lưu, bước sau đọc lại; tương tự memory tool của Claude API, nhưng lưu trong database | `notes` của `StepResult`: đưa ghi chú của bước trước cùng role vào task brief | Đã có, thành recap của bước (`13-agent-memory.md` mục 4) |
| Bộ nhớ qua các run | Thông tin giữ giữa các phiên | Entry và quyết định của người dùng đã đóng vai trò này; thêm phần "đã quyết định" vào phần SLOW của context, như `_decisions_of` hiện tại | Một phần đã có (mục 3) |
| Tách context bằng subagent | Một agent con đọc nhiều, chỉ trả kết quả ngắn | Stakeholder miner với tài liệu dài: mỗi đoạn một loop, chỉ trả observation | Đã có trong mục 6 |
| Recitation | Nhắc lại mục tiêu và danh sách việc ở cuối context | Bật khi trace cho thấy model quên mục tiêu trong loop dài | Mục 7, chờ số liệu |
| System message giữa hội thoại | Thêm chỉ dẫn mới vào cuối thay vì sửa system prompt, để giữ cache | Nhắc số lượt còn lại trong loop | Đề xuất mới, chỉ với provider hỗ trợ; provider khác dùng một khối text trong lượt user |
| Tóm tắt phân tầng | Tóm tắt theo chủ đề, rồi tóm tắt của các tóm tắt | Analyst đọc nhiều transcript: tóm tắt theo persona rồi theo chủ đề của plan | Chờ eval; chỉ khi `IndexOverflow` và read tool không đủ |

## 10. Điểm cần quyết định

- **D-C1. Ngân sách mặc định** ở mục 6: chốt sau khi có trace của bộ task.
- **D-C2. Tóm tắt phỏng vấn** (mục 8): đã làm, cùng cơ chế của `13-agent-memory.md` (PR 4.9).
- **D-C3. Bảng `directives` thêm `source` và `consumed_by_step_id`** cần migration; xác nhận không ảnh hưởng API `GET /runs/{run_id}/directives` hiện có (chỉ thêm trường).
- **D-C4. Hệ số ước lượng token** theo model, hay dùng tokenizer của provider khi có (thêm dependency). Code đang dùng hệ số theo model (mục 2); nhóm chưa chốt.
- **D-C5. Compaction cho chat của assistant**: đã làm (`13-agent-memory.md` mục 6.4, PR 4.7).
- **D-C6. Ghi chú của bước trước trong task brief**: đã làm, thành recap của bước (`13-agent-memory.md` mục 4, PR 4.8).
