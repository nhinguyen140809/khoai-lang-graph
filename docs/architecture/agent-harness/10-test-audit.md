# Rà soát test hiện có và case từ PR #122, #123

- **Loại tài liệu:** audit.
- **Nội dung:** đối chiếu các test của backend với thiết kế, không với code: test nào kiểm tra đúng hành vi đã thiết kế, test nào giữ một kết quả sai, yêu cầu nào chưa có test, và case nào của PR #122, #123 nên lấy vào.
- **Phương pháp:** đo ở commit `dc5edbfb8` của `main` và trên branch của PR #123 (`origin/fix/re-live-run-defects`, gồm cả PR #122).
- **Liên quan:** quy ước viết test và cách đánh dấu hành vi chưa cài đặt nằm ở [test strategy](09-test-strategy.md).
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Phương pháp](#1-phương-pháp)
- [2. Tổng quan](#2-tổng-quan)
- [3. Kết quả mong đợi sai so với thiết kế](#3-kết-quả-mong-đợi-sai-so-với-thiết-kế)
- [4. Test của hàm private sẽ bị xóa](#4-test-của-hàm-private-sẽ-bị-xóa)
- [5. Yêu cầu chưa có test](#5-yêu-cầu-chưa-có-test)
- [6. Case từ PR #122 và #123](#6-case-từ-pr-122-và-123)
- [7. Mâu thuẫn giữa các nguồn thiết kế](#7-mâu-thuẫn-giữa-các-nguồn-thiết-kế)
- [8. Thứ tự áp dụng](#8-thứ-tự-áp-dụng)

---

## 1. Phương pháp

1. Liệt kê mọi hàm test bằng `ast` (tên, file, dòng, dòng đầu của docstring).
2. Với mỗi file, xác định yêu cầu mà nó kiểm tra: FR và NFR của report (chương 4), luật toàn vẹn của `DATA_SHAPE.md`, luật dữ liệu của report chương 5 (`5-system-design/data.tex`), `runtime.md`, `API.md`, các issue có mục "Intended design".
3. Đọc các test có tên hoặc docstring cho thấy một quyết định hành vi (bỏ qua, sửa, fallback, retry, chấp nhận) và so giá trị mong đợi với nguồn của bước 2.
4. Tìm yêu cầu không có test bằng cách tìm từ khóa của yêu cầu trong `backend/tests/` rồi đọc test tìm được.
5. Liệt kê case của 19 file test mới trên branch của PR #123 và phân loại theo mục 6.

Phân loại kết quả:

| Mức | Ý nghĩa | Việc cần làm |
|---|---|---|
| Đúng | Giá trị mong đợi khớp nguồn | Giữ |
| Sai | Giá trị mong đợi trái với nguồn | Giữ case, sửa giá trị, đánh dấu pending với issue |
| Thiếu ý | Giá trị đúng nhưng chưa đủ (ví dụ bỏ một link nhưng không báo) | Giữ assert cũ, thêm assert pending |
| Chuyển mức | Kiểm tra hàm private sẽ bị xóa | Giữ case, chuyển lên target component khi nó có |
| Chờ quyết định | Các nguồn mâu thuẫn nhau | Ghi ở mục 7, chưa sửa |

## 2. Tổng quan

- 453 hàm test trong 47 file `backend/tests/test_*.py`, khoảng 14.100 dòng kể cả `tests/support/`.
- Không file nào dùng `xfail`; mọi test đều mong đợi hành vi hiện tại của code. Vì vậy chưa có test nào thể hiện target behavior.
- 26 chỗ gọi hàm private của `nodes.py` (`nodes._*`), trong `test_workflow.py` (17), `test_review.py` (4), `test_new_fields.py` (2), `test_quotes.py` (2), `test_persona_knowledge.py` (1).

| Nhóm file | Số test | Mức | Đánh giá chung |
|---|---|---|---|
| `test_api_account`, `test_api_auth_me`, `test_api_authz`, `test_app` | 22 | API | Đúng; thiếu giới hạn số lần đăng nhập (mục 5) |
| `test_api_projects_threads` | 22 | API | Đúng |
| `test_api_documents` | 6 | API | Đúng với txt, md, html, json và giới hạn 20.000 ký tự (khớp `API.md` và `DATA_SHAPE.md`); thiếu PDF, DOCX (mục 5) |
| `test_api_editing` | 21 | API | Sai theo #148 (mục 3.2) |
| `test_api_items_kinds` | 36 | API | Phần lớn đúng; 2 test sửa trực tiếp thuộc mục 3.2 |
| `test_api_executor` | 22 | API | Phần lớn đúng; 1 test sửa trực tiếp (mục 3.2); thiếu giới hạn chi phí giữa run (mục 5) |
| `test_api_runs_e2e`, `test_api_sse_interrupts` | 17 | API | Đúng (retry giữ cấu hình, phát lại event theo thứ tự) |
| `test_api_exports`, `test_export_renderers` | 21 | API, unit | Đúng |
| `test_api_assistant`, `test_assistant_*`, `test_assistance_definition` | 51 | API, workflow | Đúng; thiếu luật câu hỏi ngoài phạm vi (#137) |
| `test_run_uniqueness` | 3 | store | Sai theo #142 (mục 3.3) |
| `test_rules`, `test_links`, `test_quotes`, `test_outline`, `test_traceability` | 33 | unit | Đúng; thiếu kiểm tra vòng trên đường ghi của agent (mục 3.6) |
| `test_definition`, `test_schema_*`, `test_content_models`, `test_generator_schema`, `test_face_spec`, `test_stakeholder_types` | 49 | unit | Đúng: kiểm tra dữ liệu của definition và schema |
| `test_prompts`, `test_prompt_examples` | 10 | unit | Đúng |
| `test_llm_factory`, `test_decisions`, `test_decision_wiring` | 17 | unit | Đúng với thiết kế hiện tại; `test_llm_factory` thiếu `cache_control` (#126) |
| `test_corpus_search`, `test_search_engines`, `test_search_parts` (trước là `test_research_tool`) | 18 | unit | Đúng: loop của tool có giới hạn, lỗi tool trả về cho agent |
| `test_review` | 15 | unit | Đúng; 4 chỗ gọi hàm private (mục 4) |
| `test_workflow` | 49 | workflow | 8 test sai hoặc thiếu ý (mục 3.1, 3.4, 3.5); 17 chỗ gọi hàm private |
| `test_new_fields`, `test_persona_knowledge`, `test_interviewer_output`, `test_miner_groups`, `test_message_sequence`, `test_note_stream`, `test_step_notes` | 37 | unit, workflow | Phần lớn đúng; 2 test kiểm tra hàm sửa giá trị (mục 3.5) |
| `test_migrations` | 4 | migration | Đúng |

## 3. Kết quả mong đợi sai so với thiết kế

### 3.1 Agent sửa nội dung item tại chỗ

| Test | Mong đợi hiện tại | Mong đợi đúng | Nguồn |
|---|---|---|---|
| `test_workflow.py::test_a_draft_that_names_an_existing_item_changes_it_instead_of_copying_it` | Bản nháp mang key của item có sẵn cập nhật item đó (version mới, cùng key, `change_reason` `rework`) | Agent tạo item mới với key mới và link `supersedes` tới item cũ; item cũ thành `superseded` | Report chương 5 (`data.tex`): "an agent changes an existing entry only in its lifecycle fields, so that any other change is a new entry that supersedes the old one"; `DATA_SHAPE.md` mục "Rework keeps the artifact and replaces items" |
| `test_workflow.py::test_a_draft_with_the_title_of_an_item_changes_that_item` | Bản nháp trùng title cập nhật item đó | Như trên. Bản nháp có nội dung giống hệt item cũ thì không tạo gì (không phải thay đổi) | Như trên |

Ngoại lệ đúng thiết kế: trường lifecycle (`status`, `resolution`, `disposition`, `validation_status`, `delivery_status`, `interview_status`, `review_status`) được agent cập nhật tại chỗ. Test `test_the_requirement_that_answers_an_open_question_closes_it` kiểm tra việc đóng một câu hỏi, là trường lifecycle, nên đúng.

Lỗi "REQ-003 is at version 4, not 3" mà PR #122 sửa (mục 6) là hệ quả của việc cập nhật tại chỗ này: hai lần ghi vào cùng item trong một bước.

### 3.2 Sửa trực tiếp entry và trace link

Issue #148: kết quả của project chỉ đổi qua input của người dùng (quyết định review, message, comment), để mỗi version nối với input gây ra nó. Yêu cầu sửa trực tiếp entry và trace link tại review đã bị bỏ khỏi thiết kế.

| Test | Mong đợi hiện tại | Mong đợi đúng |
|---|---|---|
| `test_api_editing.py`: 14 test sửa artifact, tạo, sửa, sắp xếp, dời, xóa item, tạo và xóa link tại review | Thay đổi được chấp nhận khi review cho phép | Route từ chối thay đổi với lý do (hoặc route bị xóa). Case giữ lại dưới dạng: cùng thay đổi đó gửi bằng lời tại review hoặc message, và version tạo ra nối với input đó |
| `test_api_editing.py`: 4 test về quyền sửa (`a_document_is_refused_when_no_review_waits`, `a_review_that_takes_no_edits_refuses`, `only_the_artifacts_that_a_review_lists_take_changes`, `a_run_that_is_not_waiting_does_not_take_changes`) | Từ chối theo trạng thái review | Từ chối trong mọi trạng thái; bốn case gộp thành một bảng case của việc từ chối |
| `test_api_editing.py`: 3 test khôi phục (`a_deleted_item_comes_back_with_a_restore`, `an_item_goes_back_to_what_an_earlier_version_said`, `an_artifact_goes_back_to_an_earlier_version_with_its_items`) | Khôi phục được tại review | Đúng một phần: FR `history` cho khôi phục "while no step is running in the project", không chỉ tại review (#141). Case giữ; thêm case khôi phục khi không có run và case bị từ chối khi một step đang chạy |
| `test_api_items_kinds.py::test_patch_item_and_version_conflict`, `test_a_user_edit_is_a_revision_credited_to_the_user` | PATCH item thành công, version mới ghi người dùng | Phần version conflict đúng (NFR `stale-change`) và áp dụng cho khôi phục và ghi của agent; phần PATCH thuộc #148 |
| `test_api_executor.py::test_a_user_edits_while_the_run_waits_and_the_run_goes_on_with_the_edit` | Run đi tiếp với bản sửa tay | Run đi tiếp với thay đổi mà người dùng yêu cầu bằng lời tại review; bước sau đọc dữ liệu mới (#139) |

`DATA_SHAPE.md` mục "The user edits in place" vẫn mô tả việc sửa tay; mục này lệch với #148 (mục 7).

### 3.3 Một run chưa xong cho mỗi project

| Test | Mong đợi hiện tại | Mong đợi đúng | Nguồn |
|---|---|---|---|
| `test_run_uniqueness.py::test_a_second_unfinished_run_of_a_workflow_in_a_thread_is_refused` | Unique index trên `(thread_id, workflow_name)` | Giữ case; thêm case hai thread của cùng project: run thứ hai bị từ chối | FR `single-run`, #142 |
| `test_run_uniqueness.py::test_runs_that_ended_and_runs_of_other_workflows_do_not_count` | Hàm `_run` gán `project_id` ngẫu nhiên cho mỗi run, nên mọi case thuộc các project khác nhau | Case "run khác thread đang chạy" phải dùng cùng project và mong đợi bị từ chối; run của workflow `assistance` vẫn không tính | #142: "An answer of the assistant is not refused" |

### 3.4 Fallback của bước research

`test_workflow.py::test_research_gates_fail_the_run_at_the_lying_node` có chú thích: "A drifted quote is salvaged from the document and an empty selection falls back to the top search hits, so neither fails a run any more". Hai case đã bị xóa khỏi test này ở commit `abadcc785` (PR #85):

| Case đã xóa | Mong đợi lúc đó | Mong đợi đúng | Nguồn |
|---|---|---|---|
| `DriftingQuotesData`: mọi quote của miner bị thêm chữ | Persona generator báo key không tồn tại | Không observation nào được lưu; run dừng và nói thiếu stakeholder statement | FR `verbatim`, FR `no-documents`, #129 |
| `EmptyCorpusData`: corpus builder không chọn tài liệu nào | Run thất bại với "research found no source document" | Như cũ: run dừng và nêu lý do; không lấy hit đầu thay thế | FR `no-documents`, #129 |

Hai case được đưa lại vào bảng case của test này, pending với #129.

### 3.5 Code sửa output của model

| Test | Mong đợi hiện tại | Mong đợi đúng | Nguồn |
|---|---|---|---|
| `test_workflow.py::test_invoke_retries_a_degenerate_generation` | Output hỏng được gọi lại từ đầu, không báo lỗi cho model | Lần gọi lại gửi kèm lỗi parse cho model; mỗi lần thử là một span có lỗi | `07-target-architecture.md` A4, `08-migration-plan.md` giai đoạn 3 |
| `test_new_fields.py::test_the_result_of_a_check_that_is_not_in_the_list_reads_as_the_closest_one` | `"no idea at all"` đọc thành `partly` | Giá trị ngoài danh sách không được coi là đạt một phần: lỗi trả về model kèm danh sách giá trị hợp lệ; nếu vẫn sai, check tính là không đạt | FR `check`; `03-tools-design.md` (lỗi kèm hướng dẫn); PR #122 `test_a_check_the_model_leaves_out_is_failed_and_the_report_does_not_pass` |
| `test_new_fields.py::test_a_kind_of_source_in_other_words_is_read_as_the_kind_of_the_list` | `"blog"` thành `other`, `"Forum post"` thành `forum_thread` | Chuyển mức: case trở thành case của validate giá trị đóng, giá trị ngoài danh sách bị từ chối với thông báo liệt kê giá trị hợp lệ | `03-tools-design.md` mục change set |
| `test_workflow.py::test_a_quote_that_does_not_hold_keeps_the_link_without_it` | Quote sai bị bỏ, link giữ | Thiếu ý: link giữ không quote là đúng khi quote không bắt buộc; thêm: việc bỏ quote được ghi vào note của step và trace | `DATA_SHAPE.md` bảng link type; NFR `call-records` |
| `test_workflow.py::test_a_link_to_an_unknown_key_is_left_out`, `test_a_link_of_an_item_to_itself_is_left_out`, `test_an_item_that_names_itself_as_replaced_stays` | Link không hợp lệ bị bỏ im lặng | Thiếu ý: không lưu là đúng (NFR `entry-structure`); thêm: model nhận lỗi (theo A2), hoặc ít nhất lỗi được ghi vào note của step | `03-tools-design.md`, PR #122 dạng "is left out and said" |

### 3.6 Vòng của link trên đường ghi của agent

Luật "No cycle" của `DATA_SHAPE.md` và NFR `no-cycles` áp dụng cho mọi đường ghi. `features/artifacts/editing.py` kiểm tra vòng cho thao tác sửa tay, nhưng `SqlArtifactSink.add_link` (đường ghi của agent) chỉ gọi `check_link` và `check_quote`. Test `backend/tests/test_store_links.py` (bản thử của [test strategy](09-test-strategy.md)) xác nhận rằng link thứ hai khép vòng `depends_on` hoặc `supersedes` vẫn được chấp nhận. Hai case của test này đang pending.

## 4. Test của hàm private sẽ bị xóa

| Hàm | Test | Target component giữ case | Giai đoạn |
|---|---|---|---|
| `nodes.write_or_update` | 4 test bản nháp ở `test_workflow.py` | `ChangeSet` (`change_create`, `change_supersede`) | 6 |
| `nodes._link_each`, `nodes._add_link`, `nodes._supersede_each` | 4 test link ở `test_workflow.py` | `ChangeSet.add_link`, `ChangeSet.supersede` | 6 |
| `nodes._invoke` | `test_invoke_retries_a_degenerate_generation` | `TransientRetryDecorator` và loop của role | 3 |
| `nodes._normalized_check`, `kind_of_source` | 2 test ở `test_new_fields.py` | validate của change set | 6 |
| Hàm của review trong `nodes.py` | 4 chỗ ở `test_review.py` | `ReviewRole` (`execution-classes.md` mục 2) | 6 |
| Hàm quote | 2 chỗ ở `test_quotes.py` | `domain/rules.py` đã có `check_quote`; chuyển test sang đó ngay | 0 |

## 5. Yêu cầu chưa có test

Tìm bằng từ khóa trong `backend/tests/` rồi đọc test tìm được. "Không" nghĩa là không tìm thấy test nào kiểm tra hành vi đó.

| Yêu cầu | Có test | Case cần thêm | Issue |
|---|---|---|---|
| FR `upload` | Một phần | Upload PDF và DOCX trả text; file 10 MB được nhận, lớn hơn bị từ chối với giới hạn mặc định | #149 |
| FR `no-documents` | Không (đã xóa, mục 3.4) | Không có upload và search không có kết quả: run dừng và nêu lý do | #129 |
| FR `verbatim` | Có (`test_quotes`, `test_workflow`) | Không lưu observation khi quote không khớp (thay cho fallback) | #129 |
| FR `interviews` | Không | Mỗi persona được phỏng vấn riêng: transcript của persona A không chứa lời của persona B | |
| FR `reinterview` | Không | Chỉ persona được chỉ thị nêu tên được phỏng vấn lại; ambiguity mở cũng kích hoạt; số vòng có giới hạn | #130 |
| FR `check` | Một phần | Validator kiểm tra đủ đặc tính ISO/IEC/IEEE 29148 cho requirement và INVEST cho user story | #127 |
| FR `persona-assumptions` | Không | Chi tiết của persona không có statement hỗ trợ được đánh dấu là assumption | #125 |
| FR `request-origin` | Không | Requirement do người dùng yêu cầu được ghi là requested | #134 |
| FR `messages`, `message-status` | Một phần | Message gửi trong lúc run chạy được áp dụng sau bước hiện tại; chỉ thị cũ không được dùng thay cho chỉ thị mới hơn | #136 |
| FR `single-run` | Sai (mục 3.3) | Hai thread của một project | #142 |
| FR `history`, `restore-review` | Một phần (mục 3.2) | Khôi phục khi không có run; review sau khôi phục | #141 |
| FR `input-links`, `input-versions` | Không | Mỗi version nối với input của người dùng gây ra nó | #124, #140 |
| FR `comment-*` (11 yêu cầu) | Không | Chưa cài đặt | #132, #133 |
| FR `invite`, `remove-member`, `viewer-rights` | Không | Chưa cài đặt | #145 |
| FR `provider-keys`, `key-delete`, NFR `keys` | Không | Chưa cài đặt | #146 |
| FR `notify` | Không | Chưa cài đặt | #147 |
| FR `ask`, `off-topic`, `domain-questions` | Một phần | Câu hỏi ngoài phạm vi; câu hỏi về domain trả lời chỉ từ artifact | #137 |
| NFR `bounded-run` | Một phần (`max_steps=2`) | Giới hạn mặc định 80 bước; mỗi đường quay lại tự động có giới hạn | #130 |
| NFR `cost-limit` | Một phần (budget 0 từ chối run mới) | Run chạm cost limit giữa chừng không gọi provider thêm lần nào | |
| NFR `resume` | Một phần | Retry không gọi provider cho bước đã xong (đếm lời gọi của fake model) | |
| NFR `restart` | Không | Run chờ review còn sau khi restart; run mất giữa bước chạy lại từ state đã lưu | #143 |
| NFR `login-rate` | Không | Lần thứ 21 trong một phút từ một địa chỉ, gộp register và login, bị từ chối | |
| NFR `no-cycles` | Một phần (chỉ sửa tay) | Đường ghi của agent (bản thử `test_store_links.py`) | |
| NFR `call-records` | Không | Sau run, mỗi lần gọi model có input, output, model, token, cost, thời gian | giai đoạn 1 |
| NFR `old-runs` | Có (`test_workflow_definition_immutable_when_version_given`) | | |

## 6. Case từ PR #122 và #123

PR #123 nằm trên PR #122. Hai PR thêm 19 file test với 243 case. Các case này viết từ lỗi thấy trong run thật (docstring có ghi "Run Q6", "Run Q11", "A real run ..."), nên có giá trị làm case cho target behavior, kể cả khi code của PR không được merge. Tuy vậy, một case viết từ lỗi thật vẫn có thể khóa cách sửa riêng của PR (một guard, một lần gọi model thêm, một chính sách); các case đó nằm ở nhóm "Sửa" hoặc "Không lấy" của mục 6.1, không lấy nguyên. Số case đo trên head của PR #123 trước ngày 2026-12-11; hai PR đã merge `main` sau đó và chưa đếm lại. Phân loại theo mục 1:

| File | Số case | Phân loại | Lý do |
|---|---|---|---|
| `test_run_machinery.py` | 15 | Lấy | Mỗi case nối với một điều của `runtime.md` (D1.x, D4.x, D5.x); danh sách hành vi ở dưới bảng |
| `test_user_input_takes_effect.py` | 6 | Lấy | Đúng nội dung #136 và FR `messages`; nguyên nhân trên `main` đã xác định (`08-migration-plan.md` mục 13.3, T1 (d), (e)) |
| `test_request_ledger.py`, `test_step_requests.py` | 21 | Lấy, sau khi sửa theo mục 7 | FR `messages`, `message-status`, `request-existing`, `request-keep`; một số case dựa vào sửa tay |
| `test_trace_bookkeeping.py` | 8 | Lấy | FR `record-links`: link theo item thay thế, latent need không có lời nào |
| `test_reinterview.py` | 4 | Lấy | FR `reinterview`, #130 |
| `test_validation_rules.py` | 24 | Lấy phần lớn | FR `check`, `revision`, #127: checklist cố định, check của code, issue chưa giải quyết được mang sang vòng sau |
| `test_runaway_reply.py` | 5 | Lấy, đặt ở model gateway | Robustness của lời gọi model; giai đoạn 3 |
| `test_backlog_epics.py` | 11 | Lấy phần lớn | FR `backlog` yêu cầu epic và user story; cơ chế `parent_item_id` là lựa chọn của PR, chưa so với một loại link |
| `test_questions_reach_the_user.py` | 12 | Chờ quyết định | Người dùng đặt kích thước research; report không có yêu cầu này |
| `test_flow_order.py`, `test_open_points.py`, `test_pass_conditions.py`, `test_review_rounds.py`, `test_user_decides.py`, `test_user_decisions_hold.py` | 118 | Lấy phần lớn, theo mục 6.1 | Mô hình đã chốt ở `11-open-points-review.md` mục 4 và 5; case theo mô hình của PR (model không chặn, so con số, nhận điểm theo title) không lấy |
| `test_user_hand.py` | 11 | Mâu thuẫn | Dựa trên sửa tay, trái #148; ý đúng "thay đổi của người dùng được giữ" chuyển thành "thay đổi do input của người dùng được giữ" |
| `test_withdrawal.py` | 7 | Mâu thuẫn | Report chương 5: "The agents never delete an entry"; rút requirement chỉ hợp lệ nếu mô hình là trường lifecycle hoặc `supersedes` |
| `test_closed_values.py` | 1 | Mâu thuẫn | Giá trị ngoài danh sách bị code bỏ; target design (A2) trả lỗi cho model |

Các case của `test_run_machinery.py` kiểm tra bảy hành vi:

- mỗi thời điểm chỉ có một interrupt;
- idempotency, kể cả việc từ chối key dùng lại với body khác;
- run đã dừng không nhận câu trả lời;
- run đang chờ vẫn còn sau restart;
- step thất bại không để lại ghi chép và link;
- agent không khép được vòng link;
- retry từ review.

### 6.1 Từng case không lấy nguyên như PR

Các file "Lấy" ở bảng trên lấy mọi case, trừ các case dưới đây. Tên case đã đối chiếu với file test của PR #123; khi lấy, chép tên và docstring từ file đó, không viết lại theo trí nhớ. "Sửa" là giữ ý của case nhưng đổi cách kiểm tra cho đúng mô hình của target design.

| File | Case | Cách xử lý | Lý do |
|---|---|---|---|
| `test_run_machinery.py` | `test_linking_an_item_again_keeps_the_links_the_user_made` | Không lấy | Người dùng không tạo link |
| `test_validation_rules.py` | `test_the_rework_of_a_failed_validation_writes_only_what_the_issues_flag`, `test_only_the_repair_a_check_sent_back_is_held_to_its_issues` | Không lấy | Khóa guard `_hold_to_the_flagged`, mà audit của chính PR (file `2026-11-29-run-machinery.md` trên branch của PR đó, D2.7) gọi là brittle guard; một rework có thể cần sửa requirement chưa bị đánh dấu để giữ nhất quán |
| `test_validation_rules.py` | `test_every_pass_judges_the_same_checks_in_the_same_order` | Chờ quyết định | Khóa checklist C01 đến C10 của PR; danh sách check chờ #127 |
| `test_validation_rules.py` | `test_a_requirement_with_no_story_is_asked_for_before_the_validation` | Sửa | Giữ ý: requirement không có story được phát hiện trước validation; bỏ cách gọi model thêm một lần, thay bằng check trả lỗi về model trong loop (A2) |
| `test_request_ledger.py` | `test_a_rework_held_to_the_issues_still_changes_what_a_request_needs` | Không lấy | Dựa vào guard `_hold_to_the_flagged` như trên |
| `test_request_ledger.py` | `test_a_claim_that_nothing_backs_leaves_the_request_open_and_the_run_says_so` | Sửa | Giữ ý của FR `message-status`: request chưa được làm vẫn mở; bỏ cơ chế "claim" của ledger trong PR |
| `test_step_requests.py` | `test_the_only_story_of_a_requirement_is_kept_and_the_user_is_told_why` | Không lấy | Chính sách riêng của PR, report không có luật này |
| `test_backlog_epics.py` | `test_an_epic_with_no_story_is_asked_for_and_the_story_joins_it_in_its_own_words` | Sửa | Giữ ý: epic rỗng được phát hiện; thay lần gọi model thêm bằng check trả lỗi về model (A2) |
| `test_backlog_epics.py` | `test_a_name_that_is_no_epic_places_nothing_and_is_said` | Sửa | Kiểm tra "bỏ rồi báo"; theo A2 tên epic không tồn tại là lỗi trả về model, cùng lý do đã loại `test_closed_values.py` |
| `test_step_requests.py` | `test_a_story_the_user_asks_to_remove_is_taken_out_and_stays_out` | Sửa | Story bị lấy ra bằng trường lifecycle hoặc `supersedes` (M3), không bằng xóa |
| `test_step_requests.py` | `test_a_plan_made_again_rewrites_the_documents_of_the_first_research` | Sửa | Tài liệu mới thay tài liệu cũ bằng item mới và `supersedes`, không viết đè |
| `test_validation_rules.py` | `test_the_validator_reads_what_a_rewritten_requirement_said_before` | Sửa | Agent không viết lại requirement dưới key cũ; validator đọc item bị thay qua `supersedes` |
| `test_validation_rules.py` | `test_a_point_of_the_model_alone_does_not_fail_a_report` | Không lấy | Trái P1: đánh giá của model trên ngưỡng làm report trượt |
| `test_validation_rules.py` | `test_the_review_of_a_validation_rework_has_room_for_six_questions` | Không lấy | Kiểm tra hằng số 6; số câu hỏi tối đa là dữ liệu của definition (R5), case mới viết theo definition |
| `test_backlog_epics.py` | `test_a_story_the_user_placed_stays_there_and_it_is_said` | Không lấy | Người dùng không di chuyển story |
| `test_backlog_epics.py` | `test_the_store_keeps_a_move_as_a_version_and_knows_what_the_user_placed` | Sửa | Giữ phần "đổi vị trí là một version"; bỏ phần "người dùng đặt" |
| `test_backlog_epics.py` | `test_a_rework_keeps_moves_or_takes_a_story_out_of_its_epic` | Sửa | "Lấy ra" theo M3 |
| `test_review_rounds.py` | `test_what_the_check_judges_blocks_nothing_and_an_answer_is_not_asked_again` | Không lấy | Trái P1; phần "không hỏi lại" đã có ở `test_an_answered_point_is_not_asked_again_although_the_check_still_lists_it` |
| `test_review_rounds.py` | `test_a_serious_point_in_what_changed_is_listed_and_sends_nothing_back`, `test_only_a_fact_the_code_holds_blocks`, `test_a_remark_left_empty_at_the_final_check_fails_nothing` | Không lấy | Trái P1 |
| `test_review_rounds.py` | `test_a_remark_of_the_final_check_is_offered_once_and_changes_nothing_left_alone` | Sửa | "Remark" là vấn đề dưới ngưỡng `repair_min_severity` của definition |
| `test_review_rounds.py` | `test_an_approval_accepts_the_lesser_points_left_open` | Sửa | Approval đặt các điểm người dùng đã thấy thành `accepted` (P3) |
| `test_review_rounds.py` | `test_a_rework_is_big_by_its_share_and_its_number` | Không lấy | Kiểm tra hằng số `BIG_REWORK_SHARE = 0.2` |
| `test_review_rounds.py` | `test_a_big_rework_offers_a_full_review_again` | Sửa | Cỡ rework lớn đọc từ definition (R5) |
| `test_review_rounds.py` | `test_an_answer_that_writes_one_requirement_twice_does_not_fail_the_run` | Không lấy | Hệ quả của cập nhật tại chỗ (M2); trong target design, nội dung mới là item mới |
| `test_pass_conditions.py` | `test_the_review_says_what_a_point_takes_and_asks_for_the_value` | Không lấy | Không còn dòng "To pass" và câu hỏi đòi giá trị (P4) |
| `test_pass_conditions.py` | `test_the_value_the_user_gave_closes_the_point_once_it_is_written`, `test_when_a_value_counts_as_written`, `test_the_value_is_followed_into_the_item_that_replaced_the_flagged_one`, `test_a_reason_is_not_where_a_value_is_written` | Không lấy | Kiểm tra việc so con số, đã bỏ (P4, R8) |
| `test_pass_conditions.py` | `test_a_later_check_cannot_ask_more_of_a_point` | Sửa | Giữ ý: lần check sau dùng cùng `pass_condition` (R7); bỏ phần lưu trong run state |
| `test_pass_conditions.py` | `test_a_point_answered_but_not_met_is_not_asked_again` | Sửa | Không hỏi lại trong cùng vòng; khi hết giới hạn vòng, điểm được đưa ra để chấp nhận hoặc sửa tiếp |
| `test_pass_conditions.py` | `test_a_run_saved_with_plain_choices_still_offers_them` | Không lấy | Tương thích với run state theo định dạng của PR, không có trong target design |
| `test_user_decides.py` | `test_a_claim_about_the_user_is_found` | Không lấy | Tìm câu về người dùng bằng regex tiếng Anh (L8); thay bằng case của R9 |
| `test_user_decisions_hold.py` | `test_what_the_user_has_removed_from_the_analysis_is_taken_out` | Sửa | "Lấy ra" theo M3 |
| `test_open_points.py` | `test_a_point_the_user_left_is_known_by_its_title_only_about_the_same_items`, `test_an_issue_whose_items_changed_has_to_be_described_again` | Không lấy | Nhận điểm theo title (L3); thay bằng case của R3 |
| `test_flow_order.py` | `test_an_open_copy_of_a_point_the_user_decided_is_closed`, `test_copies_of_one_point_become_one` | Sửa | Bản sao được nối bằng `duplicates` (R3) |
| `test_flow_order.py` | `test_a_requirement_written_again_depends_on_what_it_now_says` | Sửa | "Viết lại" là item mới thay item cũ |
| `test_flow_order.py` | `test_an_item_that_replaces_one_of_another_kind_does_not_fail_the_run` | Không lấy | Nới luật cặp kind của `supersedes` trong definition |
| `test_flow_order.py` | `test_the_specification_is_repaired_once_before_its_review`, `test_a_point_a_later_check_finds_is_listed_and_repairs_nothing` | Không lấy | Trái P1 |
| `test_flow_order.py` | `test_a_point_kept_open_over_rewritten_words_is_judged_again_and_marked` | Không lấy | Dựa vào dấu trong run state của `rounds.py` (L1) |
| `test_withdrawal.py` (7), `test_user_hand.py` (11), `test_closed_values.py` (1) | mọi case | Không lấy | Như bảng trên |
| `test_questions_reach_the_user.py` | 12 case | Chờ quyết định | Như bảng trên |

Tổng 243 case: lấy nguyên 166, sửa 18, không lấy 46, chờ 13.

### 6.2 Tuyệt đối không lấy từ PR #122 và #123

Danh sách này giúp người làm và agent viết code không chép lại các phần đã bị loại. Khi một case hoặc một đoạn code dựa vào một trong các phần này, viết lại theo target design.

| Phần | Vì sao |
|---|---|
| Các kênh trạng thái của điểm trong `state.py` (`left_points`, `dismissed_points`, `accepted_points`, `pass_conditions`, `awaited_values`, `revision_answers` và các kênh cùng loại) | Trạng thái nằm ở item (R1, R2) |
| `rounds.value_written` và mọi việc so con số của giá trị | Đóng sai và mở sai (L7); P4 |
| Nhận một điểm theo title, `_carry_what_the_user_decided` | L3, L4; thay bằng `duplicates` (R3) |
| Regex tìm câu về người dùng trong `decided.py` | Chỉ hiểu tiếng Anh (L8); thay bằng `InputRef` (R9) |
| Luật "chỉ sự thật của code chặn" | Trái P1 |
| Hằng số `AFTER_INTERVIEW_STEPS`, `SPEC_REPAIR_STEPS`, `OPEN_ISSUE_STEPS`, `MAX_FIX_ROUNDS`, `MAX_REWORK_QUESTIONS`, `BIG_REWORK_SHARE` và literal tên role trong `nodes.py` | Chính sách nằm trong definition (R5) |
| `hand.py` và mọi đường sửa tay; xóa requirement trong `withdrawal.py` | #148; report chương 5 |
| Các dòng "To pass:", "What would settle it:", "Repaired N times" nối vào `description`; câu hỏi chỉ ghi key của item | Lẫn với mô tả; key đứng một mình (R13) |
| Prompt v3, v4, v5 | Đổi nhiều biến cùng lúc, chưa có eval (`08-migration-plan.md` mục 13.4) |
| Docstring kể "Run Q6", "Run Q11" | Mô tả lỗi đã thấy trong run, không phải kết quả đúng; kết quả mong đợi lấy từ report và `11-open-points-review.md` |

Cách lấy: copy file test của PR sang branch mới cắt từ `main`, chạy với `--runxfail`, giữ case có lỗi đúng lý do và đánh dấu pending; case cần code của PR (`ledger.py`, `points.py`) chờ quyết định. Kế hoạch tách PR #122, #123 thành PR nhỏ nằm ở [`08-migration-plan.md`](08-migration-plan.md) mục 13.

## 7. Mâu thuẫn giữa các nguồn thiết kế

| Mã | Chủ đề | Nguồn A | Nguồn B | Đề xuất |
|---|---|---|---|---|
| M1 | Người dùng sửa item tại chỗ | `API.md` route sửa item | #148, report chương 5: thay đổi chỉ đến từ input của người dùng | Đã chốt theo #148; `DATA_SHAPE.md` đã sửa (mục "Changes come from inputs of the user"); `API.md` sửa cùng PR của #148 |
| M2 | Agent sửa nội dung item | Report chương 5, `DATA_SHAPE.md`: item mới và `supersedes` | Code, test hiện tại, PR #122: version mới cùng key | Đã chốt theo report; bảng "A new version or a new item" của `DATA_SHAPE.md` ghi luật |
| M3 | Rút một requirement | Report chương 5: agent không xóa entry | PR #122 `withdrawal.py` | Mô hình hóa bằng trường lifecycle hoặc `supersedes`, không xóa |
| M4 | Giá trị ngoài danh sách đóng | Code: ánh xạ gần đúng hoặc bỏ | `03-tools-design.md`: lỗi trả về model | Theo [tools design](03-tools-design.md) khi có change set; trước đó giữ hành vi và ghi note |

## 8. Thứ tự áp dụng

1. Commit bản thử của [test strategy](09-test-strategy.md) mục 9 (helper, lint, luật link, test pending của vòng link).
2. Sửa các test sai của mục 3.3 và 3.4, pending với #142 và #129; đưa lại hai case research đã xóa.
3. Sửa các test của mục 3.1 và 3.2 theo M1 và M2 đã chốt.
4. Lấy case của PR #122, #123 nhóm "Lấy" (mục 6) theo từng giai đoạn của [migration plan](08-migration-plan.md): run machinery trước giai đoạn 8, user input trước giai đoạn 4, validation rules trước giai đoạn 6.
5. Thêm case của mục 5 vào đầu PR của issue tương ứng.
6. Chuyển mức các test của mục 4 khi target component đã có.
