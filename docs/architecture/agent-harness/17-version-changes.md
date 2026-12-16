# 17. Đổi version khi run đang dở

- **Loại tài liệu:** thiết kế, đề xuất.
- **Nội dung:** cách một run đang chạy, hoặc đang dừng chờ review, xử lý khi definition, prompt, tool, model, state hay schema của DB đổi.
- **Ngày:** 2026-12-15; sửa ngày 2026-12-17: chọn V1, thao tác chuyển run sang version mới (V4) chuyển thành hướng mở rộng ở mục 6.

## Mục lục

- [1. Thành phần có version](#1-thành-phần-có-version)
- [2. Hiện trạng](#2-hiện-trạng)
- [3. Phương án](#3-phương-án)
- [4. Quyết định đề xuất](#4-quyết-định-đề-xuất)
- [5. Luật cho từng loại version](#5-luật-cho-từng-loại-version)
- [6. Hướng mở rộng: chuyển run sang version mới](#6-hướng-mở-rộng-chuyển-run-sang-version-mới)
- [7. Kiểm thử](#7-kiểm-thử)
- [8. Kế hoạch](#8-kế-hoạch)

## 1. Thành phần có version

| Thành phần | Nằm ở | Version hiện có |
|---|---|---|
| Definition của workflow | `definition.v<n>.json` | Có, `runs.workflow_version` |
| Prompt của role | `prompts/<role>.v<n>.md`, chọn qua `agent_roles[].prompt_version` | Có, theo definition |
| Mô tả tool | `tools/<tool>.v<n>.md` ([migration plan](08-migration-plan.md) PR 5.4) | Chưa có |
| Model của role | `config/models.yaml` | Không |
| State của workflow trong checkpoint | Channel của LangGraph ([target architecture](07-target-architecture.md) mục 6.1) | Không |
| Schema của DB | Migration Alembic | Có |
| Content schema của item | Schema conversion theo definition | Có |
| Code của node và harness | Git | Không gắn với run |

## 2. Hiện trạng

- Run lưu `workflow_version` khi tạo; retry tạo run mới với cùng version.
- Node lấy `prompt_version` qua `definition_agent_roles()`, đọc definition hiện tại, không đọc version của run (`nodes.py` dòng 272). Vì vậy, một run tạo ở v1, nếu chạy tiếp sau khi deploy v2, sẽ dùng prompt của v2 với state và item của v1.
- `GET /workflow/definition?version=` đọc được mọi version đã có.
- `DATA_SHAPE.md` mục 11, câu 8 để mở việc project có ghim version hay không.

## 3. Phương án

| Phương án | Mô tả | Ưu | Nhược |
|---|---|---|---|
| V1. Ghim mọi thành phần theo run | Run chạy đến hết với definition, prompt, tool và model của lúc bắt đầu | Kết quả tái lập được; eval so sánh được | Code phải chạy được mọi version còn run đang dở |
| V2. Luôn dùng bản mới | Như hiện tại | Đơn giản | Run giữa chừng đổi hành vi; trace không giải thích được |
| V3. Hủy run cũ khi deploy | Run dở bị đánh `failed` | Code chỉ cần hỗ trợ bản mới | Người dùng mất review đang chờ |
| V4. Ghim, cho chuyển ở safe point | Như V1, và run được chuyển sang version mới tại safe point khi qua kiểm tra tương thích và người dùng đồng ý | Kết hợp ưu điểm của V1 và V2 | Thêm thao tác chuyển và kiểm tra tương thích |

## 4. Quyết định đề xuất

Nhóm đề xuất chọn V1 (ghim mọi thành phần theo run). `nfr:old-runs` chỉ yêu cầu run cũ hiển thị đúng các bước của version mà run đó đã dùng; không yêu cầu nào đòi chuyển một run đang dở sang version mới, nên thao tác chuyển của V4 không làm ở đợt này (mục 6). Vì definition là dữ liệu bất biến, giữ file cũ không tốn gì; phần cần làm là để code đọc version của run thay vì version hiện tại.

- Definition, prompt, mô tả tool: ghim theo `runs.workflow_version`.
- Model: khi tạo run, resolve model của từng role từ `models.yaml` và lưu vào `run_config_json`. Đổi `models.yaml` chỉ ảnh hưởng run mới.
- Code: hỗ trợ một cửa sổ version definition, `SUPPORTED_DEFINITION_VERSIONS` (thấp nhất và hiện tại) trong settings. Run có version ngoài cửa sổ không chạy tiếp được: run trả `definition_unsupported`, vẫn xem được, và người dùng hủy nó rồi bắt đầu run mới. Trước khi nâng mức thấp nhất của cửa sổ, nhóm kiểm tra rằng không còn run dở nào ở version bị bỏ.
- Project không ghim version: mỗi run ghim version của nó; run mới dùng version mới nhất. Đây là câu trả lời đề xuất cho câu 8 ở `DATA_SHAPE.md` mục 11.

## 5. Luật cho từng loại version

| Loại | Luật | Pattern |
|---|---|---|
| Definition | Version mới xóa kind hoặc link type đang dùng phải khai báo `migrations` từ version trước: đổi sang kind khác hoặc đánh `archived`. Test CI so hai version kế nhau và báo lỗi nếu thiếu | Versioned schema |
| Prompt và tool | Đổi nội dung là file version mới; file cũ không sửa sau khi có run dùng nó | Immutable artifact |
| Model | Resolve khi tạo run; span `llm` ghi model thực dùng | Snapshot cấu hình |
| State trong checkpoint | Channel có `state_schema_version`. Thêm field có giá trị mặc định là tương thích; xóa hoặc đổi nghĩa một field cần hàm upcaster `v<n>_to_v<n+1>`, chạy theo chuỗi khi đọc checkpoint | Upcaster (event sourcing) |
| Schema của DB | Expand và contract: thêm cột có thể null, deploy, backfill, rồi bỏ cột cũ ở một PR sau. Không đổi tên cột trong một bước. Cần khi API và worker chạy hai bản code khác nhau trong lúc deploy ([migration plan](08-migration-plan.md) PR 8.4) | Parallel change |
| Content schema của item | Giữ schema conversion hiện có | |

## 6. Hướng mở rộng: chuyển run sang version mới

Hướng này không làm ở đợt này. Khi cần cho run đang dở dùng version mới (V4), thao tác chuyển được dựng trên các phần đã có của V1 mà không phải đổi các phần đó:

- Chỉ chuyển ở safe point ([target architecture](07-target-architecture.md) mục 6.1), khi run đang `interrupted` hoặc giữa hai bước.
- Kiểm tra tương thích dùng lại `migrations` của definition (mục 5) và upcaster của state: node hiện tại của run có trong version mới, mọi kind và link type đang dùng có trong version mới hoặc có mapping, state đọc được qua upcaster.
- Việc chuyển chạy trong một transaction: áp `migrations` cho item, đổi `runs.workflow_version`, ghi một event của run, ghi checkpoint với state đã upcast.
- Phần thêm khi làm: một API cho thao tác chuyển, mã lỗi khi không tương thích ([error codes](18-error-codes.md)), và nút trên giao diện.

## 7. Kiểm thử

| Test | Nội dung |
|---|---|
| Ghim prompt | Run tạo ở version n, deploy n+1, bước kế tiếp gửi prompt của n (snapshot) |
| Đọc checkpoint cũ | Fixture checkpoint của mỗi `state_schema_version` còn hỗ trợ được đọc và upcast |
| Migrations của definition | So từng cặp version kế nhau; kind bị xóa phải có mapping |
| Ngoài cửa sổ | Run ngoài cửa sổ không chạy tiếp, trả `definition_unsupported` |

## 8. Kế hoạch

| Việc | PR gom ([migration plan](08-migration-plan.md) mục 2A) |
|---|---|
| Node đọc definition và prompt theo version của run; resolve model khi tạo run | G12 (sửa lỗi hành vi, có test ghim prompt) |
| `SUPPORTED_DEFINITION_VERSIONS`, test migrations của definition | G23 role spec |
| `state_schema_version`, upcaster, fixture checkpoint | G28 checkpointer |
| Quy ước expand và contract cho migration | G1, ghi trong `backend/CONTRIBUTING.md` |
