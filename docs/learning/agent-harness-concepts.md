# Agent harness: khái niệm và các thành phần

- **Loại tài liệu:** ghi chú học tập. Tài liệu không mô tả code của repo.
- **Chủ đề:** các thành phần của một agent harness: workflow và agent, agent loop, tool, context, state và memory, control, tracing, evaluation.
- **Mục đích:** làm căn cứ cho bản so sánh với hệ thống hiện tại ([current state gap](../architecture/agent-harness/02-current-state-gap.md)) và cho target architecture ([target architecture](../architecture/agent-harness/07-target-architecture.md)).
- **Phương pháp:** đọc các nguồn công khai của các nhóm xây agent (danh sách ở mục 11).
- **Ngày:** 2026-12-15; cập nhật 2026-12-16 (thêm compaction, các loại memory, pattern chống prompt injection).

## Mục lục

- [1. Định nghĩa](#1-định-nghĩa)
- [2. Khung phân tích](#2-khung-phân-tích)
- [3. Workflow và agent](#3-workflow-và-agent)
- [4. Agent loop](#4-agent-loop)
- [5. Tool](#5-tool)
- [6. Context](#6-context)
- [7. State, memory và persistence](#7-state-memory-và-persistence)
- [8. Control, guardrail và human in the loop](#8-control-guardrail-và-human-in-the-loop)
- [9. Observability và tracing](#9-observability-và-tracing)
- [10. Evaluation](#10-evaluation)
- [11. Nguồn](#11-nguồn)
- [12. Checklist](#12-checklist)

---

## 1. Định nghĩa

Model chỉ nhận vào một dãy token và sinh ra một dãy token. Để model làm được một việc nhiều bước, cần một lớp code bao quanh model, gọi là **agent harness** (hay agent scaffold, agent runtime). Harness quyết định:

- model nhìn thấy gì ở mỗi lần gọi (context);
- model được làm gì ngoài việc trả lời (tool);
- khi nào gọi model lần nữa và khi nào dừng (loop và control);
- dữ liệu nào được lưu lại giữa các lần gọi và giữa các phiên (state, memory);
- những gì được ghi lại để người phát triển xem lại (tracing);
- cách đo một thay đổi của harness làm kết quả tốt hơn hay xấu đi (evaluation).

Claude Code, Claude Agent SDK, OpenAI Agents SDK, LangChain `create_agent` và Deep Agents là các harness dùng chung. Nhóm phát triển khoai-lang-graph tự viết harness của hệ thống trên LangGraph và langchain-core.

Chất lượng output của agent phụ thuộc vào harness gần như ngang với model. Với cùng một model, một harness để model tự kiểm tra kết quả qua tool và nhận lỗi để sửa thường cho kết quả tốt hơn một harness bắt model viết một lần rồi để code sửa lỗi phía sau. Theo [H1], một model coding hàng đầu chạy trong vòng lặp qua nhiều context window, nếu chỉ nhận một prompt mô tả mục tiêu chung, không xây xong một ứng dụng web đạt chất lượng. Harness trong bài viết đó giải quyết vấn đề bằng cách thêm file ghi tiến độ, script khởi tạo và yêu cầu agent làm từng phần. Theo [H2], agent chấm việc của chính mình thường cho điểm cao hơn thực tế.

## 2. Khung phân tích

Các nguồn không dùng chung một danh sách thành phần. Tài liệu này ghép các thành phần theo thứ tự một lần gọi model đi qua, dựa trên cách chia của Anthropic (agent loop, tool, context engineering, eval: [A1], [T1], [C1], [E1]), của LangChain Deep Agents (planning, filesystem, subagent, middleware: [D1]) và của OpenTelemetry cho phần tracing ([O1]):

| # | Thành phần | Phạm vi |
|---|---|---|
| 1 | Workflow và agent | Bên quyết định bước kế tiếp: code hoặc model |
| 2 | Agent loop | Số lần gọi model trong một bước và điều kiện kết thúc bước |
| 3 | Tool | Cách model đọc, tìm, kiểm tra và ghi |
| 4 | Context | Token model thấy ở mỗi lần gọi, thứ tự và giới hạn của chúng |
| 5 | State, memory, persistence | Dữ liệu tồn tại giữa các lần gọi, các bước và các phiên |
| 6 | Control, guardrail, human in the loop | Cơ chế chặn agent làm sai, tốn quá mức, hoặc làm việc cần người duyệt |
| 7 | Observability, tracing | Bản ghi cho phép đọc lại agent đã thấy gì, làm gì và vì sao, sau khi chạy |
| 8 | Evaluation | Cách đo tác động của một thay đổi prompt, tool, context hay model lên kết quả |

Thành phần 7 và 8 không tham gia vào một lần gọi model, nhưng thiếu chúng thì không đo được tác động khi cải thiện sáu thành phần còn lại.

## 3. Workflow và agent

Anthropic phân biệt hai kiểu hệ thống ([A1]):

- **Workflow**: model và tool được điều phối theo đường đi do code định sẵn. Các mẫu thường gặp gồm prompt chaining (bước sau dùng output của bước trước), routing (phân loại input rồi chuyển sang nhánh chuyên biệt), parallelization, orchestrator-workers và evaluator-optimizer (một model viết, một model chấm, lặp lại).
- **Agent**: model tự quyết định dùng tool nào và bao nhiêu lần, trong một vòng lặp, cho đến khi xong việc hoặc chạm giới hạn.

Hai kiểu này có thể kết hợp với nhau. Với một quy trình đã biết trước các giai đoạn (lập kế hoạch, thu thập, phỏng vấn, phân tích, đặc tả, kiểm tra), code nên quyết định thứ tự các giai đoạn, vì người dùng cần review ở các điểm cố định và chi phí phải đoán trước được. Bên trong mỗi giai đoạn, các việc như "phân tích 20 cuộc phỏng vấn" hay "sửa đặc tả theo 5 lỗi kiểm tra" phù hợp với agent hơn, vì model cần tra cứu, thử, nhận lỗi và sửa.

Cách kết hợp này được gọi là **agentic step trong deterministic workflow**, tức là workflow có thứ tự bước do code quyết định. [M1] và [M2] cùng lưu ý rằng khi nhiều agent cùng làm một việc, mỗi agent phải thấy đủ quyết định của các agent khác; nếu không, kết quả của các agent mâu thuẫn nhau. Một workflow có các bước tuần tự, trong đó mỗi bước đọc kết quả đã lưu của bước trước, giảm được rủi ro này.

## 4. Agent loop

### 4.1 Vòng lặp cơ bản

```
messages = [system, user(task)]
loop:
    reply = model(messages, tools)
    if reply không gọi tool: kết thúc
    for call in reply.tool_calls:
        result = run_tool(call)          # lỗi cũng là một result
        messages.append(tool_result(call.id, result))
    kiểm tra giới hạn (số lượt, token, chi phí, thời gian, cancel)
```

Các điểm thiết kế:

| Điểm | Lựa chọn | Ghi chú |
|---|---|---|
| Cách kết thúc | (a) model trả lời không gọi tool; (b) model gọi một tool kết thúc (`submit`, `finish`) với output có schema; (c) code dừng khi đủ điều kiện | (b) cho output có cấu trúc mà vẫn để model tự quyết định thời điểm xong |
| Output có cấu trúc | structured output (JSON schema) của provider, hoặc tool kết thúc có input schema | Tool kết thúc cho phép kiểm tra rồi trả lỗi về cho model sửa |
| Lỗi của tool | trả về model như một tool result có `is_error` | Model tự sửa tham số; không nuốt lỗi, không để code đoán ý model |
| Lỗi parse output | trả lại thông báo lỗi validation cho model trong lượt sau | Thay cho việc gọi lại từ đầu với cùng input |
| Lỗi tạm thời của provider (timeout, 429, 5xx) | retry có backoff ở tầng model client, không tính là một lượt của agent | Tách khỏi lỗi nội dung |
| Giới hạn | số lượt, số tool call, token vào và ra, chi phí, thời gian, cancel | Khi chạm giới hạn: kết thúc có kiểm soát, ghi lý do |

### 4.2 Self-verification

Model hay đánh giá kết quả của chính mình cao hơn thực tế ([H2]). Các cách giảm:

- **Tool kiểm tra bằng code**: tool chạy luật bằng code (schema, trích dẫn có trong nguồn không, link có hợp lệ không) và trả danh sách lỗi. Model sửa đến khi tool không còn báo lỗi hoặc hết lượt.
- **Evaluator riêng**: một agent khác (prompt khác, có thể model khác) chấm output theo rubric; mẫu evaluator-optimizer của [A1] và cách tách generator và evaluator của [H2].
- **Kiểm tra cuối bằng code**: domain rule chạy lúc lưu, trả lỗi cuối cùng nếu model vẫn sai.

Lỗi nào code phát hiện được thì nên trả về model ngay trong loop, không đợi đến lúc lưu mới chặn, và code không âm thầm sửa thay model. Khi code âm thầm sửa output, lỗi bị ẩn đi, nên không ai biết prompt nào cần sửa.

## 5. Tool

### 5.1 Tool là hợp đồng giữa code và model

Theo [T1], một tool tốt cho agent khác với một API tốt cho lập trình viên. Các nguyên tắc chính gồm:

1. **Chọn đúng tool, không bọc mọi endpoint.** Một tool nên làm trọn một việc mà agent hay cần, ví dụ `search_transcript(persona, query)` thay cho `list_messages` rồi để model tự lọc. Một số ít tool, mỗi tool làm trọn một việc, cho kết quả tốt hơn nhiều tool chỉ bọc lại từng endpoint.
2. **Namespacing.** Tên có tiền tố theo nhóm (`entries_search`, `entries_read`, `web_search`) giúp model chọn đúng khi số tool tăng. Cách đặt tên tốt nhất phụ thuộc model, nên chọn bằng eval.
3. **Trả về ngữ cảnh có nghĩa.** Dùng key và tên mà model hiểu (`PER-002`, tên persona), không trả UUID nội bộ. Thêm tham số `response_format` (`concise` hoặc `detailed`) khi output có thể dài.
4. **Tiết kiệm token.** Phân trang, lọc, cắt ngắn có báo ("còn 40 kết quả, thu hẹp truy vấn"), giới hạn kích thước mặc định.
5. **Lỗi có hướng dẫn.** Thông báo lỗi nói sai ở đâu và nên gọi thế nào, ví dụ "không có item `RR-019`; các key gần nhất: `RR-009`, `RR-010`".
6. **Mô tả như viết cho một nhân viên mới.** Mô tả của tool và của tham số nói rõ khi nào dùng, input mẫu và giới hạn. Mô tả là một phần của prompt, nên cần có version như prompt.
7. **Cải thiện tool bằng eval.** Đo số lần gọi thừa, số lỗi tham số, số token; đọc transcript để thấy model hiểu sai mô tả ở đâu.

### 5.2 Các nhóm tool của một harness

| Nhóm | Ví dụ | Đặc điểm |
|---|---|---|
| Read / search | đọc item theo key, tìm trong transcript, đọc tài liệu | Không đổi gì; an toàn để model gọi nhiều lần; là cách lấy context theo nhu cầu (mục 6.3) |
| Verify | kiểm tra trích dẫn, kiểm tra schema, kiểm tra link | Không đổi gì; trả danh sách lỗi |
| Write (staged) | thêm, thay, giải quyết một item vào bản nháp thay đổi | Ghi vào change set của bước, không ghi DB ngay; domain rule chạy ngay khi gọi và trả lỗi |
| Finish | `submit` kèm tóm tắt và báo cáo | Kết thúc loop; chạy kiểm tra toàn bộ change set |
| External | tìm web, tìm bài báo | Có timeout, ghi trace, có giới hạn số lần |
| Planning | todo list, ghi chú làm việc | Model tự ghi kế hoạch và đọc lại (mục 6.4) |
| Delegation | gọi subagent | Subagent làm việc trong context riêng, trả kết quả ngắn |

Write tool dạng staged đặc biệt quan trọng với hệ thống lưu kết quả có cấu trúc. Model không phải viết lại toàn bộ artifact trong một output lớn, mà gọi nhiều write tool nhỏ và nhận kết quả kiểm tra sau mỗi lần gọi. Code chạy bước vẫn là thành phần duy nhất lưu vào DB, trong một transaction khi bước kết thúc.

### 5.3 Tool qua MCP

Model Context Protocol (MCP) chuẩn hóa cách một tool server công bố tool cho agent. MCP phù hợp khi nhiều agent hoặc nhiều ứng dụng dùng chung một tool. Với tool nằm trong cùng process và cần chung transaction với domain, gọi hàm trực tiếp đơn giản hơn. Hệ thống có thể thêm MCP sau cho client bên ngoài, ví dụ một client dòng lệnh đọc project.

## 6. Context

### 6.1 Context là tài nguyên có hạn

Anthropic định nghĩa context engineering là việc chọn tập token nhỏ nhất mà vẫn có nhiều tín hiệu nhất để model làm đúng việc ([C1]). Lý do:

- **Context rot**: khi số token trong context tăng, khả năng model nhớ và dùng đúng thông tin trong đó giảm ([C1], [C2]). Context dài hơn không có nghĩa là kết quả tốt hơn.
- **Chi phí và độ trễ** tăng theo số token input; output lớn làm tăng nguy cơ model sinh nội dung lặp hoặc bị cắt giữa chừng.
- **Prompt cache** chỉ có tác dụng với phần đầu không đổi của prompt ([C3]).

### 6.2 Cấu trúc context của một lần gọi

| Phần | Nội dung | Tính ổn định | Ghi chú |
|---|---|---|---|
| System | vai trò, mục tiêu, luật, định dạng output | Cố định theo version của prompt | Đặt cache breakpoint sau phần này |
| Tool definitions | tên, mô tả, schema | Cố định theo role | Đổi danh sách tool giữa chừng làm mất cache ([C3]) |
| Ngữ cảnh chung của project | tóm tắt project, kế hoạch, thuật ngữ | Ít đổi trong một run | Cache breakpoint thứ hai |
| Task brief | việc của lần này, chỉ thị mới nhất, giới hạn | Đổi mỗi bước | Đặt gần cuối để model chú ý ([C3]) |
| Dữ liệu làm việc | item, transcript, kết quả tool | Đổi mỗi lượt | Phần cần chọn lọc và nén |

[C3] đưa ra các quy tắc thực hành sau: giữ phần đầu của prompt ổn định, chỉ append, serialize theo thứ tự cố định (không chèn timestamp vào đầu system prompt), và không bỏ tool khỏi danh sách giữa chừng mà dùng logit masking hoặc để tool từ chối.

### 6.3 Ba chiến lược chọn dữ liệu

| Chiến lược | Cách làm | Hợp khi | Rủi ro |
|---|---|---|---|
| Đưa hết trước (pre-load) | code đọc mọi dữ liệu liên quan và đặt vào prompt | dữ liệu nhỏ và mọi phần đều cần | số token tăng tuyến tính theo kích thước project; context rot |
| Lấy theo nhu cầu (just-in-time) | prompt chỉ có danh mục (key, tiêu đề); model gọi read tool khi cần chi tiết | dữ liệu lớn, mỗi việc chỉ cần một phần | thêm lượt gọi; model có thể bỏ sót nếu không biết phải tìm gì |
| Kết hợp | đưa trước bản tóm tắt và danh mục, chi tiết lấy qua tool | phần lớn trường hợp thực tế | cần thiết kế tóm tắt và danh mục tốt |

[C1] mô tả Claude Code theo cách kết hợp: file quan trọng được nạp sẵn, phần còn lại model tìm bằng `glob` và `grep`.

### 6.4 Kỹ thuật cho việc dài

| Kỹ thuật | Mô tả | Nguồn |
|---|---|---|
| Compaction | khi gần đầy context, tóm tắt lịch sử và bắt đầu lại với bản tóm tắt | [C1] |
| Clear tool results | bỏ nội dung kết quả tool cũ, giữ dấu vết rằng đã gọi | [C1] |
| Context reset kèm handoff | kết thúc phiên, ghi bản bàn giao có cấu trúc, phiên mới đọc bản bàn giao. Theo [H2], với Opus 4.5 gần như không còn cần reset, và bản harness cuối cùng của bài viết đã bỏ bước reset | [H1], [H2] |
| Structured note-taking | agent ghi ghi chú, todo ra ngoài context rồi đọc lại khi cần | [C1], [C3] |
| Recitation | viết lại todo ở cuối context để giữ mục tiêu trong vùng model chú ý | [C3] |
| Restorable compression | bỏ nội dung dài khỏi context nhưng giữ đường dẫn hoặc key để đọc lại | [C3] |
| Subagent | việc tốn context (đọc nhiều tài liệu) giao cho agent con, chỉ nhận lại kết quả ngắn | [C1], [M1], [D1] |
| Giữ lỗi trong context | không xóa các lần thử sai; model thấy lỗi thì ít lặp lại | [C3] |

### 6.5 Compaction

Compaction là việc thay phần cũ của một cuộc hội thoại bằng một bản tóm tắt khi context sắp đầy, để cuộc hội thoại tiếp tục được. Có ba cách làm phổ biến:

| Cách | Ai tóm tắt | Kích hoạt | Ví dụ |
|---|---|---|---|
| Compaction ở harness | Harness gửi một prompt tóm tắt cho chính model, nhận bản tóm tắt, rồi dựng context mới từ bản tóm tắt | Khi số token gần ngưỡng của harness, hoặc người dùng gõ lệnh | Lệnh `/compact` của Claude Code |
| Compaction phía server | API của provider viết bản tóm tắt và trả một block; client đặt block đó vào lịch sử thay cho phần đã tóm tắt | Theo yêu cầu của ứng dụng (compaction on demand, beta `compact-2026-09-04`), hoặc khi input chạm ngưỡng do request đặt (compaction theo ngưỡng) | Compaction của Claude API ([P4]); Anthropic khuyên dùng kiểu on demand khi có |
| Context editing | Không tóm tắt; xóa tool result hoặc thinking cũ theo luật | Ngưỡng cấu hình | Context editing của Claude API (`clear_tool_uses_20250919`, `clear_thinking_20251015`, beta header `context-management-2025-06-27`) ([P4]) |

Claude Code làm compaction theo các bước sau. Đây là quan sát từ những gì một phiên sau compaction nhận được, không đối chiếu với tài liệu chính thức:

1. Harness, không phải model, quyết định lúc compact: tự động khi lượng token gần giới hạn của context, hoặc khi người dùng gõ `/compact` (có thể kèm chỉ dẫn tóm tắt gì).
2. Model viết bản tóm tắt theo khung cố định: yêu cầu của người dùng, khái niệm kỹ thuật, file đã đọc và sửa kèm đoạn code quan trọng, lỗi và cách sửa, mọi message của người dùng, việc còn lại, việc đang làm, bước tiếp theo.
3. Context mới gồm system prompt và tool như cũ, file hướng dẫn (CLAUDE.md, memory) được nạp lại, trạng thái của environment chụp lại (ví dụ `git status`), bản tóm tắt, danh sách file đã đọc (chỉ tên, cần thì đọc lại) và vài message gần nhất giữ nguyên văn.
4. Toàn bộ hội thoại gốc vẫn được lưu thành file JSONL trên đĩa, và bản tóm tắt ghi đường dẫn tới file đó để đọc lại chi tiết khi cần.

Cách làm này có bốn điểm đáng áp dụng: bản tóm tắt có khung cố định; dữ liệu đọc lại được (file, git) không đưa vào bản tóm tắt mà để agent đọc lại; message của người dùng được giữ đầy đủ; bản hội thoại gốc không bị xóa. Ảnh hưởng của compaction tới prompt cache được trình bày ở [LLM agent API](llm-agent-api-fundamentals.md) mục 8.

### 6.6 Context là một thành phần, không phải phần phụ của prompt

Trong một harness được thiết kế đầy đủ, việc dựng context có code riêng (context builder), có ngân sách token cho từng phần, có test, và được ghi lại trong trace để biết model đã thấy gì. Khi mỗi bước tự ghép context bằng cách nối chuỗi, muốn biết một lần gọi model đã nhận nội dung gì thì phải chạy lại.

## 7. State, memory và persistence

| Loại | Phạm vi | Ví dụ | Nơi lưu |
|---|---|---|---|
| Working context | một lần gọi | messages của loop | bộ nhớ process |
| Step state | một bước | change set, todo, ghi chú làm việc | bộ nhớ, lưu khi bước xong |
| Run state | một run | bước hiện tại, số vòng đã dùng, câu trả lời review | DB, sau mỗi bước |
| Domain memory | project | artifact, item, trace link, version | DB, có luật toàn vẹn |
| Long-term memory | nhiều project, nhiều phiên | sở thích người dùng, bài học | thường là file hoặc store riêng |

LangGraph cung cấp ([L1], [L2]) checkpointer (lưu state theo `thread_id`; với durability `sync`, mỗi bước được lưu trước khi bước sau bắt đầu), `interrupt()` để chờ người (node chạy lại từ đầu khi resume), và `Store` cho memory dài hạn giữa các thread. Harness tự viết có thể dùng hoặc không dùng các cơ chế này, tùy ràng buộc về transaction (xem quyết định A3 ở [target architecture](../architecture/agent-harness/07-target-architecture.md#6-quyết-định-a3-nơi-lưu-state-của-run)).

Bài CoALA ([K1]) chia memory của một language agent thành bốn loại, theo cách gọi của khoa học nhận thức:

| Loại | Nghĩa | Ví dụ trong một harness |
|---|---|---|
| Working | Thông tin agent đang dùng trong một lần gọi | Context của lần gọi |
| Episodic | Việc đã xảy ra | Nhật ký các bước đã chạy, lịch sử hội thoại |
| Semantic | Điều đã biết về thế giới hay về project | Artifact, quyết định của người dùng, glossary |
| Procedural | Cách làm việc | Prompt, definition của workflow, code của tool |

Với hệ thống tạo artifact, domain memory chính là kết quả của hệ thống. Do đó agent nên đọc domain memory qua read tool tại thời điểm cần, thay vì đọc từ một bản sao trong run state có thể đã cũ.

## 8. Control, guardrail và human in the loop

| Loại | Ví dụ |
|---|---|
| Giới hạn tài nguyên | số bước của run, số lượt của loop, số tool call, token, chi phí, thời gian mỗi tool |
| Giới hạn vòng lặp | mỗi vòng quay lại có số lần tối đa, khai báo ở một nơi |
| Guardrail input | dữ liệu trong tag là dữ liệu, không phải lệnh (chống prompt injection từ tài liệu web) |
| Guardrail output | schema, domain rule, kiểm tra trích dẫn |
| Quyền của tool | tool đọc tự do; tool ghi chỉ ghi vào change set; tool có tác dụng ngoài có giới hạn |
| Human in the loop | review point cố định; câu hỏi làm rõ; người sửa kết quả rồi run đọc lại |
| Cancel | kiểm tra giữa các lượt và giữa các bước |

### 8.1 Prompt injection

Prompt injection là việc nội dung đưa vào context (tài liệu upload, trang web, kết quả tool) chứa chỉ dẫn khiến model làm việc ngoài ý của người dùng. Khi chỉ dẫn nằm trong dữ liệu mà agent đọc, không do người dùng gõ, OWASP gọi đó là prompt injection gián tiếp ([S2], mục LLM01). Không cách nào bảo đảm model luôn bỏ qua các chỉ dẫn này. Vì vậy Beurer-Kellner và cộng sự ([S1]) đề xuất giới hạn hậu quả: sau khi agent đã đọc nội dung không tin cậy, nội dung đó không được kích hoạt hành động có hậu quả. Bài báo đưa ra sáu pattern:

| Pattern | Cách làm | Trade-off |
|---|---|---|
| Action-Selector | Model chỉ chọn một hành động trong danh sách cố định; kết quả của hành động không quay lại model | An toàn nhất, nhưng agent không xử lý được kết quả |
| Plan-Then-Execute | Model lập plan (danh sách hành động) trước khi đọc nội dung không tin cậy; nội dung đó không thêm hay bỏ hành động | Nội dung vẫn có thể ảnh hưởng tham số của hành động |
| LLM Map-Reduce | Mỗi phần dữ liệu không tin cậy được một lần gọi riêng xử lý, trả output theo schema hẹp; bước gộp chỉ đọc output đã kiểm tra | Hợp với việc trích xuất từ nhiều tài liệu |
| Dual LLM | Một model có quyền gọi tool không bao giờ đọc dữ liệu không tin cậy; một model khác đọc dữ liệu đó và trả kết quả dưới dạng biến mà model thứ nhất chỉ tham chiếu | Phức tạp; model có quyền không hiểu nội dung |
| Code-Then-Execute | Model viết một chương trình gọi tool; luồng điều khiển cố định trước khi đọc dữ liệu (cách làm của CaMeL) | Cần sandbox để chạy code |
| Context-Minimization | Bỏ khỏi context những nội dung không còn cần cho bước sau, kể cả prompt ban đầu của người dùng | Giảm bề mặt tấn công, có thể mất thông tin |

OWASP ([S2]) liệt kê thêm ba rủi ro liên quan: output của model được hiển thị hoặc thực thi mà không lọc (LLM05), agent có quyền rộng hơn việc cần làm (LLM06) và lộ system prompt (LLM07).

## 9. Observability và tracing

### 9.1 Giới hạn của log thường

Log thường chỉ ghi các sự kiện rời rạc. Muốn hiểu hành vi của agent, người phát triển cần đọc lại **toàn bộ chuỗi**: model đã nhận context nào, trả lời gì, gọi tool nào với tham số nào, tool trả gì, output bị từ chối vì lỗi gì, lần sửa sau ra sao. Theo [E1] và [T1], đọc transcript là bước bắt buộc của quá trình eval và sửa harness.

### 9.2 Mô hình trace

Một trace là cây span. Với agent:

```
run (trace)
└── step: analyst (span)
    ├── invoke_agent analyst (span)
    │   ├── chat model (span): input messages, output, tokens, cost, latency
    │   ├── execute_tool entries_search (span): args, result, error
    │   ├── chat model (span)
    │   └── execute_tool submit (span): validation errors
    └── save step (span): items written, transaction result
```

OpenTelemetry định nghĩa semantic conventions cho GenAI ([O1]), đang ở trạng thái Development:

- span `gen_ai.client.inference` cho một lần gọi model, tên `{gen_ai.operation.name} {gen_ai.request.model}` (ví dụ `chat gpt-4`), attribute bắt buộc `gen_ai.provider.name`, cùng `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens`;
- span agent trong process `gen_ai.invoke_agent.internal`, tên `invoke_agent {gen_ai.agent.name}`; span tool `gen_ai.execute_tool`, tên `execute_tool {gen_ai.tool.name}`;
- `gen_ai.conversation.id` để nhóm các span của một cuộc hội thoại.

Langfuse, Arize Phoenix, Datadog và các công cụ khác nhận span theo chuẩn này qua OTLP ([O3], [O4]).

### 9.3 Nội dung cần ghi cho mỗi lần gọi model

| Trường | Dùng để |
|---|---|
| role, version của prompt, model id, tham số (temperature, max tokens) | biết cấu hình nào sinh ra kết quả |
| input messages (hoặc tham chiếu tới bản lưu) | đọc lại context |
| output thô, output đã parse | so sánh model nói gì với code nhận gì |
| lỗi parse, lỗi validation, các lần sửa của code | thấy chỗ prompt hoặc schema yếu |
| tool calls và tool results | hiểu chuỗi hành động |
| token (vào, ra, cache đọc, cache ghi), chi phí, độ trễ | chi phí và hiệu năng |
| run, step, lượt, lần thử | ghép thành cây |

### 9.4 Lựa chọn công cụ

| Công cụ | Cách chạy | Ưu điểm | Hạn chế |
|---|---|---|---|
| LangSmith | cloud; self-host cần gói Enterprise ([O3]) | khớp LangGraph nhất, ít code | dữ liệu ra ngoài; self-host tốn phí |
| Langfuse | cloud hoặc self-host, MIT ([O3]) | đủ tính năng trace, dataset, eval; nhận OTLP | bản self-host chạy web, worker, Postgres, ClickHouse, Redis và blob storage ([O5]) |
| Arize Phoenix | một container, SQLite hoặc Postgres; Elastic License 2.0 ([O3]) | nhẹ cho máy phát triển; OTLP | license không phải OSI; SQLite chỉ hợp cho phát triển |
| MLflow Tracing | `mlflow server`, mặc định SQLite; Apache-2.0 | một process; nhận OTLP; autolog cho LangChain và LangGraph | giao diện thiên về experiment ML |
| Opik, OpenLIT, Laminar | Docker Compose; Apache-2.0 | trace và eval cho LLM; nhận OTLP | nhiều service; so sánh chi tiết ở [tracing design](../architecture/agent-harness/05-tracing-design.md) mục 2.3 |
| Bảng trace riêng trong DB của hệ thống | code của hệ thống | không thêm server; dùng được trong ứng dụng và trong evaluation harness | phải tự làm giao diện đọc; không có sẵn công cụ phân tích |

Nhiều hệ thống dùng hai lớp: một bản ghi riêng tối thiểu trong DB (đủ cho yêu cầu sản phẩm và cho eval), cộng export OpenTelemetry sang một công cụ xem trace khi phát triển.

## 10. Evaluation

### 10.1 Thuật ngữ

Theo [E1]:

| Thuật ngữ | Nghĩa |
|---|---|
| Task | một trường hợp thử, có input và tiêu chí thành công |
| Trial | một lần chạy task; vì output của model không deterministic, mỗi task chạy nhiều trial |
| Transcript | toàn bộ những gì agent nói và làm trong một trial (chính là trace) |
| Outcome | trạng thái cuối của môi trường sau trial (với hệ thống này: các artifact đã lưu) |
| Grader | cách chấm: code, model (LLM judge theo rubric) hoặc người |

### 10.2 Nguyên tắc

- Chấm outcome là chính; đọc transcript để hiểu vì sao và để kiểm tra grader.
- Ưu tiên grader bằng code khi tiêu chí kiểm tra được bằng code (schema, độ phủ trace link, tỷ lệ trích dẫn đúng nguyên văn).
- LLM judge cần rubric rõ và cần đối chiếu với chấm của người trên một mẫu.
- Chạy nhiều trial mỗi task; so sánh phân phối, không so một lần chạy.
- Mỗi thay đổi (prompt, tool, context, model) là một biến; đổi một biến mỗi lần và chạy lại cùng tập task.
- Bộ task gồm hai loại: capability (việc khó, đo tiến bộ) và regression (việc đã làm được, phải giữ).

### 10.3 Vòng cải thiện

```
đọc trace của các run lỗi hoặc kém
  -> giả thuyết (prompt, tool, context hay model)
  -> sửa một biến
  -> chạy lại bộ task (nhiều trial)
  -> so metric với baseline
  -> giữ nếu tốt hơn và không làm hỏng regression
```

Vòng này cần tracing (bước đầu) và evaluation harness (bước giữa). Thiếu một trong hai, việc sửa prompt chỉ dựa vào cảm nhận từ vài run thử bằng tay.

## 11. Nguồn

| Mã | Nguồn |
|---|---|
| A1 | Anthropic, "Building effective agents" (2024-12-19). https://www.anthropic.com/engineering/building-effective-agents |
| T1 | Anthropic, "Writing effective tools for agents, with agents" (2025-09-11). https://www.anthropic.com/engineering/writing-tools-for-agents |
| C1 | Anthropic, "Effective context engineering for AI agents" (2025-09-29). https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents |
| C2 | Chroma, "Context Rot: How increasing input tokens impacts LLM performance" (2025-07-14). https://www.trychroma.com/research/context-rot |
| C3 | Manus, "Context Engineering for AI Agents: Lessons from Building Manus" (2025-07-18). https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus |
| H1 | Anthropic, "Effective harnesses for long-running agents" (2025-11-26). https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents |
| H2 | Anthropic, "Harness design for long-running application development" (2026-03-24). https://www.anthropic.com/engineering/harness-design-long-running-apps |
| M1 | Anthropic, "How we built our multi-agent research system" (2025-06-13). https://www.anthropic.com/engineering/multi-agent-research-system |
| M2 | Cognition, "Don't Build Multi-Agents" (2025-06-12). https://cognition.com/blog/dont-build-multi-agents |
| D1 | LangChain, Deep Agents: harness. https://docs.langchain.com/oss/python/deepagents/harness |
| E1 | Anthropic, "Demystifying evals for AI agents" (2026-01-09). https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents |
| O1 | OpenTelemetry, GenAI semantic conventions (đã chuyển khỏi opentelemetry.io; trang cũ chỉ còn thông báo chuyển). https://github.com/open-telemetry/semantic-conventions-genai |
| O3 | Langfuse, so sánh với Arize Phoenix (bài của nhà cung cấp, đọc có chọn lọc). https://langfuse.com/faq/all/best-phoenix-arize-alternatives |
| O4 | Langfuse, LangChain và LangGraph integration. https://langfuse.com/integrations/frameworks/langchain |
| O5 | Langfuse, Self-hosting. https://langfuse.com/self-hosting |
| L1 | LangGraph, Persistence. https://docs.langchain.com/oss/python/langgraph/persistence |
| L2 | LangGraph, Interrupts. https://docs.langchain.com/oss/python/langgraph/interrupts |
| P4 | Claude API docs, "Compaction overview" và "Context editing". https://platform.claude.com/docs/en/build-with-claude/compaction ; https://platform.claude.com/docs/en/build-with-claude/context-editing |
| K1 | Sumers và cộng sự, "Cognitive Architectures for Language Agents" (CoALA, 2023). https://arxiv.org/abs/2309.02427 |
| S1 | Beurer-Kellner và cộng sự, "Design Patterns for Securing LLM Agents against Prompt Injections" (2025). https://arxiv.org/abs/2506.08837 |
| S2 | OWASP, "Top 10 for LLM Applications" (2025). https://genai.owasp.org/llm-top-10/ |

Mọi khẳng định về nguồn trong tài liệu này đã được đối chiếu với trang gốc ngày 2026-12-16; kết quả và các chỗ đã sửa ở [design review](../architecture/agent-harness/21-design-review.md) mục 2. Ngày trong ngoặc là ngày đăng của bài. [O3] là bài của nhà cung cấp, chỉ dùng cho danh sách tính năng.

## 12. Checklist

- [ ] Phân biệt được phần nào của hệ thống là workflow (code quyết định) và phần nào là agent (model quyết định).
- [ ] Với mỗi role, nhóm biết rõ loop kết thúc thế nào, lỗi tool và lỗi parse được trả về model ra sao, và giới hạn là gì.
- [ ] Tool có tên theo nhóm, mô tả như viết cho người mới, output ngắn có phân trang, lỗi có hướng dẫn.
- [ ] Có write tool dạng staged và verify tool, để model tự sửa thay vì code âm thầm sửa.
- [ ] Context đặt phần cố định trước, phần thay đổi sau; có ngân sách token và cache breakpoint.
- [ ] Dữ liệu lớn lấy theo nhu cầu qua read tool; việc dài có compaction hoặc handoff.
- [ ] Nội dung không tin cậy không kích hoạt được hành động có hậu quả.
- [ ] Mỗi lần gọi model và mỗi tool call được ghi lại đủ để đọc lại không cần chạy lại.
- [ ] Có bộ task, grader và baseline; mỗi thay đổi được đo trên nhiều trial.
