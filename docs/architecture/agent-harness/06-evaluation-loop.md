# Vòng cải thiện chất lượng: evaluation và trace

- **Loại tài liệu:** thiết kế, bản nháp chưa duyệt chung.
- **Nội dung:** bộ task, metric, grader và quy trình đổi một biến. Tài liệu này bổ sung cho `../experiments.md` (dataset, experiment config, review policy, record của run), không thay nó, và không nhắc lại phần đã có ở đó.
- **Căn cứ:** [agent harness concepts](../../learning/agent-harness-concepts.md) mục 10. Mã nguồn trong ngoặc vuông, như [T1], tra ở [agent harness concepts](../../learning/agent-harness-concepts.md) mục 11.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Vai trò trong việc sửa agent](#1-vai-trò-trong-việc-sửa-agent)
- [2. Điều chỉnh so với experiments.md](#2-điều-chỉnh-so-với-experimentsmd)
- [3. Bộ task](#3-bộ-task)
- [4. Metric và grader](#4-metric-và-grader)
- [5. Quy trình một thay đổi](#5-quy-trình-một-thay-đổi)
- [6. Bản đầu tiên tối thiểu](#6-bản-đầu-tiên-tối-thiểu)
- [7. Chi phí](#7-chi-phí)
- [8. Điểm cần quyết định](#8-điểm-cần-quyết-định)

---

## 1. Vai trò trong việc sửa agent

Report chương 7 đặt kế hoạch cải thiện độ chính xác "in small, measured steps": mỗi bước đổi tool, prompt hoặc môi trường, rồi chạy lại cùng các scenario và chỉ giữ thay đổi khi metric tốt hơn. Kế hoạch đó cần ba thứ mà code chưa có: trace của từng lần gọi (`05-tracing-design.md`), một runner chạy bộ task không cần người, và grader tính metric từ kết quả và trace.

Các thay đổi harness ở `03-tools-design.md` và `04-context-design.md` (loop, change set, context builder) đổi hành vi của agent nhiều hơn một lần sửa prompt. Nếu không đo baseline trước, nhóm không xác định được thay đổi nào làm kết quả tốt hơn. Vì vậy trong lộ trình (`08-migration-plan.md`), tracing và baseline đi trước mọi thay đổi harness.

## 2. Điều chỉnh so với experiments.md

| Điểm trong `experiments.md` | Điều chỉnh |
|---|---|
| Runner (mục 5) dựng graph với `InMemorySaver` của LangGraph và lặp `interrupts` | Bản đã làm gọi ứng dụng qua API trong cùng process, mỗi run một process và một DB SQLite (mục 6). Khi module Execution được tách, runner có thể dùng cùng `RunExecution` và `StepExecution` với worker, với các required interface cài đặt in-memory, theo quyết định giữ store riêng (`07-target-architecture.md` mục 6). Như vậy eval chạy đúng code của sản phẩm |
| `StepRecorder` là callback | Thay bằng span của OTel ghi ra file JSONL (`05-tracing-design.md` mục 4.1): trace của eval có cùng span với trace gửi tới MLflow |
| Metric chỉ về kết quả và chi phí | Thêm nhóm metric harness (mục 4.2), tính từ trace |
| Record của run (`runs.jsonl`) | Thêm đường dẫn file trace và hash của definition, prompt, tool version |

## 3. Bộ task

| Tập | Nội dung | Dùng để |
|---|---|---|
| `smoke` | 2 ý tưởng ngắn, review policy `default`, 1 trial | kiểm tra harness chạy được sau mỗi thay đổi lớn; chi phí thấp |
| `dev` | 6 ý tưởng thuộc nhiều domain, một ý tưởng bằng tiếng Việt, 3 trial; kiểm tra bằng danh sách kỳ vọng, chưa có `reference` | đo mỗi thay đổi; dùng để chỉnh prompt |
| `rework` | 4 ý tưởng với decision có feedback và message gửi sau khi run kết thúc | đo vòng sửa, task brief (#136), độ mới dữ liệu (#139), vòng về phỏng vấn (#130) |
| `test` | đóng băng, chỉ chạy cho số liệu báo cáo | report |
| `regression` | các trace của lỗi đã sửa, chuyển thành task có kiểm tra cụ thể | bảo đảm lỗi đã sửa không xuất hiện lại |

Một lỗi tìm thấy trong trace (ví dụ persona agent trả lời trái với lời trước) được ghi thành một task `regression` có grader kiểm tra đúng điều đó.

## 4. Metric và grader

### 4.1 Metric của kết quả (outcome)

| Metric | Grader | Nguồn dữ liệu |
|---|---|---|
| Tỷ lệ trích dẫn đúng nguyên văn | code (`check_quote`) | link có quote trong entry đã lưu |
| Độ phủ trace link: requirement có nguồn, requirement có user story, persona có observation | code (`entries_coverage`) | entry đã lưu |
| Tỷ lệ item vi phạm domain rule khi lưu | code | span `save` |
| Recall so với reference | LLM judge (theo `experiments.md`) | entry đã lưu, `reference` |
| Chất lượng requirement theo ISO 29148 và story theo INVEST | LLM judge với rubric (#127) | entry đã lưu |
| Tính nhất quán của persona (không mâu thuẫn lời trước) | LLM judge | transcript |
| Câu hỏi lặp lại của interviewer | code (độ giống câu) cộng LLM judge trên mẫu | transcript |
| Run thành công, lỗi theo mã | code | run record |

### 4.2 Metric của harness (từ trace)

| Metric | Ý nghĩa khi tăng |
|---|---|
| Số event `repair` mỗi run, theo hàm | prompt hoặc schema yếu ở chỗ hàm đó sửa |
| Tỷ lệ lần gọi phải thử lại, theo lý do | lỗi parse: schema hoặc output quá dài; lỗi provider: hạ tầng |
| Token vào và ra mỗi bước, theo role | context hoặc output lớn hơn mức cần thiết |
| Tỷ lệ cache read trên token vào | prefix không ổn định |
| Số lượt và tool call mỗi bước; tỷ lệ tool call lỗi tham số | mô tả tool chưa rõ, hoặc giới hạn quá thấp |
| Tỷ lệ `step_submit` bị từ chối | model chưa tự kiểm tra trước khi nộp |
| `stop_reason = max_turns` | loop không hội tụ |
| Tỷ lệ task hỏi riêng trả danh sách câu hỏi rỗng, theo role (`checkpoint_plan`, `ask_personas`); token của các lần đó. Requirement engineer hỏi bằng `ask_user` trong loop nên không có task hỏi riêng | lần gọi hỏi riêng thường không cần thiết; khi tỷ lệ cao, xét gộp hỏi vào lần viết ([design review](21-design-review.md) mục 3.4) |
| Chi phí và thời gian mỗi run | |

### 4.3 Đọc transcript

Sau mỗi lần chạy `dev`, nhóm đọc trace của ít nhất các run lỗi và các run có metric thấp nhất trước khi đưa ra giả thuyết sửa ([E1]). Grader LLM được đối chiếu với chấm của người trên một mẫu trước khi dùng cho số liệu báo cáo, theo phương pháp của report chương 7.

## 5. Quy trình một thay đổi

1. Mở issue nêu giả thuyết: biến nào đổi (prompt, tool, context, model, giới hạn) và metric nào được kỳ vọng thay đổi.
2. Branch chỉ đổi đúng một biến. Prompt và mô tả tool được đổi thành version mới; nếu đổi cấu trúc thì tạo definition mới.
3. Chạy `smoke`, rồi `dev` với 3 trial, variant `baseline` và variant mới trong cùng experiment.
4. So sánh: metric mục tiêu tăng, metric khác không giảm quá ngưỡng nhóm chốt, chi phí trong ngưỡng.
5. PR kèm bảng so sánh và đường dẫn tới thư mục experiment.
6. Khi merge, variant mới thành baseline; lưu kết quả baseline mới.

Hai loại thay đổi không cần qua quy trình này: sửa lỗi hạ tầng, và refactor không đổi hành vi (kiểm tra bằng test với fake model, và `smoke` cho thấy metric không đổi).

## 6. Bản đầu tiên tối thiểu

Mục tiêu là có baseline nhanh, không phải làm đủ `experiments.md` ngay. Bản này đã làm ở `research/evals/`; cách dùng và cách thêm case ở [README của harness](../../../research/evals/README.md). Baseline với model thật đã chạy ngày 2026-12-21; điểm số và bản review nằm ở [thư mục của experiment](../../../research/evals/experiments/2026-12-21-baseline/summary.md).

| Phần | Bản tối thiểu |
|---|---|
| Runner | Mỗi run là một process mở ứng dụng trên một DB SQLite riêng và gọi API như một người dùng: gửi ý tưởng, trả lời review, gửi message. Case ghi câu trả lời cho review; chỗ case không ghi thì lấy đề xuất mặc định |
| Trace | File JSONL ghi bằng exporter của OTel, giai đoạn 1 (`05-tracing-design.md` mục 4, 8) |
| Task | 12 case, mỗi case một file YAML: 2 `smoke`, 6 `dev`, 4 `rework` |
| Grader | Danh sách kỳ vọng của từng case (đếm item hoặc step khớp điều kiện) và metric tính bằng code. Chưa có: LLM judge, kiểm tra trích dẫn đúng nguyên văn, tỷ lệ item vi phạm domain rule, số liệu theo từng role, và các metric cần agent loop (`step_submit`, `stop_reason`) |
| Báo cáo | một bảng markdown mỗi experiment: metric theo variant, trung bình và độ lệch chuẩn; lệnh `compare` cho biết có nên giữ thay đổi hay không |

Runner chỉ dùng API, vì vậy việc tách module trong backend không làm hỏng harness. Phần trả lời review và tiếp tục run hiện nằm ở router của API, nên đi qua API cũng là cách đo đúng đường chạy của sản phẩm.

## 7. Chi phí

Run demo (3 persona, model rẻ) tốn khoảng 0,86 USD (tổng `cost_usd` của `docs/demo/run/steps.jsonl`). Ước lượng một lần chạy `dev` với 10 task, 3 trial, 2 variant: 60 run, khoảng 50 USD với cùng model; cần thêm chi phí của judge. Do đó:

- `smoke` chạy sau mỗi thay đổi lớn; `dev` chỉ khi một thay đổi sẵn sàng merge.
- Dùng `--limit 1` của `experiments.md` để ước lượng chi phí trước.
- Đặt giới hạn `max_total_cost_usd` cho mỗi experiment.

## 8. Các quyết định

- **D-E1. Ngưỡng chấp nhận.** Một khác biệt chỉ được tính khi lớn hơn cả hai giá trị: độ dao động giữa các trial của cùng case nhân với một hệ số, và mức thay đổi nhỏ nhất đáng kể của metric đó. Chi phí được tăng tối đa 20%, thời gian và token tối đa 30%. Một thay đổi được giữ khi metric mục tiêu tốt hơn và không metric nào khác kém đi. Các con số nằm trong `research/evals/thresholds.yaml` và cần xem lại sau baseline đầu tiên.
- **D-E2. Bộ case.** Nhóm dùng bộ case riêng để cải thiện. Các scenario dùng cho số liệu của report là tập `test`: không dùng chúng để chỉnh prompt, vì số liệu đo trên case đã dùng để chỉnh sẽ cao hơn thực tế. Kỳ vọng của mỗi case chỉ gồm điều mà ý tưởng, decision hoặc message nêu rõ; nhóm cần duyệt lại các kỳ vọng này.
- **D-E3. Model của baseline.** `openai:deepseek-v4.1-flash`, là model mặc định của sản phẩm. Tên model được ghi trong config của experiment, nên baseline không đổi khi sản phẩm đổi model mặc định.
- **D-E4. Nơi lưu kết quả.** `scores.json` và `summary.md` được commit. Tài liệu, trace và log của từng run nằm ở máy chạy và không được commit.
