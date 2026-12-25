# Hiện trạng của harness và khoảng cách so với một harness thông thường

Tài liệu này mô tả phần harness của hệ thống hiện tại và so sánh nó với một agent harness thông thường. Kết quả so sánh là căn cứ của [target architecture](07-target-architecture.md): mỗi khoảng cách ở mục 1 dẫn tới ít nhất một quyết định trong tài liệu đó.

- **Phạm vi:** tám thành phần của harness theo [agent harness concepts](../../learning/agent-harness-concepts.md) mục 2. Cách chia module và layer thuộc [target design](../target-design.md) nên không được xét ở đây.
- **Phương pháp:** nhóm đọc code ở commit `dc5edbfb8` (có trên `main` qua PR #155) và dùng số liệu của run demo trong `docs/demo/run/steps.jsonl`. Nhóm không chạy run mới. Số dòng trong cột "Bằng chứng" là số dòng ở commit đó.
- **Ngày:** 2026-12-15. Phần đã làm sau ngày này được đánh dấu trong [migration plan](08-migration-plan.md).

## Mục lục

- [1. Tóm tắt](#1-tóm-tắt)
- [2. Workflow và agent](#2-workflow-và-agent)
- [3. Agent loop](#3-agent-loop)
- [4. Tool](#4-tool)
- [5. Context](#5-context)
- [6. State và persistence](#6-state-và-persistence)
- [7. Control và guardrail](#7-control-và-guardrail)
- [8. Tracing](#8-tracing)
- [9. Evaluation](#9-evaluation)
- [10. Issue mở và nguyên nhân gốc](#10-issue-mở-và-nguyên-nhân-gốc)
- [11. Tài liệu lệch so với code](#11-tài-liệu-lệch-so-với-code)

---

## 1. Tóm tắt

Hệ thống hiện tại là một workflow gồm 22 node trên LangGraph. Workflow chính có 11 role gọi model, và 10 role trong số đó làm việc theo cùng một cách. Code đọc dữ liệu và ghép toàn bộ vào prompt. Model được gọi một lần và trả về một JSON lớn chứa cả artifact. Sau đó code sửa những chỗ sai trong JSON rồi lưu lại.

Hai trường hợp khác với cách trên. Role `corpus_builder` có một vòng gọi tool để tìm web. Assistant có một vòng đọc dữ liệu, nhưng vòng này mô phỏng tool call bằng structured output thay vì dùng tool call của provider.

Cách làm hiện tại có sáu khoảng cách so với một harness thông thường. Bảng dưới đây xếp chúng theo mức độ cản trở việc cải thiện chất lượng.

| # | Khoảng cách | Hệ quả |
|---|---|---|
| G1 | Hệ thống không ghi lại các lần gọi model: không lưu input, output thô, lỗi parse hay kết quả của tool | Nhóm không biết agent đã nhận dữ liệu gì và vì sao trả kết quả sai. Chín issue đang mở (#126, #134 đến #139, #142, #143) ghi rằng lỗi được tìm ra bằng cách đọc code, không phải bằng cách xem lại một run |
| G2 | Hệ thống không có evaluation harness và không có baseline | Mỗi thay đổi prompt chỉ được đánh giá qua vài run chạy tay, nên nhóm không biết thay đổi đó làm kết quả tốt lên hay kém đi |
| G3 | Role không có tool để đọc dữ liệu, kiểm tra kết quả hay ghi từng phần | Model phải viết lại toàn bộ artifact mỗi lần, và không tự kiểm tra được trích dẫn hay link của mình |
| G4 | Mỗi node tự ghép context, đưa vào mọi dữ liệu, không giới hạn số token và không lưu lại context đã dùng | Context lớn dần theo project. Lỗi chọn sai chỉ thị (#136) và lỗi dùng dữ liệu cũ (#139) khó được phát hiện |
| G5 | Code tự sửa lỗi của model hoặc thay bằng một giá trị fallback, không báo lại cho model | Model lặp lại cùng một lỗi. Nhóm không biết prompt nào gây ra lỗi, vì 11 hàm sửa output và 2 fallback (#129) đã làm lỗi không còn hiện ra |
| G6 | Khi parse lỗi, code gọi lại model với cùng một input. Code cũng không phân biệt lỗi tạm thời của provider với lỗi trong nội dung | Một bước có thể tốn gấp ba chi phí mà model vẫn không biết mình sai ở đâu |

G1 và G2 đứng đầu vì chúng quyết định việc sửa các khoảng cách còn lại: nếu không có trace và baseline, nhóm không đo được tác động của bất kỳ thay đổi nào. Từ G3 đến G6 là các nguyên nhân trực tiếp làm giảm chất lượng kết quả.

Các mục sau trình bày bằng chứng cho từng khoảng cách.

## 2. Workflow và agent

Bảng dưới đây liệt kê những phần đã có.

| Phần đã có | Bằng chứng |
|---|---|
| Khung workflow có thứ tự bước do code quyết định, các giai đoạn và review point cố định | `modules/workflow/requirements_engineering/graph.py`, `definition.v2.json` |
| Mỗi role là một node; node gọi model qua `_invoke` | `nodes.py:260` |
| Vòng tool duy nhất của workflow: `corpus_builder` tìm web | `nodes.py:822` (`_search_for_corpus`), `corpus_search.run_search_loop` |
| Assistant đọc dữ liệu qua 14 read tool, tối đa `max_reads` lần | `modules/workflow/assistance/definition.v1.json` (khóa `tools`), `features/assistant/service.py` |

Workflow là lựa chọn phù hợp cho khung của hệ thống, vì người dùng review ở các điểm cố định và chi phí của một run ước lượng được trước. Điểm còn thiếu nằm bên trong từng bước. Một số việc đòi hỏi model tra cứu rồi tự sửa, ví dụ phân tích nhiều cuộc phỏng vấn hoặc sửa specification theo lỗi của validator. Hiện tại model phải hoàn thành những việc này trong một lần gọi.

## 3. Agent loop

Trong một agent loop, model gọi tool, đọc kết quả, rồi quyết định bước tiếp theo cho tới khi xong việc. Workflow hiện tại không có loop này, nên mọi lỗi đều được xử lý bên ngoài model. Bảng dưới đây cho thấy từng loại lỗi đang được xử lý ra sao.

| Thành phần | Hiện tại | Bằng chứng | Khoảng cách |
|---|---|---|---|
| Số lần gọi mỗi bước | 1 (trừ corpus builder, interviewer và persona agent lặp theo lượt hỏi đáp do graph điều khiển) | `nodes.py:260-320` | Không có loop cho model tự quyết định |
| Kết thúc | Model trả JSON theo schema | `model.with_structured_output(schema)`, `nodes.py:295` | Không có tool kết thúc có kiểm tra |
| Lỗi parse | Gọi lại cùng messages, tối đa 3 lần | `_LLM_PARSE_ATTEMPTS = 3`, `nodes.py:107`, `287-311` | Lỗi không được đưa lại cho model |
| Lỗi tạm thời của provider | `max_retries` của client LangChain | `modules/model_access/factory.py:89` | Chồng lên vòng 3 lần ở trên; một lỗi có thể thành 3 x N lần gọi |
| Lỗi nội dung (link sai, enum lạ, trích dẫn không khớp) | Code sửa hoặc bỏ sau khi nhận | 11 hàm `_normalize_*`, `_keep_valid`, `_salvage_observations`, `_fail_on_untestable` (`nodes.py:988`, `2003-2138`, `2433-2451`, `2922-2932`) | Model không biết mình sai; không có số liệu về tần suất sửa |
| Fallback khi model không chọn gì | Giữ các hit đầu tiên của tìm kiếm | `nodes.py:922-948` | Thay quyết định của model bằng quy tắc cố định (#129) |
| Lỗi của node | `safe_node` đổi mọi exception thành `status: failed` | `nodes.py:357` | Đúng cho run; nhưng exception chỉ còn là một chuỗi `message`, không có trace của lần gọi gây lỗi |

Kích thước của output cho thấy một hệ quả khác của cách gọi một lần. Bảng sau lấy từ run demo có 3 persona, dùng model `deepseek-v4.1-flash`.

| Role | Lần gọi | Tổng token ra | Token ra trung bình mỗi lần |
|---|---|---|---|
| backlog_manager | 2 | 12.351 | khoảng 6.200 |
| requirement_engineer | 2 | 11.130 | khoảng 5.600 |
| analyst | 1 | 8.450 | 8.450 |
| persona_generator | 1 | 6.909 | 6.909 |

Mỗi role viết artifact sinh khoảng 5.000 đến 8.000 token trong một lần gọi, vì role phải viết lại toàn bộ artifact. Requirement engineer và backlog manager được gọi lần thứ hai để sửa lỗi do validator báo, và lần đó chúng cũng viết lại toàn bộ. Số token này tăng theo số item, nên project càng lớn thì mỗi lần sửa càng tốn.

Output dài còn làm tăng nguy cơ model sinh lỗi. Comment ở `nodes.py:282-285` ghi lại một lần model trả về 386 KB dữ liệu hỏng trên gateway thật ngày 2026-10-27.

## 4. Tool

Workflow chính gần như không có tool, còn assistant đã có một bộ tool đọc dữ liệu. Bảng dưới đây so sánh hai bên theo từng nhóm tool.

| Nhóm tool (theo [agent harness concepts](../../learning/agent-harness-concepts.md) mục 5.2) | Workflow chính | Assistant |
|---|---|---|
| Read / search | Không có. Code đọc trước và đưa vào prompt | 14 tool: `project_overview`, `list_documents`, `read_document`, `search_items`, `read_item`, `trace_item`, `open_issues`, `coverage_gaps`, `latest_run`, `run_settings`, `look_up_term`, `read_guide`, `step_info`, `budget_left` (`features/assistant/tools/reads.py`) |
| Verify | Không có. Kiểm tra chạy sau khi model trả lời, kết quả không quay lại model | Không có |
| Write (staged) | Không có. Model trả toàn bộ artifact; `ArtifactSink` ghi từng item ngay trong node. **Đã sửa một phần** (PR 6.2): node ghi vào change set của bước qua `StepChanges`, và `RunWalker` lưu change set khi bước thành công; model vẫn trả toàn bộ artifact | Không áp dụng (chỉ đọc) |
| Finish | Structured output | Structured output (`AssistantDecision`) |
| External | `SearchWeb` của corpus builder; `research_search` và `project_documents` qua `configurable` | Không có (theo thiết kế) |
| Planning, delegation | Không có | Không có |

Ba điểm của các tool hiện có nên được dùng tiếp trong thiết kế mới:

- Tool của run được bọc trong một lớp chung. Lớp này ghi event `tool_call` và đặt timeout cho tool (`features/runs/executor.py:672`, `runs.tool_timeout`).
- File mô tả `search_web.md` nêu khi nào nên dùng tool, cách viết truy vấn và ví dụ. Cách viết này đúng với khuyến nghị của nguồn [T1] ([agent harness concepts](../../learning/agent-harness-concepts.md) mục 11).
- Read tool của assistant trả về key và tiêu đề của item, và cắt ngắn kết quả bằng `_cap` và `_fit`. Mỗi tool cũng có thông tin hiển thị trên trang.

Tuy vậy, workflow chưa dùng lại được read tool của assistant ngay, vì ba lý do:

- Các tool này chạy trên `AsyncSession`, còn node của workflow chạy đồng bộ trên `Session`.
- Mọi tool nhận chung một tham số `key`, nên không có chỗ cho tham số riêng của từng tool.
- `read_document` không trả về nội dung của artifact (#137).

## 5. Context

Context là toàn bộ nội dung được gửi cho model trong một lần gọi. Hiện mỗi node tự quyết định nội dung này. Bảng dưới đây ghi từng khía cạnh của việc dựng context và điểm còn thiếu.

| Khía cạnh | Hiện tại | Bằng chứng | Khoảng cách |
|---|---|---|---|
| Ai dựng context | Mỗi node tự đọc qua `ArtifactSink` và ghép thành dict `prompt_values`. **Đã sửa một phần**: node đọc qua `EntryReader` của bước (PR 6.2); giá trị đi qua `ContextBuilder` theo công thức của role, công thức khai báo section nào role được nhận (PR 4.4); node vẫn tự viết text của từng section; cột bằng chứng mô tả code trước khi sửa | ví dụ `analyst_node`, `nodes.py:2160-2200`; `requirement_engineer_node`, `nodes.py:2600-2640` | Không có thành phần context riêng; logic lặp ở 11 node |
| Cấu trúc prompt | System cố định theo version, User có các tag dữ liệu | `modules/workflow/prompts.py`, prompt `.md` có frontmatter khai báo input | Không có khoảng cách; nên dùng tiếp |
| Thứ tự ổn định cho cache | Item sắp theo key, field theo thứ tự schema | `views.py` | Không có khoảng cách; nên dùng tiếp |
| Cache với Anthropic | Không gửi `cache_control` | `modules/model_access/factory.py:98`, issue #126 | Không có cache với model Anthropic |
| Chọn dữ liệu | Đưa hết trước: analyst nhận mọi message của mọi transcript và toàn bộ analysis; engineer nhận toàn bộ analysis và specification | `nodes.py:2164-2190`, `2610-2640` | Số token tăng tuyến tính theo kích thước project; không có ngân sách token |
| Cắt có giới hạn | Interviewer và persona agent nhận 8 message cuối (`runs.message_history.max_interview_messages = 8`); router nhận 8 message gần nhất, mỗi dòng 300 ký tự | `nodes.py:3295`, `1529`, `1970`; `executor.py:96-97` | Cắt cứng, không tóm tắt phần bị bỏ |
| Chỉ thị của bước | `_directive_for` lấy feedback review mới nhất, chỉ xem rework directive khi không có feedback. **Đã sửa** (PR 4.1): task brief đưa chỉ thị cho đúng node, mới trước, chỉ thị đã nhận ở phần riêng; cột bằng chứng mô tả code trước khi sửa | `nodes.py:675`, issue #136 | Thứ tự ưu tiên chỉ thị sai và nằm rải trong node |
| Độ mới của dữ liệu | Danh sách persona đọc từ state đã lưu khi tiếp tục sau review. **Đã sửa** (PR 4.2): state không giữ danh sách item, bước đọc item của project khi chạy; cột bằng chứng mô tả code trước khi sửa | `executor.py` `_resumed_state`, issue #139 | Context dựa trên bản sao cũ trong state |
| Ghi lại context | Không lưu messages đã gửi. **Đã có một phần** (PR 4.4): mỗi lần gọi model ghi event `context` vào span đang mở, gồm tên, độ ổn định và số token ước lượng của từng section; messages vẫn chưa được lưu | `RunStepRow` không có cột input | Không trả lời được "model đã thấy gì" |

Ở quy mô của run demo, kích thước context chưa gây ra vấn đề đo được. Analyst, requirement engineer và persona generator nhận nhiều nhất khoảng 12.000 token mỗi lần gọi. Corpus builder nhận tới 62.000 token vì phải đọc kết quả tìm web.

Vấn đề nằm ở cách tổ chức context. Khi toàn bộ dữ liệu được đưa vào prompt, model phải viết lại toàn bộ output. Ngoài ra, hệ thống không có thành phần nào để giới hạn hay đo context khi project lớn lên.

## 6. State và persistence

Hệ thống lưu được state sau mỗi bước, nhưng phần dừng và chạy tiếp là code tự viết.

| Phần đã có | Bằng chứng | Ghi chú |
|---|---|---|
| State giữ tham chiếu (id, key, version), không giữ bản sao nội dung | `state.py` | Đúng hướng. Danh sách tham chiếu item từng cũ sau review (#139); PR 4.2 bỏ các danh sách này khỏi state |
| State lưu sau mỗi bước vào `run_steps.state_json` | `features/runs/models.py:96` | Resume và retry đọc từ đây |
| Pause, resume, retry tự viết, không dùng checkpointer của LangGraph | issue #131 | Quyết định chưa ghi lại; xem `07-target-architecture.md` mục 6 |
| Bước không có memory riêng (todo, ghi chú làm việc) | | Chưa cần khi mỗi bước chỉ gọi model một lần; có thể cần khi bước chạy thành loop |

## 7. Control và guardrail

Hệ thống đã có các giới hạn ở mức run.

| Phần đã có | Bằng chứng |
|---|---|
| Giới hạn số bước của run (`max_steps`, mặc định 80) và recursion limit | `domain/run_config.py:22`, `executor.py:596` |
| Kiểm tra chi phí và budget trước mỗi lần gọi (`UsageGate.before_call`) | `executor.py:183` |
| Timeout của tool | `executor.py:672` |
| Cancel kiểm tra giữa các bước | `executor.py:703` |
| Luật "dữ liệu trong tag là dữ liệu" trong prompt | ví dụ `analyst.v2.md`, mục Rules |
| Domain rule chạy khi ghi (`ArtifactSink`); từ PR 6.2, rule chạy khi node ghi vào change set của bước | `features/artifacts/service.py`, `domain/change_set.py` |

Hệ thống còn ba khoảng cách:

- Các vòng lặp của workflow không được giới hạn theo cùng một cách. Khi vòng của validator hết số lần cho phép, run vẫn kết thúc thành công. Ngược lại, vòng từ analyst quay về phỏng vấn chỉ bị chặn bởi `max_steps`, và khi chạm giới hạn này thì run bị lỗi ([definition-driven graph](../definition-driven-graph.md) mục 1, issue #130).
- Bên trong một bước chưa có giới hạn về số lượt và số tool call, vì chưa có bước nào chạy thành loop.
- Domain rule chặn được dữ liệu sai khi ghi, nhưng lỗi không được trả lại cho model để model sửa.

## 8. Tracing

Report đặt yêu cầu `nfr:call-records` như sau: "After a run, the development team can view the input, output, model, number of tokens, cost and duration of each call to a model provider". Bảng dưới đây đối chiếu yêu cầu này với những gì code đang lưu.

| Dữ liệu | Có lưu | Nơi lưu |
|---|---|---|
| Model id của bước | Có, một giá trị cho cả bước | `run_steps.model_id` |
| Số lần gọi của bước | Có | `run_steps.llm_calls` |
| Token, chi phí, thời gian | Có, cộng dồn theo bước | `run_steps.usage_json` |
| Ghi chú và báo cáo của agent | Có | `run_steps.notes_json`, message của thread |
| Item được tạo | Có | `run_steps.produced_json` |
| Snapshot state sau bước | Có | `run_steps.state_json` |
| Token sinh ra theo thời gian thực | Có, dạng event `token` | `run_events` |
| Tool call (tên, tham số) | Có, dạng event `tool_call` | `run_events` |
| Kết quả của tool | Không | |
| Input messages của từng lần gọi | Không | |
| Output thô, output đã parse | Không | |
| Lỗi parse và các lần retry | Chỉ log `llm retry` của structlog | stdout |
| Các lần code sửa output | Chỉ log `warning` (25 chỗ trong `nodes.py`) | stdout |
| Quyết định của decision layer | Chỉ log `decision` | stdout, `nodes.py:121` |
| Version của prompt | Không lưu theo lần gọi; suy ra được từ version definition của run | |
| `runs.trace_id` | Cột có, API trả ra, nhưng không chỗ nào gán giá trị | `features/runs/models.py:66`, `features/runs/service.py:105` |
| Tích hợp công cụ tracing (LangSmith, Langfuse, OpenTelemetry) | Không | tìm trong `backend/` không có |

Hệ thống chưa đạt `nfr:call-records`, vì input và output của từng lần gọi không được lưu. Các event hiện có phục vụ trang theo dõi run của người dùng, nên chúng không chứa đủ thông tin để tìm nguyên nhân khi agent trả kết quả sai.

## 9. Evaluation

Nhóm đã có thiết kế và một số công cụ phụ trợ, nhưng chưa có evaluation harness chạy được.

| Phần đã có | Bằng chứng |
|---|---|
| Thiết kế evaluation harness (dataset, config, trả lời review không cần người, metric) | `../experiments.md`, ghi rõ "Nothing described here is implemented yet" |
| Test chạy workflow với model giả có kịch bản | `backend/tests/support/fake_llm.py`, `tests/test_workflow.py` |
| Script xuất run ra file | `backend/scripts/export_run.py` |
| Notebook benchmark | `notebooks/benchmark_run.ipynb` |
| Kế hoạch cải thiện theo bước nhỏ có đo | report, chương 7, mục "Quality of the Results" |

Hệ thống còn thiếu bốn phần: một bộ task cố định, grader chạy tự động, baseline được lưu lại, và trace đủ chi tiết để chấm quá trình làm việc của agent. Test với model giả không thay được các phần này, vì test đó chỉ kiểm tra thứ tự chạy của các bước, không kiểm tra chất lượng của kết quả.

## 10. Issue mở và nguyên nhân gốc

Bảng dưới đây nối từng issue đang mở với thành phần harness gây ra nó và với phần thiết kế sẽ xử lý nó.

| Issue | Tiêu đề rút gọn | Thành phần harness liên quan | Hướng xử lý trong target design |
|---|---|---|---|
| #126 | Không có `cache_control` với Anthropic | Context, model gateway | Cache breakpoint do model gateway đặt (`04-context-design.md` mục 5) |
| #129 | Fallback thay bằng chứng | Loop, verify | Bỏ fallback; trả lỗi cho model; dừng có thông báo khi không đủ nguồn |
| #130 | Vòng về phỏng vấn thiếu giới hạn, phỏng vấn lại mọi người | Control, context | Giới hạn trong definition (`../definition-driven-graph.md`); task brief nêu persona cần hỏi |
| #131 | Persistence tự viết | State | Dùng checkpointer của LangGraph cho state điều khiển, và commit idempotent cho kết quả của bước (`07-target-architecture.md` mục 6) |
| #134 | Yêu cầu của người dùng không được ghi là yêu cầu | Tool, context | Write tool có `origin`; task brief mang yêu cầu |
| Chưa có issue, cùng nguyên nhân với #134 | Điều ghi rõ trong ý tưởng bị mất trước bản specification: analyst và requirement engineer chỉ nhận lời của persona làm nguồn, nên con số mà persona không nhắc lại bị coi là chưa xác nhận | Domain rule, context | Ý tưởng là một input của người dùng và là nguồn hợp lệ của requirement, như yêu cầu ở #134: ghi `origin`, không ghi thành lời của stakeholder ([migration plan](08-migration-plan.md) mục 12) |
| #135 | Message không thêm được persona | Workflow routing | Ngoài phạm vi harness; cần node hoặc tool riêng |
| #136 | Feedback cũ được dùng thay cho chỉ thị mới | Context | Task brief có thứ tự ưu tiên rõ (`04-context-design.md` mục 3) |
| #137 | Assistant không đọc được nội dung artifact | Tool | `entries_read_artifact` dùng chung (`03-tools-design.md`) |
| #138 | API thêm persona không có trích dẫn | Domain rule | Ngoài phạm vi harness; luật của Artifacts |
| #139 | Persona cũ sau review | Context, state | Đọc entry tại thời điểm dựng context, không đọc từ state |
| #143 | Run chạy trên thread của API | Execution | Worker theo `../target-design.md` mục 5 |

Tám issue trong bảng (#126, #134 đến #139, #143) ghi rằng lỗi được tìm ra bằng cách đọc code. Khi mỗi lần gọi model có trace, nhóm có thể tìm ra các lỗi liên quan đến context và tool bằng cách đọc trace của một run.

## 11. Tài liệu lệch so với code

Trong lúc đọc code, nhóm cũng ghi lại những tài liệu không còn đúng với code. Cột cuối nêu cách xử lý từng chỗ.

| Tài liệu | Điểm lệch | Xử lý |
|---|---|---|
| `../README.md` mục 4 (Backend modules) | Liệt kê feature `auth`, `model_settings`, thiếu `me`, `documents`, `exports`, `assistant`; `platform/` được mô tả là chứa "background run executor" trong khi executor ở `features/runs/`; `modules/model_access/` được mô tả là "một định dạng chung cho tool call" nhưng chỉ có tạo model và usage | Sửa trong đợt này: mục 4 mô tả code hiện tại và trỏ sang target design |
| `../definition-driven-graph.md` | Đo trên branch `feat/epic-kind`, nhắc `definition.v3.json`; branch hiện tại chỉ có v1 và v2 | Giữ nguyên; khi thực hiện, đo lại trên main |
| `../README.md` và `../prompts.md` | Nói prompt cố định "để dùng prompt cache của provider"; với Anthropic điều này chưa đúng (#126) | Sửa khi đóng #126 |
| `../experiments.md` | Đúng (ghi rõ chưa có code); cần thêm phần trace và grader theo `06-evaluation-loop.md` | Cập nhật khi làm evaluation harness |
| `../../API.md` | Khớp code, trừ các endpoint của chức năng chưa làm (comments, members, notifications, provider credentials, `/health`, `/ready`, project stream và activity); các endpoint này tương ứng issue mở | Giữ; đánh dấu "planned" khi làm từng issue |
| report chương 5, "Runtime Components" | Mô tả tracing tool như đã có | Đúng theo quy ước "design is not implementation" của report; code cần đạt theo `05-tracing-design.md` |
