# Open point, pass condition và review round trong PR #122

- **Loại tài liệu:** review.
- **Nội dung:** cách PR #122 và PR #123 (tạo trên branch của PR #122) cài đặt open point, pass condition và review round; các lỗ hổng tìm thấy; đề xuất cách đặt các khái niệm này vào workflow definition và mô hình dữ liệu.
- **Phương pháp:** đọc code trên branch `origin/fix/re-live-run-defects`; đường dẫn tính từ `backend/src/khoailanggraph/`. Các lỗ hổng tìm được bằng cách đọc code và chưa được chạy lại để xác nhận, trừ chỗ ghi rõ.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Cách PR #122 hoạt động](#1-cách-pr-122-hoạt-động)
- [2. Lỗ hổng](#2-lỗ-hổng)
- [3. Đề xuất cách tổ chức](#3-đề-xuất-cách-tổ-chức)
- [4. Quyết định](#4-quyết-định)
- [5. Luật cài đặt](#5-luật-cài-đặt)

---

## 1. Cách PR #122 hoạt động

### 1.1 Open point

- Open point không phải entity. Code dựng nó lúc review từ các item đang mở: ambiguity và conflict của analysis, validation issue của report mới nhất, và assumption chưa ai xác nhận (`modules/workflow/requirements_engineering/points.py`: `analysis_points`, `report_points`, `assumption_points`).
- Workflow definition v3 chỉ khai báo kind nào là "issue": khối `issue` của `ambiguity_issue`, `conflict` và `validation_issue` gồm `status_field`, `open_values` (`["open"]`), `about_link_types` (`concerns` hoặc `flags`) và `party_link_types`. Câu hỏi, lựa chọn, thứ tự và luật đóng điểm nằm trong code.
- Mỗi điểm thành một câu hỏi của review, điểm nặng nhất đứng trước. Lựa chọn là các cách đọc hoặc cách giải quyết mà agent đề xuất; một lựa chọn có trường đánh dấu `keeps` thì giữ nguyên tài liệu (đóng điểm của check, hoặc xác nhận assumption). Điểm bỏ trống thì vẫn mở, và không lần sửa tự động nào được thay đổi điểm đó.
- Trạng thái của các điểm nằm trong state của run, trong khoảng 25 kênh mới của `state.py`, mỗi kênh là một dict theo key của issue. Ví dụ: `left_points`, `dismissed_points`, `accepted_points`, `point_choices`, `pass_conditions`, `answered_points`, `awaited_values`, `described_as`, `stale_points`, `fix_rounds`, `targeted_points`, `remarks`, `quiet_points`, `request_points`, `settled_issues`, `typed_points`.

### 1.2 Pass condition

- Khi validator tìm thấy một issue, nó ghi điều kiện để issue được đóng bằng lời. Code giữ câu đó trong `pass_conditions[key]`, và các lần check sau phải theo điều kiện đó, không được đòi thêm (`test_a_later_check_cannot_ask_more_of_a_point`).
- Nếu người dùng trả lời bằng một giá trị tự gõ (ví dụ "at least 95 of 100 requests"), code lưu các con số của giá trị và các con số mà mỗi item bị flag đang có (`awaited_values`). Điểm được code đóng khi mọi con số của giá trị xuất hiện mới trong một item bị flag (`rounds.value_written`). Giá trị không có con số thì do check của model đánh giá.

### 1.3 Pass condition trên giao diện

Pass condition không có thành phần giao diện riêng, mà là một dòng chữ được nối vào phần mô tả của open point:

1. Validator viết issue, ví dụ "REQ-004 has no measurable response time", kèm điều kiện "REQ-004 states a response time in seconds for 95% of requests".
2. Khi dựng review, `nodes.py` gọi `points.standing_note`. Hàm này tạo câu `To pass: <điều kiện>` cho điểm chặn, hoặc `What would settle it: <điều kiện>` cho remark. Nếu điểm đã được sửa đủ số lần, hàm thêm câu "Repaired 2 times and still open: accept it as it is, or ask for another repair."
3. `points.report_points` nối các câu này vào `about.description` của câu hỏi, sau mô tả của issue.
4. Component `OpenPoints.tsx` (trong `modules/review/features/answer/components/points/`) hiện mỗi điểm thành một khối gồm title, badge mức độ, key của issue, các item bị flag và `description`. `description` là một đoạn chữ xám nhiều dòng, và dòng `To pass: ...` nằm trong đoạn này. Bên dưới khối là các lựa chọn:
   - sửa theo gợi ý của validator;
   - các câu trả lời validator đề xuất; một trong các câu trả lời này có thể yêu cầu gõ giá trị;
   - "Write how to fix it";
   - "Not a problem, close it", hoặc "Accept it as it is" khi điểm đã được sửa đủ số lần.
5. Khi người dùng chọn một lựa chọn cần gõ giá trị, ví dụ "2 seconds for 95% of requests", code lưu các con số `2` và `95` vào `awaited_values`. Sau bước sửa, nếu REQ-004 hoặc item thay thế nó có thêm hai con số đó, code đóng điểm mà không cần check của model.

Vì vậy người dùng chỉ thấy pass condition như một câu chữ; không có trạng thái "đạt hoặc chưa đạt" riêng cho điều kiện, và câu đó lẫn với các ghi chú khác trong cùng đoạn.

### 1.4 Review round

Luật nằm ở `modules/workflow/requirements_engineering/rounds.py`:

- Chỉ sự thật mà code kiểm tra được mới chặn tài liệu: phát hiện của check do code làm (ví dụ requirement không có story), hoặc yêu cầu của người dùng mà không bước nào thực hiện hoặc bước đó từ chối.
- Mọi đánh giá của model, dù model gọi là nặng tới đâu, chỉ là remark: người dùng đọc và có thể yêu cầu sửa; remark không tự mở lần sửa hay vòng mới.
- Một điểm chỉ được hỏi người dùng một lần.
- Một điểm được sửa tự động tối đa `MAX_FIX_ROUNDS = 2` lần; sau đó người dùng chấp nhận nó hoặc yêu cầu sửa thêm.
- Rework được coi là lớn khi đổi ít nhất `BIG_REWORK_SHARE = 0.2` số item và ít nhất `BIG_REWORK_MIN = 5` item; khi đó người dùng được đề nghị check lại toàn bộ.
- Tài liệu đạt khi không còn điểm nào chặn (`verdict`).

### 1.5 Quyết định qua các run

- `decided.py` đóng một issue của analysis bằng câu trả lời của người dùng, bất kể agent viết gì sau đó. Agent chỉ được nói "người dùng đã quyết định" khi có trích lời của người dùng (`claims_the_user`, `quoted`, `MIN_QUOTE = 8` ký tự).
- Khi một run mới bắt đầu, `features/runs/executor.py::_carry_what_the_user_decided` đọc state đã lưu mới nhất của một run khác trong project, và chỉ mang sang `earlier_decisions` (các dòng chữ) và `research_scale`.

## 2. Lỗ hổng

| Mã | Lỗ hổng | Bằng chứng | Hệ quả |
|---|---|---|---|
| L1 | Trạng thái của điểm không qua được run sau | `make_initial_state` đặt `left_points`, `dismissed_points`, `pass_conditions`, `fix_rounds` về `{}`; `_carry_what_the_user_decided` chỉ mang `earlier_decisions` và `research_scale` | Một điểm người dùng đã đóng trong run trước có thể được hỏi lại trong run sau; agent chỉ còn đọc một dòng chữ về quyết định đó |
| L2 | State mang sang có thể lấy nhầm nguồn | Truy vấn lấy `state_json` mới nhất của mọi run trong project, không lọc theo workflow hay trạng thái của run | Nếu run mới nhất là run của workflow `assistance` hoặc run thất bại sớm, quyết định cũ có thể bị mất. Cần kiểm tra thêm: `assistance` có lưu `state_json` hay không |
| L3 | Danh tính của điểm theo key hoặc theo title | `points.is_held`: "by its key, or by its title when it is about one of the same items" | Validator viết lại title thì điểm người dùng đã bỏ qua quay lại như điểm mới; hai issue khác nhau cùng title có thể bị gộp |
| L4 | Key thay đổi khi item bị thay thế | Report chương 5 yêu cầu sửa nội dung bằng item mới và `supersedes`; các dict theo key không theo chuỗi `supersedes` | Khi áp dụng luật của report, mọi dict trạng thái theo key bị lệch |
| L5 | Đánh giá của model không bao giờ chặn | `rounds.py`: "Everything a model judges ... is a remark ... It starts no repair and no new round by itself" | Trái FR `revision` của report: khi validator thấy tài liệu chưa đạt tiêu chí, hệ thống phải tự viết lại và check lại một số lần có giới hạn. Kiểm tra theo ISO 29148 và INVEST (FR `check`) là đánh giá của model, nên không bao giờ làm tài liệu trượt; trạng thái validation của run (migration `c5e9a1d3f720`) có thể báo đạt khi model thấy lỗi nặng |
| L6 | Hai luật về check của model mâu thuẫn | `validation.check_results`: check mà model bỏ sót được tính `failed`, và test `test_a_check_the_model_leaves_out_is_failed_and_the_report_does_not_pass`; còn `rounds.py` nói điểm do model đánh giá không chặn | Cần đọc thêm để biết check `failed` của model có chặn hay không; nếu có, L5 chỉ đúng một phần |
| L7 | Kiểm tra giá trị đã viết bằng cách so con số | `rounds.value_written`: mọi con số của giá trị phải xuất hiện mới ở bất kỳ field nào của item, trừ `rationale` | Đóng sai khi con số xuất hiện ở field khác với nghĩa khác (ví dụ "95" trong một tiêu chí về thời gian); giá trị không có con số ("1 month" chỉ có số "1", "weekly" không có số nào) không kiểm tra được bằng code |
| L8 | Kiểm tra câu "người dùng đã quyết định" chỉ bằng tiếng Anh | `decided._CLAIM` chỉ khớp "the user / you ... decided, picked, ..."; bảng câu chữ có `vi` nhưng regex không có | Với project có ngôn ngữ kết quả là tiếng Việt (FR `language`), agent viết "người dùng đã chọn" mà không có trích dẫn vẫn qua |
| L9 | Chính sách của workflow nằm trong code | `MAX_FIX_ROUNDS`, `BIG_REWORK_SHARE`, `BIG_REWORK_MIN`, `MAX_REWORK_QUESTIONS`, danh sách check `MODEL_CHECKS`, `CODE_CHECKS` | Không đổi được theo definition version, nên một experiment không đổi được chính sách mà không sửa code; run cũ không đọc lại được chính sách đã dùng (NFR `old-runs`) |
| L10 | Câu trả lời lưu bằng chữ, không bằng input | Bảng mới `revision_answers` lưu `words` và `request_key` cho mỗi version | Trùng ý với luật của report "a version records the inputs of the user" nhưng không trỏ tới HumanDecision, Message hay Comment; `DATA_SHAPE.md` nay dùng `inputs: InputRef[]` |
| L11 | Một phần dựa trên sửa tay | `hand.py`, `test_user_hand.py` | Trái #148 và `DATA_SHAPE.md` đã sửa |
| L12 | Điểm không nằm trong tài liệu dữ liệu | `DATA_SHAPE.md` và `API.md` không có open point, pass condition hay review round | Frontend và test phải đoán hình dạng từ code |

## 3. Đề xuất cách tổ chức

Đề xuất dựa trên một nguyên tắc: open point là trạng thái của item, không phải state của run. Khi đó open point tự qua được các run, có lịch sử version, và nối được với input của người dùng như mọi thay đổi khác.

| Khái niệm | Đặt ở đâu | Chi tiết |
|---|---|---|
| Kind nào là điểm mở | Workflow definition | Giữ khối `issue` của v3 (`status_field`, `open_values`, `about_link_types`, `party_link_types`); thêm `assumption` với `status_field: validation_status`, `open_values: ["unverified"]` |
| Điểm có chặn hay không | Workflow definition | Thêm vào khối `issue`: `blocks` gồm danh sách nguồn chặn (`code_check`, `user_request`, `model_severity`) và ngưỡng mức độ; luật chọn ở mục 4.1 |
| Giới hạn số lần sửa tự động, cỡ rework lớn, số câu hỏi tối đa | Workflow definition, ở edge quay lại hoặc ở node | Cùng chỗ với giới hạn vòng của #130 (`limit` của `Move` trong `../execution-classes.md`) |
| Danh sách check của validator | Workflow definition (`value_lists` hoặc khối `checks` của node `validator`) | Mỗi check có id, câu chữ, `by: model | code`, và danh sách kind áp dụng |
| Pass condition | Field của `validation_issue` trong content schema | Ví dụ `pass_condition: string`; validator ghi khi tạo issue; check sau đọc từ item, không từ state |
| Người dùng đóng, bỏ qua hay chấp nhận một điểm | Trường lifecycle của item issue | `status` của `validation_issue` đã có `open`, `fixed`, `dismissed` trong `DATA_SHAPE.md`; có thể thêm `accepted` cho điểm người dùng chấp nhận như hiện trạng; thay đổi là version mới của item với `inputs` trỏ tới HumanDecision |
| Số lần đã sửa một điểm | Đếm từ dữ liệu | Số bước sửa có `targets` gồm issue đó, đọc từ RunStep hoặc từ revision; không giữ dict riêng |
| Danh tính khi check tìm lại cùng vấn đề | Link | Issue mới nối `duplicates` tới issue cũ, do validator đề xuất và code kiểm tra cùng item bị flag; không so title |
| Câu trả lời của người dùng | `inputs` của revision (`DATA_SHAPE.md`) | Thay bảng `revision_answers` |

Sau khi đổi, luồng của một open point như sau:

1. Validator tạo `validation_issue` có `pass_condition`.
2. Review dựng câu hỏi từ các issue đang mở, theo khối `issue` của definition.
3. Người dùng trả lời.
4. Bước tương ứng đổi item theo luật version và `supersedes`, và đổi `status` của issue.
5. Mọi version ghi `inputs`.
6. Run sau đọc trạng thái của issue từ item, nên không cần mang state sang.

## 4. Quyết định

### 4.1 P1: đánh giá của model có chặn tài liệu không

Các phương án:

| Phương án | Mô tả |
|---|---|
| A. Mọi vấn đề validator báo đều mở lần sửa tự động | Đọc FR `revision` theo nghĩa hẹp |
| B. Chỉ sự thật của code chặn, model chỉ có remark (PR #122) | Người dùng quyết mọi phần còn lại |
| C. Theo report chương 3 mục "Revision Rounds" (chọn) | Vấn đề của backlog quay về backlog manager tự động; vấn đề của specification quay về requirement engineer sau khi người dùng chọn sửa; cả hai có giới hạn vòng; hết giới hạn thì run kết thúc và vấn đề còn lại nằm trong report |

Đánh giá:

| Tiêu chí | A | B | C |
|---|---|---|---|
| Khớp report (FR `check`, `revision`, chương 3) | Một phần: report chương 3 nói specification chỉ sửa sau khi người dùng chọn | Không: kiểm tra theo ISO 29148 và INVEST không bao giờ làm tài liệu trượt | Có, đúng câu chữ của chương 3 |
| Vòng sửa dừng được | Chỉ nhờ giới hạn vòng | Có | Có: giới hạn vòng, và specification chờ người dùng |
| Độ ổn định khi model đánh giá dao động | Thấp: mỗi lần check có thể tìm điểm mới và mở vòng mới | Cao | Cao khi kèm các luật ở mục 5 (checklist cố định, chỉ check lại phần đổi, giữ pass condition) |
| Người dùng kiểm soát specification | Không | Có | Có |
| Trạng thái validation có ý nghĩa | Có | Không: báo đạt khi model thấy lỗi nặng | Có: báo trượt khi còn vấn đề chưa được giải quyết hoặc người dùng chưa chấp nhận |

Quyết định: **C**. Lý do:

1. Đây là mô tả của report, không cần đổi FR. Phương án B buộc report bỏ yêu cầu Must `revision` và làm FR `check` không còn tác dụng, trong lúc việc so sánh chất lượng giữa có và không có validator lại thuộc câu hỏi nghiên cứu của nhóm.
2. Vấn đề mà PR #122 muốn giải quyết (vòng không dừng, report của lần sửa tệ hơn lần trước, điểm cũ quay lại) đến từ đánh giá dao động, không đến từ việc model được phép chặn. Các luật ở mục 5 xử lý trực tiếp nguyên nhân đó, nên giữ được ích lợi của B mà không bỏ yêu cầu.
3. Specification là kết quả người dùng đã review; sửa nó tự động sau review có thể làm mất điều người dùng đã chấp nhận. Backlog được viết từ specification nên sửa tự động ít rủi ro hơn.

Cụ thể:

| Nguồn của vấn đề | Backlog | Specification |
|---|---|---|
| Check của code (thiếu link, story không thuộc requirement, epic rỗng) | Sửa tự động, trong giới hạn | Hỏi người dùng có sửa không; mặc định là sửa |
| Đánh giá của model, mức bằng hoặc trên ngưỡng `repair_min_severity` của definition | Sửa tự động, trong giới hạn | Hỏi người dùng; mặc định là sửa |
| Đánh giá của model dưới ngưỡng | Ghi trong report, không mở vòng | Ghi trong report, không mở vòng |
| Yêu cầu của người dùng chưa được thực hiện | Sửa tự động | Sửa tự động, vì người dùng đã yêu cầu |
| Vấn đề người dùng đã đóng (`dismissed`) hoặc chấp nhận (`accepted`) | Không mở vòng, không tính là trượt | Như bên trái |

Ngưỡng mặc định `repair_min_severity` là `low`, tức mọi vấn đề, để đúng câu chữ của report; experiment đổi được ngưỡng bằng definition version. Trạng thái validation của run là `pass` khi không còn vấn đề nào mở trên ngưỡng mà người dùng chưa đóng hay chấp nhận.

### 4.2 Các điểm còn lại

| Mã | Câu hỏi | Đề xuất |
|---|---|---|
| P2 | Assumption có phải open point không | Có, khi `impact` từ 4 trở lên (đúng mức mà `DATA_SHAPE.md` bắt buộc có `validation_plan`); assumption thấp hơn chỉ liệt kê |
| P3 | Giá trị của `status` cho issue | `validation_issue` đã có `open`, `fixed`, `dismissed`; thêm `accepted` cho vấn đề người dùng chấp nhận để vẫn phân biệt được với vấn đề không tồn tại |
| P4 | Có giữ pass condition không | Giữ, nhưng chỉ cho validator: field `pass_condition` của `validation_issue` là chuẩn mà lần check sau dùng để đánh giá cùng vấn đề, để chuẩn không bị nới hay siết giữa các lần (R7). Bỏ hẳn việc code lưu và so con số (`awaited_values`, `value_written`). Câu hỏi của review không có dòng "To pass" riêng; điều kiện hiện như mọi field khác trong trang của issue |

## 5. Luật cài đặt

Mỗi luật tránh một hoặc nhiều lỗ hổng ở mục 2. Luật được viết thành test trước khi cài đặt (`09-test-strategy.md`).

| Mã | Luật | Tránh | Test |
|---|---|---|---|
| R1 | Trạng thái của một điểm (mở, đã sửa, bỏ qua, chấp nhận) là trường lifecycle của item issue. Run state không giữ dict trạng thái theo key của issue | L1, L4 | Một điểm người dùng bỏ qua trong run 1 không xuất hiện ở review của run 2 |
| R2 | Run mới đọc quyết định cũ từ item và revision, không từ `state_json` của run trước | L1, L2 | Run 2 sau một run `assistance` vẫn thấy quyết định của run 1 |
| R3 | Danh tính của một vấn đề là item issue. Khi check tìm lại cùng vấn đề, validator nêu key của issue cũ; code chỉ nhận khi issue cũ và mới flag cùng item hoặc item thay thế nó, và nối bằng `duplicates`. Không so title | L3, L4 | Validator đổi title của một vấn đề đã bị bỏ qua: không có câu hỏi mới |
| R4 | Mọi tra cứu theo key đi theo chuỗi `supersedes` tới item hiện hành, tức item chưa bị thay thế | L4 | Pass condition của issue flag REQ-004 vẫn áp dụng sau khi REQ-004 bị thay bằng REQ-009 |
| R5 | Luật chặn và vòng sửa theo mục 4.1; giới hạn vòng, `repair_min_severity`, cỡ rework lớn và số câu hỏi tối đa là dữ liệu của definition | L5, L9 | Bảng case theo mục 4.1: mỗi dòng một case |
| R6 | Danh sách check của validator nằm trong definition; mỗi check có id cố định; check model bỏ sót tính là `failed` và chặn theo R5 | L6, L9 | Model bỏ sót một check: report trượt; hai lần check trên cùng tài liệu có cùng danh sách check theo cùng thứ tự |
| R7 | Lần check sau chỉ đánh giá lại item đã đổi từ lần check trước và các vấn đề còn mở; `pass_condition` của vấn đề cũ không được nới hay siết | L5 | Một item không đổi không sinh vấn đề mới ở lần check sau |
| R8 | Code không tự đóng một điểm bằng cách đoán trên câu chữ. Một điểm đóng theo một trong ba đường: người dùng bỏ qua hoặc chấp nhận; check của code (thiếu link, epic rỗng) không còn thấy nó; check của model kết luận `fixed` theo `pass_condition`, kèm trích dẫn câu đã sửa. Câu trả lời người dùng gõ là input của bước sửa, không phải mẫu để so | L7 | Người dùng gõ "2 seconds for 95% of requests", requirement có "95" ở một field khác: điểm vẫn mở tới khi check của model kết luận |
| R9 | Kiểm tra câu "người dùng đã quyết định" không dựa vào câu chữ: agent đánh dấu quyết định của người dùng bằng một field có cấu trúc trỏ tới input (`InputRef`), code kiểm tra input đó tồn tại và có trích dẫn khớp | L8 | Bảng case cho cả tiếng Anh và tiếng Việt |
| R10 | Câu trả lời của người dùng lưu bằng `inputs` của revision, không bằng bảng chữ riêng | L10 | Từ một version mở được HumanDecision gây ra nó |
| R11 | Không có đường sửa tay; thay đổi của người dùng là input | L11 | Như `10-test-audit.md` mục 3.2 |
| R12 | Open point, `pass_condition`, giá trị `status` mới và các field của câu hỏi được ghi vào `DATA_SHAPE.md` và `API.md` trước khi cài đặt | L12 | Test schema của content (`test_schema_files.py`) có field mới |
| R13 | Câu hỏi của review và report gọi item bằng kind và title, theo luật đặt tên item của `DATA_SHAPE.md` (mục Identifiers); key chỉ là phần phụ ở cuối. Text của agent gửi kèm `mentions` | Key đứng một mình trên giao diện | `test_api_item_names.py` |
