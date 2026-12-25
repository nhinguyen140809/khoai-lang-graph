# Chiến lược kiểm thử cho đợt migrate backend

- **Loại tài liệu:** quy ước.
- **Nội dung:** cách viết test trước khi sửa code (TDD) trong đợt migrate: vị trí file test, cách đặt tên, cách tách case khỏi test, cách viết test cho target behavior chưa cài đặt, và lint kiểm tra các quy ước đó.
- **Liên quan:** kết quả rà soát 453 test hiện có và các case lấy từ PR #122, #123 nằm ở [test audit](10-test-audit.md).
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Nguyên tắc](#1-nguyên-tắc)
- [2. Các mức test](#2-các-mức-test)
- [3. Vị trí của file test](#3-vị-trí-của-file-test)
- [4. Đặt tên](#4-đặt-tên)
- [5. Test theo bảng case](#5-test-theo-bảng-case)
- [6. Target behavior chưa cài đặt](#6-target-behavior-chưa-cài-đặt)
- [7. Lint của quy ước](#7-lint-của-quy-ước)
- [8. Quy trình TDD cho một PR migrate](#8-quy-trình-tdd-cho-một-pr-migrate)
- [9. Bản thử đã làm](#9-bản-thử-đã-làm)
- [10. Checklist](#10-checklist)

---

## 1. Nguyên tắc

1. **Kết quả mong đợi lấy từ thiết kế, không lấy từ code.** Nguồn theo thứ tự ưu tiên: FR và NFR của report (chương 4), luật toàn vẹn của [`DATA_SHAPE.md`](../../DATA_SHAPE.md) mục 8, [`runtime.md`](../runtime.md), [`API.md`](../../API.md), issue có mục "Intended design", rồi các tài liệu thiết kế của thư mục này. Khi code và thiết kế khác nhau, test viết theo thiết kế và đánh dấu chưa cài đặt (mục 6).
2. **Giữ case, xét lại kết quả.** Một case cũ mô tả một tình huống có thật; case được giữ. Giá trị mong đợi của case được đối chiếu lại với nguồn ở nguyên tắc 1. Khi giá trị cũ sai, sửa giá trị và đánh dấu chưa cài đặt, không xóa case.
3. **Test qua interface công khai của thành phần sẽ còn lại.** Hàm private sẽ bị xóa trong đợt migrate (ví dụ `nodes._normalized_check`, `nodes._link_each`) không phải nơi giữ case lâu dài. Case của chúng chuyển lên mức của target component (`ChangeSet`, store, role) khi thành phần đó có.
4. **Một test kiểm tra một hành vi.** Tên test là một câu mô tả hành vi; test có nhiều biến thể dùng bảng case (mục 5).
5. **Mọi test chạy không cần mạng và không cần model thật** (NFR `simulated` của report): model là `support/fake_llm.py`, search là `support/fake_search.py`. Test với model thật thuộc evaluation harness (`06-evaluation-loop.md`), không thuộc test suite.

## 2. Các mức test

| Mức | Kiểm tra gì | Công cụ | Thư mục hoặc tiền tố hiện tại | Tốc độ |
|---|---|---|---|---|
| Unit | Một hàm hoặc class thuần: luật domain, render, parser, helper | pytest, bảng case | `test_<module>.py`, ví dụ `test_links.py`, `test_rules.py` | ms |
| Contract | Hai cài đặt của một interface cho cùng kết quả (`DatabaseStateStore` và `MemoryStateStore`; `SqlEntryLookup` và `InMemoryEntryLookup`) | một bộ test chạy trên mỗi cài đặt qua fixture có tham số | `test_contract_<interface>.py` (chưa có) | ms đến s |
| Store | Đường ghi vào DB và luật toàn vẹn của nó | SQLite trong bộ nhớ hoặc file, `file_app` | `test_store_<subject>.py` | s |
| Workflow | Graph chạy với fake model: thứ tự bước, routing, quote, link | `fake_llm`, `InMemoryStepResults` (giữ `StepResult` của từng bước và một `ChangeSet` trên dữ liệu trong bộ nhớ, cùng luật với app) | `test_workflow*.py` | s |
| API | Hợp đồng HTTP: status, code lỗi, quyền, idempotency, stream | `httpx.AsyncClient` trên app, `seeded_run` | `test_api_<feature>.py` | s |
| Migration | Alembic lên và xuống | `test_migrations.py` | | s |
| Eval | Chất lượng output với model thật | evaluation harness | `research/` ở gốc repo, cạnh `backend/` (giai đoạn 2) | phút, có chi phí |

Test ở mức thấp nhất đủ để thấy hành vi: luật của link kiểm tra ở unit, việc store gọi luật đó kiểm tra ở mức store, việc agent nhận lỗi và sửa kiểm tra ở workflow.

## 3. Vị trí của file test

### 3.1 Các phương án

| Phương án | Ví dụ | Ưu điểm | Nhược điểm |
|---|---|---|---|
| A. Cây `tests/` riêng, phẳng (hiện tại) | `backend/tests/test_links.py` | Đơn giản; code test không lẫn vào package | 47 file một cấp, khó thấy test nào thuộc module nào; khi module dời ở giai đoạn 8, test không dời theo |
| B. Cây `tests/` riêng, lặp lại cấu trúc của `src/` | `backend/tests/modules/artifacts/domain/test_change_set.py` | Bố cục pytest khuyến nghị cho `src` layout; thấy ngay test của module | Mỗi lần dời module phải dời hai cây song song |
| C. Thư mục `tests/` trong từng package, cạnh code | `src/khoailanggraph/modules/artifacts/domain/tests/test_change_set.py` | Giống `__tests__/` của frontend; module mang test theo khi dời; hợp modular monolith | Test nằm trong package được build; cần loại khỏi wheel; cần luật import để code sản phẩm không import test |

Python không dùng tên `__tests__`. Thư mục dấu gạch dưới kép là quy ước của Jest; trong Python, tên có dạng `__x__` dành cho tên đặc biệt của ngôn ngữ. Tên tương ứng là `tests/`.

### 3.2 Đề xuất

- **Target design (giai đoạn 8):** phương án C cho unit test và contract test của một module: `modules/<module>/<layer>/tests/`. Test ở mức store, workflow, API, migration vẫn ở cây `backend/tests/` theo mức (`tests/api/`, `tests/workflow/`, `tests/store/`), vì chúng liên quan đến nhiều module.
- **Cấu hình kèm theo C:**
  - pytest: `testpaths = ["tests", "src"]` và `addopts = "--import-mode=importlib"` (chế độ import mà tài liệu pytest khuyến nghị cho dự án mới, không cần `__init__.py` trong thư mục test).
  - Build: loại `**/tests/**` khỏi wheel (`[tool.hatch.build.targets.wheel] exclude`).
  - import-linter: contract `forbidden` để `khoailanggraph` không import `khoailanggraph.**.tests` và `support`.
- **Trong giai đoạn chuyển tiếp:** không dời hàng loạt 47 file hiện có. Test của package mới (`shared/agents`, `shared/observability`, `ChangeSet`) đặt theo C ngay khi package được tạo. Test cũ dời bằng `git mv` cùng PR dời code của nó ở giai đoạn 8, khi đó tên file đổi theo mục 4.

## 4. Đặt tên

| Loại file | Tên | Ví dụ |
|---|---|---|
| Unit test của một module | `test_<module được test>.py` | `test_links.py` cho `modules/artifacts/domain/links.py` |
| Test ở mức store, API, workflow | `test_<mức>_<chủ đề>.py`, mức là `store`, `api`, `workflow`, `contract` | `test_store_links.py`, `test_api_documents.py` |
| Bảng case của một test | `<tên của test bỏ tiền tố test_>_cases.py`, đặt cạnh test | `links_cases.py` cạnh `test_links.py` |
| Bảng case dùng chung cho nhiều test | `<chủ đề>_cases.py` trong `support/` | `support/quote_cases.py` |
| Helper, fake, fixture dùng chung | tên theo vai trò, không bắt đầu bằng `test_`, trong `support/` | `support/fake_llm.py`, `support/params.py` |
| Fixture của pytest | `conftest.py` | |
| Hàm test | `test_<câu mô tả hành vi>`, viết như câu khẳng định | `test_an_agent_cannot_close_a_loop_of_an_acyclic_link_type` |
| Id của case | trường `name` của case, là một cụm danh từ hoặc câu ngắn | `"two requirements that depend on each other"` |

Python không import được module có dấu chấm trong tên, nên dạng `<x>.data.ts` của frontend không chuyển sang được (`links.data.py` không import được). Hậu tố `_cases` đã có sẵn trong repo (`support/quote_cases.py`, `support/outline_cases.py`) nên được giữ. Tên `_cases.py` không bắt đầu bằng `test_`, nên pytest không thu nó làm file test.

## 5. Test theo bảng case

### 5.1 Cấu trúc

- Bảng case là một list các `dataclass(frozen=True)` trong file `_cases.py`. Mỗi case có `name`, các giá trị vào, giá trị mong đợi và `pending: str | None` (mục 6).
- Test nhận một case qua `@pytest.mark.parametrize("case", as_params(CASES))`. Hàm `as_params` (`backend/tests/support/params.py`) đặt id của test bằng `case.name` và gắn `xfail(strict=True)` cho case có `pending`.
- Dataclass thay cho dict hay YAML vì mypy kiểm tra được kiểu, IDE tìm được nơi dùng, và giá trị có thể là object Python (ví dụ content của item).
- YAML hoặc JSON chỉ dùng khi case được đọc ngoài Python: task set của evaluation harness (`06-evaluation-loop.md`), file mẫu dùng chung với frontend.

```python
# links_cases.py
@dataclass(frozen=True)
class CycleCase:
    name: str
    links: tuple[tuple[str, str, str], ...]
    link_type: str
    loops: bool
    pending: str | None = None

CYCLE_CASES = [
    CycleCase("two requirements that depend on each other",
              (("REQ-001", "REQ-002", "depends_on"), ("REQ-002", "REQ-001", "depends_on")),
              "depends_on", loops=True),
    ...
]

# test_links.py
@pytest.mark.parametrize("case", as_params(CYCLE_CASES))
def test_links_of_one_type_that_come_back_to_an_item_close_a_loop(case: CycleCase) -> None:
    assert has_cycle(case.links, case.link_type) is case.loops
```

### 5.2 Khi nào dùng bảng case

- Dùng khi cùng một hành vi có từ ba biến thể trở lên và các biến thể chỉ khác dữ liệu: luật domain, parser, render, ánh xạ giá trị, mã lỗi của API.
- Không dùng khi mỗi biến thể cần bước chuẩn bị riêng hoặc assert riêng; khi đó viết test riêng, vì một bảng có nhánh `if` trong test làm test khó đọc.
- Một bảng case có thể chạy ở nhiều mức: cùng `CYCLE_CASES` kiểm tra hàm thuần `has_cycle`, và một phần của nó kiểm tra store (`test_store_links.py`).

## 6. Target behavior chưa cài đặt

- Case của hành vi đúng theo thiết kế nhưng chưa có trong code đặt `pending="<lý do hoặc #issue>"`. `as_params` biến nó thành `xfail(strict=True)`.
- Khi chạy suite, case pending vẫn chạy thật và được báo `XFAIL`. Khi code được sửa và case qua, pytest báo `XPASS(strict)` và suite đỏ. Người sửa code xóa `pending` trong cùng PR, nên không còn case nào được đánh dấu sai trạng thái.
- Test không theo bảng case dùng trực tiếp `@pytest.mark.xfail(strict=True, reason="#136")`.
- Không dùng `pytest.mark.skip` cho hành vi chưa cài đặt: test bị skip không chạy, nên không biết khi nào hành vi đã có.
- Trước khi đánh dấu pending, chạy case với `--runxfail` để chắc rằng nó hỏng vì đúng lý do (assert về hành vi), không hỏng vì lỗi chuẩn bị dữ liệu.
- Lệnh xem các hành vi còn thiếu: `uv run pytest -rx -q | grep XFAIL`.

## 7. Lint của quy ước

| Luật | Cách kiểm tra | Ở đâu |
|---|---|---|
| File cạnh test là `test_*.py` hoặc `*_cases.py` (ngoài `conftest.py`, `__init__.py`) | test đọc tên file | `backend/tests/test_layout.py` |
| Mỗi `*_cases.py` được ít nhất một test import | test phân tích import bằng `ast` | `backend/tests/test_layout.py` |
| File trong `support/` không bắt đầu bằng `test_` | test đọc tên file | `backend/tests/test_layout.py` |
| Tên module hợp lệ | ruff `N999` (đã bật qua nhóm `N`) | `backend/pyproject.toml` |
| Code sản phẩm không import test (khi theo phương án C) | contract `forbidden` của import-linter | `backend/pyproject.toml`, thêm cùng package đầu tiên có `tests/` |
| Unit test trong `<package>/tests/` có module cùng tên ở package cha (khi theo phương án C) | thêm vào `test_layout.py` khi có thư mục đầu tiên | `backend/tests/test_layout.py` |

Luật được viết thành test thay cho hook của pre-commit, vì repo chưa dùng pre-commit và CI đã chạy pytest, nên luật chạy ở mọi nơi test chạy mà không thêm công cụ. Hook `name-tests-test` của `pre-commit-hooks` kiểm tra được luật đầu tiên nhưng không kiểm tra được luật import của bảng case.

## 8. Quy trình TDD cho một PR migrate

1. Đọc FR, NFR, luật toàn vẹn và issue liên quan đến phần sắp sửa; ghi nguồn trong docstring của file test hoặc bảng case bằng lời (không ghi mã yêu cầu trong code).
2. Lấy các case hiện có của phần đó theo [`10-test-audit.md`](10-test-audit.md): giữ case, sửa giá trị mong đợi sai, thêm case còn thiếu (kể cả case từ PR #122, #123 được chọn).
3. Chạy với `--runxfail`: mọi case mới phải đỏ vì đúng lý do.
4. Đánh dấu pending cho case chưa cài đặt; commit test riêng (`test: ...`) để reviewer đọc target behavior trước code.
5. Sửa code cho tới khi case qua; xóa `pending` của case đã qua; commit (`fix:`, `refactor:` hay `feat:`).
6. Chạy test của thư mục bị thay đổi, ruff và mypy trên file đổi; suite đầy đủ chạy ở CI.

## 9. Bản thử đã làm

Trong đợt này, quy ước được làm thử trên luật link; chưa commit.

| File | Nội dung |
|---|---|
| `backend/tests/support/params.py` | `as_params`: bảng case thành tham số, case pending thành `xfail(strict=True)` |
| `backend/tests/test_params.py` | Test của `as_params` |
| `backend/tests/links_cases.py` | 11 case cặp kind của link type, 7 case vòng của link; giá trị lấy từ bảng link type của `DATA_SHAPE.md` và luật "No cycle" |
| `backend/tests/test_links.py` | Test theo bảng của `link_pair_allowed` và `has_cycle`; thay hai test `test_pairs_of_the_definition` và `test_derived_from_chains_may_not_cycle` của `test_rules.py` (giữ 7 case cũ, thêm 11 case) |
| `backend/tests/test_store_links.py` | Target behavior: store từ chối link của agent khép vòng `depends_on` hoặc `supersedes`. Hai case pending; chạy với `--runxfail` thấy `DID NOT RAISE IntegrityError`, tức đường ghi của agent (`SqlArtifactSink.add_link`) không kiểm tra vòng, còn đường sửa tay (`features/artifacts/editing.py`) có kiểm tra |
| `backend/tests/test_layout.py` | Ba luật đặt tên của mục 7; đã thử với file đặt sai tên, cả ba luật đều báo lỗi |

## 10. Checklist

- [ ] Giá trị mong đợi của mỗi case có nguồn ở mục 1, nguyên tắc 1.
- [ ] Case cũ được giữ; giá trị sai được sửa và đánh dấu pending, không bị xóa.
- [ ] Case pending đỏ vì đúng lý do khi chạy với `--runxfail`.
- [ ] Không có `skip` cho hành vi chưa cài đặt.
- [ ] Tên file và vị trí theo mục 3 và 4; `test_layout.py` qua.
- [ ] Test không gọi mạng và không gọi model thật.
- [ ] PR sửa code xóa `pending` của case đã qua.
