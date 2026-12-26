# Kế hoạch scale và worker cho run của workflow

Ghi chú làm việc ngày 2026-12-04, để viết phần design của report (chương 5) và lập kế hoạch
đợt phát triển sau. Đây là bản nháp của riêng nhóm, chưa được duyệt chung.

## Hiện trạng

Cập nhật ngày 2026-12-20. Nấc 3 đã có trong code: run và câu trả lời của assistant chạy trong các
process worker, trên Postgres, và worker khác chạy tiếp khi một worker dừng. Biến `RUN_EXECUTION`
chọn nơi chạy:

- `worker`: giá trị trong Docker Compose, tương ứng nấc 3.
- `background`: giá trị mặc định khi chạy API ngoài Docker, tương ứng nấc 1. Run chạy trên một thread
  của process API. Khi process dừng, run đang ở giữa một bước chuyển sang `failed` và người dùng bấm
  retry.
- `inline`: chạy ngay trong request, dùng cho test và script.

SQLite chỉ cho một writer tại một thời điểm, nên nhiều run song song trên cùng một file sẽ chờ lock
của nhau. SQLite được giữ cho phát triển và test; nhiều worker cần Postgres.

## Thang scale

| Nấc | Mô hình | Điều kiện cần | Ghi chú |
|---|---|---|---|
| 1 (đã có) | Thread trong process API | - | đủ cho phạm vi demo và thí nghiệm của capstone |
| 2 (đã có) | Một worker process riêng, vẫn một monolith, một DB | API chỉ ghi run vào DB và enqueue; worker dựng lại object graph bằng cùng composition root và walk run | gần như miễn phí nhờ state lưu sau từng bước |
| 3 (ĐÍCH, đã có) | Nhiều worker process + Postgres | claiming run giữa các worker; đổi engine sang Postgres | SQLite không chịu nổi nhiều writer |
| 4 | LangSmith Agent Server | hạ tầng Postgres + Redis riêng, runtime ngoài quyền kiểm soát của nhóm | "mua thay build", chỉ cân nhắc khi nhóm thôi tự sở hữu phần thực thi |

Đích chọn: nấc 3. Nấc 4 không nằm trong kế hoạch, chỉ ghi lại để có cơ sở so sánh khi trả lời
hội đồng.

## Thiết kế ở nấc 3

Cập nhật ngày 2026-12-19. Bản trước cho worker claim trực tiếp trên bảng `runs`. Bản này dùng
một bảng `jobs` riêng, để worker không phụ thuộc vào model, trạng thái và logic của run.

### Nguyên tắc tách

1. Package worker không import `features`, `agents`, `domain` và không nhắc đến run. Một contract
   của import-linter kiểm tra điều này.
2. Worker chỉ biết một job gồm `kind` và `payload`. Feature đăng ký một handler cho mỗi `kind`.
3. Feature không biết job được thực thi ở thread hay ở process khác. Feature chỉ gọi `enqueue`.
4. Trạng thái của job (đang chờ, đang thực thi) tách khỏi trạng thái của run (`queued`,
   `interrupted`, `succeeded`). Đổi trạng thái của run không làm đổi worker.

### Thành phần

| Thành phần | Vị trí | Trách nhiệm | Biết về run |
|---|---|---|---|
| `JobQueue` (interface) | `platform/jobs` | `enqueue`, `claim`, `renew`, `complete`, `release` | Không |
| `SqlJobQueue` | `platform/jobs` | Cài `JobQueue` trên bảng `jobs`, dùng chung cho SQLite và Postgres | Không |
| `Worker` | `platform/jobs` | Vòng lặp claim, giới hạn số job song song, gia hạn lease, dừng khi nhận SIGTERM | Không |
| Handler của run | `features/runs` | Nhận `payload`, gọi `RunWalker`; khi job được giao lại thì tiếp tục run từ bước bị mất | Có |
| `worker.py` (entry point) | gốc package, cạnh `main.py` | Mở engine, đăng ký handler, chạy `Worker` | Chỉ đăng ký |

Bảng `jobs`: `id`, `kind`, `payload_json`, `status`, `attempt`, `failures`, `last_error`,
`lease_owner`, `lease_expires_at`, `available_at`, `created_at`. Bảng `runs` không thêm cột nào.
`attempt` tăng ở mỗi lần claim và chỉ dùng để nhận ra worker cũ. `failures` đếm các lần kết thúc mà
không có kết quả; việc trả job lại queue khi dừng có kế hoạch không được tính. Job hoàn thành bị xóa
khỏi bảng, job bị bỏ hẳn được giữ lại với `last_error`.

Phần code chính mà worker chạm tới gồm ba chỗ:

- `background.commit_and_start`: enqueue thay cho việc mở thread, khi `RUN_EXECUTION=worker`;
- `RunWalker`: handler gọi vào, đưa thêm hàm kiểm tra claim và hàm enqueue run kế tiếp;
- `recover_runs`: chỉ API ở chế độ thread mới gọi. Phần hoàn tác một bước bị mất được tách thành
  hàm dùng chung cho handler.

Khi executor được tách thành Runs và Execution, chỉ handler cần sửa theo.

### Cách hoạt động

- **Enqueue trong cùng transaction.** Job được ghi cùng transaction với run, nên không có run
  `queued` thiếu job. Đây là lý do queue nằm trong cùng database thay cho Redis. Id của interrupt
  nằm trong `payload`, nên việc chạy tiếp sau review không còn phụ thuộc vào bộ nhớ của API.
- **Claim.** Một câu `UPDATE ... RETURNING` chọn job cũ nhất đang chờ và tăng `attempt`. Trên
  Postgres, câu chọn có thêm `FOR UPDATE SKIP LOCKED` để các worker không chờ nhau. SQLAlchemy bỏ
  qua mệnh đề này trên SQLite, nên chỉ có một bản code.
- **Lease.** Job đang thực thi có hạn `lease_expires_at`, worker gia hạn đều đặn từ một thread
  riêng. Lease hết hạn thì worker khác được claim lại; không cần một process quét riêng. Thời
  điểm so sánh lấy từ database để không phụ thuộc đồng hồ của từng máy.
- **Chặn worker cũ ghi tiếp.** Một worker bị treo có thể hoạt động lại sau khi job đã giao cho
  worker khác. Mỗi lần commit của run kiểm tra `attempt` của job trong cùng transaction; nếu
  `attempt` đã tăng thì transaction bị hủy. Phép kiểm được gắn vào session qua sự kiện
  `before_commit`, nên `RunWalker` không cần biết đến job.
- **Giới hạn số lần giao lại.** Quá số lần cho phép thì worker gọi handler báo thất bại, và run
  chuyển sang `failed` với một mã lỗi nêu rõ nguyên nhân.
- **Dừng có kế hoạch.** Khi nhận SIGTERM, worker ngừng claim và chờ các job đang thực thi trong
  một khoảng giới hạn. Job chưa xong được trả lại queue.

### Chạy tiếp một run khi worker dừng đột ngột

State được lưu sau từng bước, và nút retry đã nạp state của bước trước, hoàn tác phần ghi dở và
giao lại tin nhắn. Handler dùng lại các phần đó trên cùng một run, nên không cần checkpointer của
LangGraph trước. Các điểm phải xử lý:

| Điểm | Cách xử lý |
|---|---|
| Bước bị mất không có state, nên `_step_before` của bước kế tiếp trả về state rỗng | Bỏ qua các bước bị mất khi tìm bước trước |
| Trang web đã nhận một phần text của bước bị mất | Ghi event `node_end` với trạng thái `failed` cho bước đó trước khi bước chạy lại |
| Dừng giữa lúc nạp câu trả lời của review và lúc bắt đầu bước kế tiếp | Nạp câu trả lời và tạo bước trong cùng transaction, để directive không bị tạo hai lần. State có câu trả lời được lưu lại vào bước review |
| API ghi event `done` khi hủy run, cùng lúc worker ghi event | API ghi event trong một transaction riêng; khi trùng `sequence` thì ghi lại với số kế tiếp |
| Phần đã gọi model trong bước bị mất | Chạy lại từ đầu bước; chi phí của các lần gọi model đã xong vẫn được tính vào run |

### Postgres và migration

- Dùng chung một chuỗi migration cho SQLite và Postgres. Ngày 2026-12-19, cả 15 migration và toàn
  bộ test của backend đã chạy qua trên Postgres 18. CI có một job chạy lại phần này.
- Các transaction đánh số trong một thread hoặc kết thúc một run phải khóa dòng của thread trước
  (`lock_thread`). Nếu không theo cùng một thứ tự, hai transaction có thể chờ nhau và Postgres hủy
  một trong hai. Handler của worker phải giữ quy tắc này.
- Kết nối tới Postgres luôn đặt múi giờ UTC, vì các cột thời gian không lưu múi giờ.
- Dữ liệu trong file SQLite hiện có không tự chuyển sang Postgres. Nếu cần giữ, phải có một script
  chép dữ liệu riêng.

### Phương án không chọn

| Phương án | Lý do |
|---|---|
| Claim trực tiếp trên bảng `runs` | Ít bảng hơn, nhưng worker phải sửa theo mỗi thay đổi của run và không dùng được cho việc khác như export |
| Procrastinate | Chỉ chạy trên Postgres, nên mất chế độ SQLite cho phát triển và test. Có thể thay `SqlJobQueue` sau này vì cùng interface |
| DBOS | Tự lưu state của workflow, trùng với state của run và LangGraph |
| Celery, Dramatiq | Cần thêm Redis hoặc RabbitMQ, và không enqueue được trong transaction của database |

### Thứ tự làm

1. `build/backend/postgres` (đã xong): driver, service `db` trong compose, bước chạy migration, job CI.
2. `feat/backend/job-worker` (đã có code): `platform/jobs`, migration của bảng `jobs`, test với một handler giả.
   Branch này không sửa file nào của run.
3. `feat/backend/run-worker` (đã có code): handler của run, `RUN_EXECUTION=worker`, service `worker` trong
   compose, và việc chạy tiếp sau khi worker dừng đột ngột.

Compose mặc định chạy bằng worker. Khi chạy API riêng ngoài Docker, `RUN_EXECUTION` mặc định là
`background` (trên thread của API), nên không cần mở thêm process worker.

Kiểm chứng ngày 2026-12-19, với model giả: dừng worker sau từng commit của một run (166 thời điểm)
đều cho cùng kết quả với run không bị gián đoạn. Trên Postgres với hai process worker, 5 lần dừng
worker và 22 lần hủy (12 run, 10 lượt của assistant) không để lại run hay job nào bị kẹt và không
gây deadlock.

Kiểm chứng với model thật cùng ngày: assistant trả lời qua worker trong 4 đến 6 giây. Khi worker bị
dừng giữa bước `stakeholder_miner`, worker mới nhận lại run và chạy lại bước đó, và chi phí của run
bằng tổng chi phí các bước, gồm cả bước bị mất. Run chưa chạy được đến hết vì gateway của model trả về
lỗi 503 ở bước này.

Câu trả lời của assistant là loại job thứ hai (`assistant_turn`), có số chỗ chạy riêng
(`WORKER_MAX_ASSISTANT_TURNS`) để các run dài không chiếm chỗ của câu hỏi ngắn. Việc xóa file đã lưu của một project bị xóa là hai loại job nữa (`delete_document_files`, `delete_export_files`), có chung số chỗ chạy `WORKER_MAX_FILE_DELETIONS`. Usage được lưu ngay
sau mỗi lần gọi model, nên chi phí của run gồm cả bước bị mất; chỉ lần gọi bị ngắt giữa chừng là
không có số liệu.

Rate limit phải được quyết định trước khi request được nhận, nên phần này không chuyển sang worker. Khi
có nhiều process API, các process đếm chung trong bảng `rate_limits` của database
(`RATE_LIMIT_STORE=database`). Mặc định mỗi process đếm trong bộ nhớ của nó.

Giới hạn còn lại: khi worker dừng có kế hoạch,
bước chưa xong trong `WORKER_SHUTDOWN_TIMEOUT` bị chạy lại từ đầu.

Hai giới hạn khác chưa được xử lý:

- **File nằm trên ổ đĩa.** File upload và file export được ghi vào một thư mục, không nằm trong
  database. Trong Compose, các service dùng chung một volume. Khi chạy API trên nhiều máy, cần một nơi
  lưu chung như object storage.
- **Không chia lượt theo người dùng.** Job được claim theo thứ tự thời gian, và số chỗ chạy chỉ được
  giới hạn theo loại job. Một người dùng có nhiều run ở nhiều project có thể chiếm hết chỗ chạy, và
  run của người khác phải chờ.

## Các quyết định liên quan còn mở

- Issue #131 (run state tự lưu hay checkpointer của LangGraph): cả hai đường đều tương
  thích với worker, vì SqliteSaver/PostgresSaver cũng resume được cross-process theo
  thread_id. Quyết định này chọn phần code nào sở hữu việc resume, không chặn đường scale.
- Note `langgraph-comparison` của report: khi scale là yêu cầu thật, bảng so sánh framework
  đang thiếu tiêu chí "chạy ở đâu". Hướng đề xuất: nhóm xác nhận runtime tự sở hữu by design.

## Phần report tương ứng

- Chương 2, "Role and Limitations" của LangGraph: giữ nguyên câu limitation về version
  churn; nó được resolve bằng thiết kế ở chương 5 chứ không phải xóa đi.
- Chương 5 (System Design): vẽ kiến trúc thực thi đích: process API + worker pool + DB
  Postgres, state sau từng bước, claiming. Phần này đã được implement và chạy bằng Docker
  Compose, nên có thể mô tả như đã có.
- Chương 7 (next-phase plan): việc triển khai worker và Postgres không còn là mục của đợt sau.
  Các mục còn lại là hai giới hạn chưa được xử lý ở trên.
- Bảng trong 3.7 (limitations) không cần đổi vì scale không phải limitation của approach.
