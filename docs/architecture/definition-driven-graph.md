# Thiết kế: definition là nguồn duy nhất của graph

Trạng thái: đã thực hiện cả năm bước của mục 4 (xem mục 7 về những điểm khác với thiết kế). Viết ngày 2026-12-06, cập nhật ngày 2026-12-18 cho khớp với [target architecture](agent-harness/07-target-architecture.md) và [target design](target-design.md). Đây là thiết kế chi tiết của giai đoạn 7 (G24) trong [migration plan](agent-harness/08-migration-plan.md).

Nội dung dựa trên việc đọc code ở branch `feat/epic-kind` (commit `0fc99a9ca`), branch có `definition.v3.json`; main hiện chỉ có v1 và v2, nên số node, số edge và các vòng ở mục 1 và mục 3 cần đo lại trên main khi thực hiện. Thiết kế chưa chạy thử và chưa đo.

## 1. Hiện trạng

Thứ tự các step của workflow `requirements_engineering` được khai báo ở hai nơi, và code là nơi quyết định thứ tự thực tế.

| Việc | Nơi quyết định hiện nay |
|---|---|
| Node và edge nào tồn tại | `graph.py` gọi `add_node`, `add_edge` và `add_conditional_edges`. `definition.v3.json` liệt kê lại 22 node và 36 edge, và `test_get_graph_topology_matches_definition` buộc hai bên khớp |
| Điều kiện chọn edge | 15 hàm trong `routing.py`. Trong JSON, `label` của edge chỉ là chữ hiển thị, và `option` chỉ có ở các edge đi ra từ review point |
| Node kế tiếp sau khi người dùng trả lời một review point | `routing.next_after_checkpoint` (từ điển `CHECKPOINT_ROUTES`), do `executor.py` gọi khi tiếp tục run. Đây là đường chọn thứ hai, nằm cạnh các edge của LangGraph |
| Node đầu của một lần chạy | `route_start`: dùng `state["start_at"]`, mặc định `intent_router`. Khóa `entry` của JSON có ba giá trị đều là `intent_router`; tìm trong backend không thấy chỗ nào đọc nó |
| Giới hạn số vòng | Validator node (`nodes.py`, khoảng dòng 2950 đến 3100) kiểm tra `iteration_count + 1 >= max_iterations` rồi kết thúc run với kết quả thành công. Vòng `analyst -> rework_elicitation -> interviewer` không có giới hạn riêng; chỉ `max_steps` (mặc định 80) chặn nó, và khi chạm mức đó run bị đánh dấu lỗi (`executor.py`, khoảng dòng 726) |

Hệ quả:

- Đổi thứ tự step phải sửa `graph.py`, `routing.py` và JSON cùng lúc, rồi build lại.
- Trang web và các check đọc JSON, còn run chạy theo code, nên hai bên có thể lệch nhau cho đến khi test chạy.
- Hai vòng lặp tự động có cách chặn khác nhau về bản chất: một vòng kết thúc run bình thường, vòng kia làm run lỗi.

## 2. Mục tiêu và ngoài phạm vi

Mục tiêu:

1. Definition là nguồn duy nhất của node, edge, điều kiện và giới hạn vòng; engine dựng graph và chọn node kế tiếp từ definition.
2. Mọi vòng lặp tự động có giới hạn khai báo trong definition, đọc được ở một chỗ.
3. Đổi thứ tự các step có sẵn, đổi một giới hạn hoặc thêm một edge giữa các node có sẵn là sửa JSON và thêm một version, không sửa code của engine.

Ngoài phạm vi:

- Thêm agent role, node, kind của artifact hoặc điều kiện mới: vẫn là thay đổi code.
- Nội dung các node (prompt, logic của agent): giữ nguyên. Việc tách `nodes.py` ([target design](target-design.md) mục 7.1) chỉ chạm thiết kế này ở bảng đăng ký hàm node (mục 3.5).
- Đọc definition từ ngoài build: không thuộc thiết kế này. File tiếp tục được nạp bởi một hàm trong `definition.py`.
- Workflow `assistance`: không có graph (một agent duy nhất), giữ nguyên.
- Thay LangGraph bằng engine tự viết: không. `GraphWalker` dùng API hiện có của LangGraph.

## 3. Thiết kế

### 3.1 Dữ liệu mới của edge

Mỗi edge có thêm hai trường. Cả hai là tùy chọn trong `definition.schema.json` để các file hiện có vẫn hợp lệ, và là bắt buộc với version mà engine chạy (kiểm tra ở mục 3.6).

- `condition`: tên một điều kiện trong danh mục (mục 3.2), hoặc `null` với edge luôn được đi.
- `limit`: `null` hoặc `{ "kind": ..., "parameter": ... }` (mục 3.4).

Ví dụ hai edge đi ra từ `validator`:

```json
{ "source": "validator", "target": "requirement_engineer", "label": "fail",
  "conditional": true, "option": null,
  "condition": "validator_failed",
  "limit": { "kind": "returns", "parameter": "max_iterations" } },
{ "source": "validator", "target": "__end__", "label": "pass",
  "conditional": true, "option": null,
  "condition": "otherwise", "limit": null }
```

Các trường hiện có (`label`, `conditional`, `option`) giữ nguyên nghĩa; `conditional` bằng true khi `condition` khác `null`.

Theo `docs/workflow/README.md` mục 6, trong giai đoạn phát triển, một thay đổi được sửa thẳng vào version hiện tại khi các run đã lưu vẫn hiển thị được với version đó. Hai trường mới chỉ thêm dữ liệu cho edge và giữ nguyên topology, nên được thêm vào version hiện tại (quyết định D-4).

### 3.2 Danh mục điều kiện

Mỗi điều kiện là một hàm thuần `(state, edge) -> bool`, không đọc store và không gọi model, giống quy tắc hiện nay của `routing.py`. Danh mục gồm bảy tên; `option` và `otherwise` do engine định nghĩa, năm tên còn lại là điều kiện của domain.

| Tên | Đúng khi | Thay cho |
|---|---|---|
| `option` | Lựa chọn mới nhất của review ở node nguồn bằng `option` của edge | Các nhánh theo `_latest_outcome` trong `route_after_personas`, `route_after_analysis`, `route_after_spec` |
| `first_run` | `state["first_run"]` đúng: run đầu tiên của project, chưa qua `intent_router` | `state["start_at"]` của các run sau ở version 1 |
| `routed_to` | `state["routed_target"]` bằng đích của edge | `route_after_intent_router` |
| `questions_waiting` | Node nguồn còn câu hỏi chờ trong `review_briefs` | `route_after_planner` |
| `interviews_complete` | `orchestrator.interviews_complete(state)` | `route_after_interviewer` |
| `analyst_needs_interviews` | `response_analyst_status == "needs_interviews"` | `route_after_analyst` |
| `validator_failed` | `response_validator_status == "fail"` | `route_after_validator` |
| `otherwise` | Luôn đúng | Nhánh mặc định của từng hàm |

Các hàm `route_after_ask_*`, `route_after_plan` và `route_after_ask_message` chỉ có một đích, nên trở thành edge không điều kiện.

### 3.3 Luật chọn edge

Engine chọn node kế tiếp của node `n` như sau.

1. Nếu `status` của state là `failed` hoặc `interrupted`, đi tới `__end__`. Luật này thay cho đoạn `route_error` lặp ở đầu mọi hàm routing.
2. Duyệt các edge đi ra từ `n` theo thứ tự trong file. Bỏ qua edge có `limit` kiểu `returns` đã dùng đủ số lần. Lấy edge đầu tiên có điều kiện đúng; edge có `condition` là `null` luôn đúng.
3. Số lần một edge đã được dùng tính từ trường lịch sử `trail` của state (mục 3.4), nên hàm chọn edge vẫn là hàm thuần của state.

Kiểm tra ở mục 3.6 bảo đảm luôn có một edge đúng: node có hơn một edge đi ra phải kết thúc bằng edge `otherwise`, trừ review point, vì ở review point mỗi option có đúng một edge. Quan hệ một-một này đã đúng trong v3 cho cả ba review point (`checkpoint_personas`, `checkpoint_analysis`, `checkpoint_spec`).

Đường tiếp tục sau review dùng cùng hàm: `executor.py` (trong target là `RunExecution`) gọi `next_node(definition, node, state)` thay cho `routing.next_after_checkpoint`. Node đầu của một run là đích của edge đi ra từ `__start__`: ở version 2 luôn là `intent_router`; ở version 1 là `planner` khi điều kiện `first_run` đúng, nếu không là `intent_router`. Retry không chọn node đầu: run mới bắt đầu từ bản sao checkpoint trước bước được retry, ghi như thể node đứng trước bước đó vừa chạy, nên graph đi tiếp đúng bước đó. Khóa `entry` không được đọc ở đâu, nên có thể giữ nguyên hoặc bỏ ở version sau.

Bảng edge sau khi thêm hai trường (thứ tự trong file là thứ tự duyệt):

| Node nguồn | Edge theo thứ tự | Ghi chú |
|---|---|---|
| `intent_router` | `ask_message`, `planner`, `interviewer`, `requirement_engineer`, `backlog_manager`: `routed_to`; `analyst`: `otherwise` | Giữ hành vi hiện nay: đích lạ đi tới `analyst` |
| `planner` | `checkpoint_plan`: `questions_waiting`; `corpus_builder`: `otherwise` | |
| `interviewer` | `analyst`: `interviews_complete`; `persona_agent`: `otherwise` | |
| `analyst` | `rework_elicitation`: `analyst_needs_interviews`; `ask_analysis`: `otherwise` | |
| `validator` | `requirement_engineer`: `validator_failed`; `__end__`: `otherwise` | |
| `checkpoint_personas`, `checkpoint_analysis`, `checkpoint_spec` | Mỗi option một edge: `option` | Edge đi theo option `other` tới `intent_router` |
| Các node còn lại | Một edge, `condition` là `null` | `corpus_builder`, `stakeholder_miner`, `persona_generator`, `persona_agent`, `rework_elicitation`, `requirement_engineer`, `backlog_manager`, `ask_*`, `checkpoint_plan`, `ask_message` |

### 3.4 Giới hạn của edge và bộ đếm

`limit.kind` có ba giá trị.

| kind | Nghĩa | Ai thực thi |
|---|---|---|
| `returns` | Edge được đi tối đa N lần trong một run, N là giá trị của `parameter` trong cấu hình run. Hết N lần, engine bỏ qua edge và chuyển sang edge kế tiếp trong danh sách | Engine |
| `node` | Logic của node bảo đảm vòng kết thúc, theo `parameter` | Node; engine chỉ ghi nhận |
| `user` | Edge khiến run chờ câu trả lời của người dùng | Người dùng |

Quy tắc kiểm tra: mọi vòng của graph phải chứa ít nhất một edge có `limit`, hoặc một edge chỉ được đi theo option không mặc định của một review (chỉ người dùng chọn được). Trong v3 có năm vòng không chứa option không mặc định nào (tính trên JSON bằng script, chưa đưa vào test):

| Vòng | Edge mang `limit` | kind | parameter |
|---|---|---|---|
| `validator -> requirement_engineer -> ask_spec -> checkpoint_spec -> backlog_manager -> validator` | `validator -> requirement_engineer` | `returns` | `max_iterations` |
| `analyst -> rework_elicitation -> interviewer -> analyst` | `analyst -> rework_elicitation` | `returns` | tham số mới (D-2) |
| `interviewer -> persona_agent -> interviewer` | `persona_agent -> interviewer` | `node` | `max_turns` |
| `planner -> checkpoint_plan -> planner` | `planner -> checkpoint_plan` | `user` | không có |
| `intent_router -> ask_message -> intent_router` | `intent_router -> ask_message` | `user` | không có |

**Bộ đếm.** Hàm routing của LangGraph chỉ trả về node kế tiếp và không ghi được vào state, nên bộ đếm không tăng được ngay trong hàm chọn edge. Cách làm là thêm vào `REState` một trường `trail: Annotated[list[str], operator.add]`, cùng dạng với `checkpoint_outcomes` hiện có. `GraphWalker` bọc mỗi hàm node để cập nhật thêm `{"trail": [id của node]}`. Số lần edge `a -> b` đã được dùng bằng số cặp `a, b` đứng liền nhau trong `trail`. Mỗi lần node `a` kết thúc, `a` đã nằm trong `trail`, nên cặp được đếm đúng ngay khi hàm chọn edge chạy.

Khi edge `returns` hết lượt, engine chuyển sang edge kế tiếp:

- `validator`: run kết thúc như guard hiện nay, các vấn đề còn lại nằm trong báo cáo của validator.
- `analyst`: phân tích được đưa tới review với các conflict còn mở vẫn được liệt kê. Đây là hành vi mới (D-2).

`trail` dài tối đa bằng số lần node chạy, bị chặn bởi `max_steps` (mặc định 80). Mỗi run bắt đầu với `trail` rỗng, giống `iteration_count`; trạng thái tiếp tục sau review mang `trail` theo state đã lưu.

`iteration_count` giữ nguyên vai trò nhãn đánh số lượt (các chỗ đọc ở `nodes.py` và `executor.py`, và cột của bảng `runs`). Nhánh guard trong validator node (`elif iteration >= cfg.parameters.max_iterations`) bị bỏ, vì engine thực thi giới hạn.

### 3.5 Dựng graph và bảng đăng ký node

`GraphWalker`, implementation của `WorkflowWalker` trong Execution và là nơi duy nhất import LangGraph, dựng `StateGraph` từ definition và `registry`, thay `build_re_graph`:

- `add_node(id, hàm)` cho mọi node trừ `__start__` và `__end__`. Hàm được bọc để ghi `trail`.
- Edge không điều kiện: `add_edge`.
- Với mỗi node nguồn có edge có điều kiện: `add_conditional_edges(nguồn, router, [các đích])`, trong đó `router` gọi `next_node` theo luật mục 3.3.
- `registry` là một từ điển `id -> hàm node`. Node của review point tiếp tục được sinh bởi `make_checkpoint` từ dữ liệu của node trong definition, `rework_elicitation` và các agent node đăng ký theo id. Khi `nodes.py` được tách file, `registry` là chỗ duy nhất liệt kê tên hàm.

Vị trí của code mới: `next_node`, danh mục điều kiện và kiểm tra lúc nạp thuộc Workflow, là hàm thuần và không import LangGraph; `GraphWalker` thuộc `infrastructure` của Execution. Trước khi có cấu trúc module, `next_node` và kiểm tra lúc nạp nằm trong `modules/workflow/definition/`, danh mục điều kiện trong `modules/workflow/requirements_graph/routing.py`, và phần dựng graph nằm trong `graph.py`, file mà contract import còn cho phép import LangGraph tới khi `GraphWalker` thay nó.

### 3.6 Kiểm tra lúc nạp

Các kiểm tra sau chạy trong test cho version mà engine chạy, và có thể gọi thêm khi khởi động:

1. File hợp lệ theo `definition.schema.json`, và mọi edge có `condition` và `limit` (có thể là `null`).
2. Mọi node (trừ `__start__`, `__end__`) có trong `registry` hoặc là node của review point; mọi hàm của `registry` thuộc một node nào đó.
3. Hai đầu của mọi edge là node của definition; `option` của edge là option của review point nguồn; option của mỗi review point ứng với đúng một edge.
4. Mọi `condition` có trong danh mục; `option` chỉ dùng ở edge đi ra từ review point.
5. Node có hơn một edge đi ra (trừ review point) kết thúc bằng edge `otherwise`.
6. Edge `returns` không phải edge cuối của node nguồn, và `parameter` của nó có trong `run_parameters_schema`.
7. Mọi vòng thỏa quy tắc mục 3.4.
8. Mọi node đi được tới từ node đầu và đi được tới `__end__`.

### 3.7 Kiểm thử

- Test topology hiện có (`test_get_graph_topology_matches_definition`) đổi chiều: kiểm tra graph dựng ra khớp với definition, không còn kiểm tra JSON khớp với code.
- Test bảng theo từng node nguồn: một state giả cho mỗi điều kiện, kết quả mong đợi là đích của edge. Thay cho các test của 15 hàm routing.
- Test giới hạn: validator báo `fail` liên tục thì run quay lại đúng số lần của tham số rồi kết thúc; vòng `analyst -> rework_elicitation` dừng đúng số lần (hành vi mới).
- Test tương đương trong giai đoạn chuyển: cho cùng các state giả, `next_node` trả về cùng đích với hàm routing cũ. Xóa cùng với `routing.py` ở bước 5.
- `test_schema_parity.py` (so byte file của package với bản trong `docs/workflow/`) giữ nguyên.

### 3.8 Tài liệu và nơi khác cần cập nhật

- `docs/workflow/README.md` mục 2 (hai trường mới của edge) và mục 5: bảng "Source in the code" ghi `nodes` và `edges` đọc từ compiled graph; sau thay đổi, graph được dựng từ definition.
- `docs/DATA_SHAPE.md`, đoạn "workflow definition": câu "kept in code next to the workflow graph" đổi thành mô tả file JSON trong package.
- `definition.schema.json` (bản trong `docs/workflow/` và bản trong package), qua `scripts/sync_from_docs.py`.
- Frontend: `shared/lib/graph/` có dùng `edges` (chưa kiểm tra nguồn dữ liệu của nó). Hai trường mới chỉ được thêm vào, nên cần kiểm tra xem client có validate chặt schema của edge hay không.
- Tham số `max_iterations` đổi nghĩa nếu chọn D-1: sửa mô tả trong schema và trong `DATA_SHAPE.md`.

## 4. Thứ tự thực hiện

Mỗi bước là một PR có thể review riêng và không làm hỏng hành vi của bước trước.

1. Schema và definition hiện tại: thêm `condition` và `limit` cho 36 edge, chưa đổi engine. Test kiểm tra lúc nạp (mục 3.6) chạy trên definition này.
2. `next_node`, danh mục điều kiện, `trail` và phần dựng graph trong `graph.py`. Test tương đương giữa `next_node` và hàm routing cũ. Chưa thay `build_re_graph`.
3. Chuyển `build_re_graph` sang phần dựng graph mới; chuyển `executor.py` (`route_start`, `next_after_checkpoint`) sang `next_node`. Hành vi giữ nguyên. Phần dựng graph trở thành `GraphWalker` khi có module Execution.
4. Giới hạn: engine thực thi `limit`, bỏ nhánh guard trong validator node, thêm giới hạn cho vòng `analyst -> rework_elicitation` (hành vi mới, cần D-2).
5. Xóa `routing.py`, `CHECKPOINT_ROUTES`, test tương đương và test topology cũ; cập nhật tài liệu mục 3.8.

## 5. Điểm cần quyết định

- **D-1. Nghĩa của `max_iterations`.** Đã chốt: giữ nghĩa cũ, tham số là số lần validator kiểm tra tối đa trong một run (mặc định 2, tức một lần quay lại). Mô tả của schema được sửa cho khớp. Giới hạn kiểu `runs` của edge `validator -> requirement_engineer` đếm số lần node nguồn đã chạy.
- **D-2. Giới hạn cho vòng `analyst -> rework_elicitation`.** Đã chốt: tham số `max_reinterviews` (0 đến 5, mặc định 2), tính trong một run; hết lượt thì phân tích được đưa tới review cùng các conflict còn mở. Giới hạn kiểu `uses` của edge `analyst -> rework_elicitation` đếm số lần edge đã được đi. Người dùng chạy lại là một run mới, bộ đếm bắt đầu từ 0.
- **D-3. Trạng thái cuối của run.** Đã chốt: khi walk kết thúc bình thường, `finish` của `WalkExecution` đặt stage của run là `done` rồi đánh dấu run thành công; validator node chỉ đặt `done` khi kết quả là pass.
- **D-4. Version mới hay sửa version hiện tại.** Đã chốt: sửa version hiện tại trong giai đoạn phát triển, theo `docs/workflow/README.md` mục 6.
- **D-5. Phạm vi của quy tắc vòng.** Quy tắc mục 3.4 kiểm tra từng vòng. Câu trong report ("mọi edge quay lại một step trước đó có giới hạn") chặt hơn; xem mục 6.

## 6. Phần report tương ứng

Chương 5, mục "Definition of the Workflow as Data" và phần mô tả Step, Move, Workflow Definition:

- Report đã nói run execution đi theo definition và mỗi move có `condition` và `limit`. Thiết kế này đưa code về đúng mô tả đó.
- Report chưa nói điều kiện là một tên trong danh sách cố định. Đề xuất sửa câu "a definition only arranges the roles that exist" thành "a definition only arranges the roles and the conditions that exist".
- Test mô tả trong report ("every move that returns to an earlier step has a limit") nên đổi thành kiểm tra từng vòng (D-5), vì graph có nhiều vòng và không có edge quay lại duy nhất.
- Vòng phân tích lại cuộc phỏng vấn chưa có giới hạn trong code; report (chương 3) nói mọi vòng quay lại tự động đều có giới hạn. Bước 4 đóng khoảng cách này.

## 7. Những điểm thực hiện khác với thiết kế

Các điểm sau khác với mục 3, theo thứ tự quan trọng của chúng.

1. **`option` là trường của edge, không phải một điều kiện.** Một edge được đi khi `option` của nó là `null` hoặc bằng lựa chọn của người dùng ở node nguồn, và `condition` của nó là `null` hoặc đúng. Nhờ đó edge `checkpoint_personas -> analyst` (option `approve`, condition `interviews_complete`) và `checkpoint_personas -> interviewer` (option `approve`, không condition) cùng tồn tại. Danh mục điều kiện gồm sáu tên: `first_run`, `routed_to`, `questions_waiting`, `interviews_complete`, `analyst_needs_interviews`, `validator_failed`.
2. **Không có điều kiện `otherwise`.** Edge không có `condition` luôn đúng. Trong các edge cùng node nguồn và cùng option, edge cuối không có `condition` và không có giới hạn kiểu `runs` hoặc `uses`; test `test_the_last_edge_of_each_choice_has_no_condition` kiểm tra điều này.
3. **Option mặc định.** Khi review chưa có kết quả (review bị bỏ qua và chưa ghi outcome), engine dùng option có `is_default` của node.
4. **Bốn kind của `limit`:** `runs` (bỏ qua edge khi node nguồn đã chạy đủ số lần của tham số trong run), `uses` (bỏ qua edge khi nó đã được đi đủ số lần), `node` và `user`. Hai kind đầu do engine thực thi; hai kind sau chỉ ghi nhận. Bộ đếm là trường `trail` của `REState`; một state lưu trước khi có `trail` được đọc với `trail` rỗng.
5. **`conditional` giữ nguyên nghĩa hiển thị** ("edge chỉ được đi trong một điều kiện") và không buộc phải bằng `condition != null`.
6. **Thứ tự edge trong file có nghĩa.** Edge được thử theo thứ tự, nên `interviewer -> analyst`, `checkpoint_personas -> analyst` và `validator -> requirement_engineer` đứng trước edge còn lại của cùng node, và `intent_router -> analyst` (đích mặc định khi router trả về một step lạ) đứng cuối. Thứ tự các giá trị của trường `target_node` trong schema gửi cho model đổi theo (`analyst` xuống cuối); snapshot của request đã được cập nhật.
7. **Validator.** Nhánh guard bị bỏ. Directive quay lại `requirement_engineer` chỉ được tạo khi `next_node` cho biết run thật sự quay lại, nên lần kiểm tra cuối không để lại directive mà không node nào đọc.
8. **Vị trí code.** `routing/next_node.py` (hàm thuần `next_node_in` và `next_node` của definition mới nhất) và `routing/conditions.py` (danh mục) nằm trong `modules/workflow/requirements_graph/`; blueprint (`graph_blueprint.py`) dựng node và edge từ definition, bọc mỗi hàm node để ghi `trail`, và `langgraph_graph.py` của Execution chuyển blueprint thành `StateGraph`. `routing.py`, `CHECKPOINT_ROUTES` và test tương đương đã bị xóa.
9. **Phiên bản.** Graph của một run được dựng từ definition của version mà run đã đóng băng khi bắt đầu (`blueprint_for(version)`), và `next_node`, bước bắt đầu một step, bước tiếp tục sau review và change set của run đều đọc definition của version đó. Hàm của node vẫn là hàm trong code, dùng chung cho mọi version. Version 1 được bổ sung `condition` và `limit` ở các edge, giữ nguyên hành vi định tuyến trước đây, để graph của nó chạy được bằng cùng engine; đây là ngoại lệ một lần đối với quy tắc "một version đã công bố không đổi".
