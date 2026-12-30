# 22. Tìm item theo từ khóa

- **Nội dung:** thiết kế tool `entries_search` để mọi agent chạy loop tìm được item bằng truy vấn, cách assistant và HTTP API dùng chung một cách tìm, các class và layer, và phần refactor cần làm trước để thêm tool mới mà không phải sửa nhiều nơi.
- **Trạng thái:** bản nháp, chờ nhóm duyệt. Chưa có code. Mục [Quyết định chờ nhóm](#11-quyết-định-chờ-nhóm) liệt kê phần còn mở.
- **Ngày:** 2026-12-29.

## Mục lục

1. [Hiện trạng](#1-hiện-trạng)
2. [Yêu cầu](#2-yêu-cầu)
3. [Căn cứ](#3-căn-cứ)
4. [Phương án cho cách khớp](#4-phương-án-cho-cách-khớp)
5. [Thiết kế tool](#5-thiết-kế-tool)
6. [Class và layer](#6-class-và-layer)
7. [Mức dễ mở rộng của code hiện tại](#7-mức-dễ-mở-rộng-của-code-hiện-tại)
8. [Refactor trước khi thêm tính năng](#8-refactor-trước-khi-thêm-tính-năng)
9. [Kế hoạch PR](#9-kế-hoạch-pr)
10. [Kiểm thử](#10-kiểm-thử)
11. [Quyết định chờ nhóm](#11-quyết-định-chờ-nhóm)
12. [Checklist](#12-checklist)
13. [Phản biện bản đầu](#13-phản-biện-bản-đầu)

## 1. Hiện trạng

Kết quả đọc code trên `main` (`92fe3d05d`), ngày 2026-12-29.

| Nơi tìm | Code | Cách khớp | Hạn chế |
|---|---|---|---|
| HTTP `GET /projects/{project_id}/items?q=` | `artifacts/infrastructure/views/artifact_queries.py` `search_project_items`, `item_views.py` `matches` | Đọc mọi item live của project, rồi lọc trong Python bằng substring trên key và JSON của content, không phân biệt hoa thường | Không có thứ hạng, kết quả xếp theo key. Không tách từ, nên "tai khoan" không tìm ra "tài khoản" |
| Tool `search_items` của assistant | `assistant/infrastructure/tools/reads.py` | Substring như trên | Chỉ lọc trong `assistant_read_max_searched_items` item thay đổi gần nhất, nên item cũ hơn không bao giờ được tìm thấy. Không lọc theo kind, không có đoạn trích |
| Tool `transcript_search` của workflow | `workflow/requirements_graph/tools/transcript_tools.py` | Substring trên field `content` của message phỏng vấn | Chỉ tìm trong transcript |
| Agent của workflow tìm item | Không có | Chỉ đọc qua `entries_overview`, `entries_list` (từng trang theo kind), `entries_read` (theo key), `entries_trace` | Agent phải đọc lần lượt từng trang để tìm một item theo nội dung |

[03 Tools design](03-tools-design.md) mục 5.1 đã có một dòng cho `entries_search` (`query`, `kinds?`, `limit`, trả về item có chứa cụm từ kèm đoạn trích), nhưng chưa nói cách khớp, cách xếp hạng và nơi đặt code. Bảng phân tool cho từng role trong mục 6 của tài liệu đó cũng chưa có tool này.

Các số liệu liên quan:

- Một project trong bộ eval ngày 2026-12-28 có từ 184 đến 263 item, kể cả message phỏng vấn (đếm trên `r1.json` của 9 case trong `research/evals/experiments/2026-12-28-create-agent-loops/runs/baseline/`).
- JSON của content dài trung bình khoảng 600 ký tự một item; persona dài nhất, khoảng 6.000 ký tự (case `food-bank`, `r1.json`).
- Test và môi trường dev chạy SQLite (`tests/conftest.py`, `shared/database/db.py`), còn production chạy PostgreSQL có pgvector.
- Một bước của workflow đọc item qua `StagedEntryReader`: phần đã lưu cộng với thay đổi của bước chưa được lưu. Thay đổi đó chỉ nằm trong bộ nhớ cho tới transaction cuối của bước (A2 của [07](07-target-architecture.md)).

## 2. Yêu cầu

| # | Yêu cầu | Tiêu chí kiểm tra |
|---|---|---|
| S1 | Mọi item hiện hành mà caller được đọc đều tìm được, không chỉ item gần đây | Test: project có nhiều hơn `assistant_read_max_searched_items` item, item cũ nhất vẫn được `search_items` trả về |
| S2 | Agent của bước tìm được item mà chính bước vừa ghi | Test: `change_add_*` một item, rồi `entries_search` trong cùng bước trả về item đó |
| S3 | Tìm được khi bỏ dấu tiếng Việt, và từ đúng dấu được xếp trên | Test: "tai khoan" và "dang nhap" tìm ra "tài khoản" và "đăng nhập"; với truy vấn "tài khoản", item chứa "tài khoản" đứng trên item chỉ chứa "tai khoan" |
| S4 | Cú pháp truy vấn như ô tìm kiếm web: từ rời, cụm trong dấu ngoặc kép, từ loại trừ có dấu `-` | Test cho mỗi dạng; truy vấn sai cú pháp (ngoặc kép lẻ) không gây lỗi |
| S5 | Thứ tự xác định | Cùng dữ liệu và truy vấn cho cùng thứ tự; điểm bằng nhau thì xếp theo key |
| S6 | Kết quả có giới hạn và nói phần bị bỏ | Tối đa `agents.read_tools.max_matches` item và `agents.read_tools.max_chars` ký tự; dòng cuối nêu số item còn lại và cách thu hẹp |
| S7 | Không có kết quả thì nói cách sửa truy vấn | Test: thông báo nêu truy vấn, các kind đã tìm, và gợi ý bỏ bớt từ hoặc bỏ ngoặc kép |
| S8 | HTTP API, assistant và workflow dùng một cách khớp và xếp hạng | Chỉ một hàm xếp hạng; test so kết quả của ba caller trên cùng dữ liệu |
| S9 | Đủ nhanh ở cỡ project hiện có và gấp 20 lần | Benchmark test: xếp hạng 5.000 item tổng hợp có độ dài content theo eval (trung bình khoảng 600 ký tự, dài nhất khoảng 6.000 ký tự ở persona), mất <= 100 ms trên máy dev |
| S10 | Nội dung item là dữ liệu, không phải chỉ thị | Đoạn trích được trả về trong cùng khung như `entries_read` ([16 Prompt injection](16-prompt-injection.md)) |
| S11 | Mọi agent chạy loop đều tìm được bằng truy vấn: mọi role của workflow có `execution.mode` là `tool_loop`, và assistant | Test duyệt mọi role của definition: mỗi role có mode `tool_loop` thì danh sách tool đã dựng có `entries_search`. Một role chạy loop mới thêm vào definition cũng có tool này mà không phải sửa danh sách của nó |
| S12 | Thứ hạng tốt trên dữ liệu thật | Một bộ 20 truy vấn có nhãn, lấy từ project của eval ngày 2026-12-28, mỗi truy vấn kèm item đúng: item đúng nằm trong 3 kết quả đầu ở ít nhất 18 truy vấn. Bộ này dùng để chọn trọng số và hệ số bỏ dấu |

## 3. Căn cứ

Nguồn chính thức:

- [T1] Anthropic, "Writing effective tools for agents" (https://www.anthropic.com/engineering/writing-tools-for-agents). Bài viết khuyên làm tool tìm thay cho tool liệt kê: "you might choose to implement a `search_contacts` or `message_contact` tool instead of a `list_contacts` tool", và "consider implementing a `search_logs` tool which only returns relevant log lines and some surrounding context". Bài viết cũng khuyên dùng tham số `response_format` (`concise` hoặc `detailed`), với ví dụ 72 token so với 206 token. Kết quả nên kết hợp "pagination, range selection, filtering, and/or truncation" với "sensible default parameter values", và Claude Code giới hạn mỗi kết quả tool ở 25.000 token. Cuối cùng, kết quả nên dùng tên có nghĩa thay cho `uuid`, và lỗi nên nói "specific and actionable improvements".
- [T2] Anthropic, "Effective context engineering for AI agents" (https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents). Agent giữ tham chiếu nhẹ và lấy dữ liệu khi cần bằng tool. Claude Code nạp sẵn `CLAUDE.md` và tìm file khi cần bằng glob và grep. Tài liệu này đọc qua bản tóm tắt; [04 Context design](04-context-design.md) mục 9 đã dùng cùng nguyên tắc.
- [P1] PostgreSQL, "Controlling Text Search" (https://www.postgresql.org/docs/current/textsearch-controls.html). `websearch_to_tsquery` đổi cụm trong ngoặc kép thành phép `<->`, chữ "or" thành `|`, dấu `-` thành `!`, và "will never raise syntax errors". `ts_rank` có các cờ chuẩn hóa theo độ dài, và các cờ này "will not affect the ordering of the search results". `ts_headline` có các tùy chọn `MaxWords`, `MinWords`, `MaxFragments`, và "uses the original document, not a `tsvector` summary, so it can be slow".
- [P2] PostgreSQL, "unaccent" (https://www.postgresql.org/docs/current/unaccent.html). `unaccent` là dictionary bỏ dấu, dùng được trong một text search configuration như một filtering dictionary.
- [Q1] SQLite, "FTS5" (https://sqlite.org/fts5.html). Tokenizer `unicode61` có `remove_diacritics` nhận giá trị 0, 1 hoặc 2, mặc định là 1; với 2, dấu được bỏ đúng ở mọi ký tự Latin. `bm25()` trả giá trị càng nhỏ thì khớp càng tốt. External content table cần trigger hoặc lệnh `rebuild` để index khớp với bảng gốc. Phần về `bm25()`, `snippet()` và external content table đọc qua bản tóm tắt, cần kiểm tra lại khi viết code.

Nguồn thứ cấp (hướng dẫn của nhà cung cấp, không phải đặc tả):

- [H1] Neon, "Hybrid search with BM25, vector and RRF" (https://neon.com/guides/hybrid-search-postgres-bm25-vector-rrf); Supabase, "Hybrid search" (https://supabase.com/docs/guides/ai/hybrid-search). Kết quả keyword và vector được gộp bằng reciprocal rank fusion, chỉ dựa trên thứ hạng, vì hai loại điểm không so sánh được. Hằng số thường dùng là 60. Hàm `fused` của `shared/search/hits.py` đã làm việc này cho web search.
- [H2] BM25 là hàm xếp hạng chuẩn của full-text search (Robertson và Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond", 2009). Giá trị mặc định thường dùng là `k1 = 1.2`, `b = 0.75`. Phần này là kiến thức nền, nhóm chưa đọc lại bài gốc trong lần viết này.

Trong repo:

- [D1] `docs/DATA_SHAPE.md`, mục ItemEmbedding (Later): embedding của item để tìm theo nghĩa, cho ba việc là search trên giao diện, lấy item cho agent khi project quá lớn, và tìm ứng viên cho link `duplicates`.
- [D2] [03 Tools design](03-tools-design.md) mục 8, bước 1 và 2: gom các phép đọc (list, read by key, search, trace, coverage, read artifact) vào application của Artifacts, vì workflow và assistant cùng dùng. Hiện hai bên vẫn có hai bản cài đặt riêng, và mỗi tool nên là một Adapter mỏng trên một operation.

## 4. Phương án cho cách khớp

| Phương án | Thấy thay đổi chưa lưu của bước | Cùng kết quả trên SQLite và PostgreSQL | Có thứ hạng | Cần thêm gì | Hợp khi |
|---|---|---|---|---|---|
| A. Substring như hiện tại | Có, nếu lọc trên bộ nhớ | Có | Không | Không | Project rất nhỏ, không cần thứ hạng |
| B. Xếp hạng BM25 trong Python trên các item đọc được | Có | Có | Có | Một module xếp hạng không phụ thuộc framework | Project tới vài nghìn item |
| C. Full-text của database: PostgreSQL `tsvector` với GIN và `unaccent`, SQLite FTS5 | Không: phải ghép thêm phần chưa lưu | Không: hai engine cho điểm khác nhau | Có | Migration, trigger hoặc cột sinh, hai adapter | Project quá lớn để đọc hết vào bộ nhớ |
| D. Embedding (pgvector) kết hợp keyword bằng RRF | Không: item mới chưa có embedding | Không: SQLite không có pgvector | Có, theo nghĩa | Model embedding, job sinh embedding, chi phí gọi model | Cần tìm theo nghĩa, như tìm requirement trùng ý |

**Chọn B cho giai đoạn này**, vì ba lý do:

1. Chỉ B và A thấy được thay đổi chưa lưu của bước (S2). C và D chỉ thấy phần đã lưu, nên workflow sẽ phải ghép thêm phần trong bộ nhớ, tức là vẫn cần B.
2. Test chạy SQLite còn production chạy PostgreSQL. Với C, mỗi engine cho điểm khác nhau, nên test không kiểm được thứ tự mà production trả về (S5, S8).
3. Project hiện có khoảng 200 đến 260 item. Đọc hết item vào bộ nhớ đã là cách mà route HTTP và `ReadScope.current_items` đang làm.

**Khi nào chuyển sang C hoặc D.** Phần chọn ứng viên nằm sau một port (mục 6.3), nên C và D là adapter mới, không đổi caller:

- C khi benchmark S9 không đạt, hoặc khi có project thật vượt 5.000 item. Khi đó database lọc ứng viên, còn B vẫn xếp hạng, nên thứ tự vẫn là một.
- D khi có yêu cầu tìm theo nghĩa. Kết quả của D được gộp với kết quả của B bằng RRF [H1], dùng lại cách của `shared/search/hits.py`.

## 5. Thiết kế tool

### 5.1 `entries_search` của workflow

| Tham số | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `query` | string, ít nhất 1 ký tự | Có | Từ hoặc cụm cần tìm. Cụm trong ngoặc kép phải xuất hiện liền nhau, từ có dấu `-` ở đầu bị loại trừ |
| `kinds` | list[`ItemKind`] | Không | Chỉ tìm trong các kind này. Mặc định là mọi kind mà role được đọc |
| `response_format` | `concise` hoặc `detailed` | Không, mặc định `concise` | Như `entries_list` |

Kết quả `concise`, mỗi item một dòng, tốt nhất ở trên:

```text
- RR-014 (raw_requirement) Staff book study rooms online | statement: ... students need to book a room before they arrive at the library ...
- OBS-003 (stakeholder_observation) Rooms are often empty | quote: ... the booked rooms stay empty because nobody cancels ...
3 more items hold these words. Add a word, or give `kinds`, to see fewer.
```

Kết quả `detailed`: mỗi item là một JSON object như của `entries_read`, có thêm `matched_field` và `match_excerpt`. Tên `match_excerpt` tránh trùng với field `excerpt` có sẵn trong content của `source_document`.

Quy tắc:

- Tool chỉ tìm trong item hiện hành. Item đã bị supersede bị bỏ, như `ReadScope.current_items` đang làm.
- Một kind trong `kinds` mà role không được đọc làm tool trả `ToolError` mã `NOT_FOUND`, kèm danh sách kind được đọc, theo cách của `transcript_search` với persona không có.
- Tool là read tool `recorded=True`, `subjects=[query]`, như `transcript_search`, để ghi chú của bước hiện truy vấn.
- Mô tả tool nằm ở `prompts/tools/entries_search.md`, viết theo skill prompt-writing, dùng các placeholder `{{ max_matches }}` và `{{ max_chars }}`.

### 5.2 `search_items` của assistant

Assistant giữ tên `search_items`, nhưng thêm tham số `kinds` và tìm trên mọi item live của project (S1). Muốn thêm tham số thì phải làm refactor R1 ở mục 8 trước. Mỗi item trả về một dòng như dạng `concise` ở trên.

### 5.3 HTTP `GET /projects/{project_id}/items?q=`

Route dùng cùng phép tìm (S8). Khi `q` rỗng, thứ tự vẫn theo key như hiện nay. Khi `q` có chữ, mục 11 nêu câu hỏi về thứ tự.

### 5.4 Cách khớp và xếp hạng

1. **Chuẩn hóa chữ.** Chữ được đổi sang NFC rồi casefold. Mỗi từ có hai dạng: dạng giữ dấu, và dạng bỏ dấu (NFD bỏ dấu kết hợp, `đ` thành `d`, vì `đ` không tách ra dấu khi NFD).
2. **Tách từ.** Tách theo ranh giới chữ và số của Unicode. Tiếng Việt viết cách nhau theo âm tiết, nên một từ ghép như "tài khoản" là hai token, và tìm cả từ ghép thì dùng cụm trong ngoặc kép. Không dùng stemming, vì không có stemmer chung cho tiếng Việt và tiếng Anh, và PostgreSQL cũng không có dictionary tiếng Việt.
3. **Phân tích truy vấn.** Truy vấn được tách thành từ rời, cụm trong ngoặc kép và từ loại trừ. Ngoặc kép lẻ được coi như không có (S4).
4. **Field được tìm.** Lấy từ content schema qua `KindLayout`: key của item, field tiêu đề (`title_field`), và các field chữ (kiểu string hoặc array của string). Field có danh sách giá trị cố định (`enum`, `x-ui-values`, `x-value-list`, `x-value-from`) không được tìm, vì giá trị của chúng là mã, không phải lời của người viết. Field chứa key của item khác (`grounded_in`, `covers`, `follows_up_on`) vẫn được tìm, vì schema không đánh dấu chúng, và tìm `OBS-003` để ra các item nhắc tới nó là một cách dùng có ích. Chữ của một nguồn (field `text` của `source_document`, tức toàn bộ chữ của trang web hay file đã giữ) không được tìm. Chữ của nguồn đi qua `sources_read` và `sources_find_quote`, còn `entries_search` tìm trong item do agent viết, nên mỗi loại chữ có một đường đọc. Ngoài ra, field `text` dài hơn field của item khác nhiều, nên nếu tìm cả field này thì nguồn sẽ lấn kết quả. Field bị loại được đánh dấu trong content schema bằng key `x-search-excluded: true`, và `KindLayout` đọc key này cùng các key `x-ui-*`, nên code không rẽ nhánh theo tên kind. Tiêu đề và các field ngắn khác của `source_document` vẫn được tìm.
5. **Điểm.** Điểm là BM25 cộng có trọng số trên các field (`k1 = 1.2`, `b = 0.75` [H2]). Trọng số là hằng số có tên trong domain của Artifacts: key 4, tiêu đề 2, field chữ khác 1. Từ khớp đúng dấu được tính đủ, còn từ chỉ khớp ở dạng bỏ dấu được nhân 0,5 (S3). Một cụm trong ngoặc kép phải khớp liền nhau, nếu không item bị loại. Item chứa từ loại trừ cũng bị loại. Điểm bằng nhau thì xếp theo key (S5).
6. **Đoạn trích.** Đoạn trích lấy ở field có điểm cao nhất, quanh lần khớp đầu tiên, dài tối đa `agents.read_tools.max_excerpt_chars` ký tự, cắt ở ranh giới từ và có `...` ở hai đầu. Đoạn trích không đánh dấu từ khớp, vì kết quả là chữ thường cho model đọc.

### 5.5 Mọi agent chạy loop đều tìm được

Đối chiếu `definition.v2.json` ngày 2026-12-29:

| Role | Chạy | `reads` | Tool đọc hiện có | Cần gì để có `entries_search` |
|---|---|---|---|---|
| intent_router | loop | 7 tài liệu | `entries_list`, `entries_read`, `entries_trace` | Chỉ cần tool dùng chung (mục dưới) |
| planner | loop | `elicitation_plan` | không có `entries_*` | Như trên |
| corpus_builder | loop | `elicitation_plan`, `research_corpus` | không có `entries_*` | Như trên |
| stakeholder_miner | loop | `research_corpus` | `sources_read`, `sources_find_quote` | Như trên |
| persona_generator | loop | 4 tài liệu | `entries_list`, `entries_read` | Như trên |
| interviewer | loop | 4 tài liệu | `transcript_read`, `entries_read` | Như trên |
| persona_agent | một lần gọi | `research_corpus`, `persona_catalog`, `interview_transcript` | không có tool | Ngoài phạm vi: role không chạy loop thì không gọi tool |
| analyst | loop | 4 tài liệu | `entries_overview`, `entries_read`, `transcript_search`, `transcript_read` | Như trên |
| requirement_engineer | loop | 5 tài liệu | `entries_list`, `entries_read`, `entries_trace` | Như trên |
| backlog_manager | loop | 3 tài liệu | `entries_list`, `entries_read`, `entries_coverage` | Như trên |
| validator | loop | 4 tài liệu | `entries_overview`, `entries_list`, `entries_read`, `entries_trace`, `entries_coverage` | Như trên |
| assistant | loop riêng | mọi tài liệu của project | 14 read tool, có `search_items` | R1 và PR 3 |

Các điểm đã có sẵn:

- Mỗi role chạy loop đã có một `ReadScope`, dựng trong `role_tool_loop._read_scope` từ `reads` của role. Vì vậy `entries_search` chỉ tìm trong các kind mà role được đọc, và không cần code riêng cho từng role.
- `ReadScope.current_items()` đã gồm thay đổi chưa lưu của bước (S2).

Các điểm còn thiếu, và cách làm:

1. **Danh sách tool cho mọi role chạy loop (R5).** Hiện mỗi role liệt kê tool của mình trong `execution.tools`. Nếu thêm `entries_search` bằng tay thì phải sửa 10 danh sách, và role mới sẽ thiếu nếu người viết quên. Definition có thêm một field cấp trên cùng:

   ```json
   "tools_of_every_loop_role": [{ "name": "entries_search" }]
   ```

   `AgentRoles.execution_of` đặt tool chung trước, rồi tới tool riêng của role, và bỏ tên trùng. Tool chung chỉ đi vào role có `execution.mode` là `tool_loop`. Role có mode `structured_output`, hoặc không khai báo `execution` (mặc định là `structured_output` trong `definition_sections.execution_of`), chạy một lần gọi nên không có tool nào. Definition v1 không có role nào chạy loop, nên `tools_of_every_loop_role` chỉ có tác dụng từ v2. Quy tắc nằm trong dữ liệu của definition, giống cách [14 Role spec as data](14-role-spec-as-data.md) đặt danh sách tool, nên không có nhánh code theo tên role. Đây là Open/Closed: role mới và tool chung mới đều không đổi code của registry.
2. **Catalog `tools` của definition.** Mỗi tool mà client hiện trong ghi chú của bước có một phần tử ở `tools` (title, mô tả, `uses`, icon, `acts`). `entries_search` cần một phần tử với `acts: ["search", "read"]`, như `web_search` và `transcript_search`. Có ba bản của definition: `requirements_graph/definition.v2.json`, `docs/workflow/requirements_engineering.v2.json` và mock của frontend. Cả ba phải đổi cùng lúc.
3. **Prompt của role.** Mô tả tool nói khi nào nên tìm: tìm một item theo nội dung trước khi đọc từng trang bằng `entries_list`. Vì vậy prompt của role không cần nhắc tool này. Prompt chỉ phải sửa ở nơi quy trình mâu thuẫn với nó. Ví dụ, `validator` cố ý đọc hết mọi requirement bằng `entries_list` để kiểm tra từng cái; bước đó giữ nguyên, và tìm chỉ dùng cho các câu hỏi khác. Prompt nào phải sửa thì viết theo skill prompt-writing, và version theo [17 Version changes](17-version-changes.md).
4. **Role không chạy loop.** `persona_agent` trả lời mỗi câu hỏi phỏng vấn bằng một lần gọi, nên không có tool và nằm ngoài phạm vi. Nếu sau này role đó chuyển sang loop, nó tự nhận `entries_search` qua `tools_of_every_loop_role`.
5. **Trùng với `transcript_search`.** Message phỏng vấn là item kind `interview_message`, nên `entries_search` cũng tìm được trong đó. `transcript_search` vẫn giữ lại, vì nó lọc theo persona và in kết quả theo dạng dòng của transcript. Hai tool dùng chung phép khớp (mục 6.4).

## 6. Class và layer

### 6.1 Tách phần chung và phần nghiệp vụ

| Phần | Biết về domain | Đặt ở | Ai được import |
|---|---|---|---|
| Chuẩn hóa, tách từ, phân tích truy vấn, BM25, đoạn trích | Không | `shared/texts/keyword_ranking.py` | `infrastructure` của Artifacts, và `requirements_graph` của Workflow (package này đã import shared code như `shared.agents`) |
| Field nào của kind nào được tìm, trọng số, kiểu của truy vấn và kết quả | Có | `modules/artifacts/domain/item_search.py` | Mọi module được import `domain` của Artifacts, trong đó có Workflow (luật 6 của target design) |
| Use case tìm item của một project, và hai port của nó | Có | `modules/artifacts/application/item_search.py` | HTTP route và assistant, qua facade |
| Lấy ứng viên từ database, xếp hạng bằng `keyword_ranking` | Có, ở mức bảng | `modules/artifacts/infrastructure/read_models/item_search_candidates.py`, `infrastructure/keyword_item_ranker.py` | Composition root |
| Tool `entries_search` | Có, ở mức role | `modules/workflow/requirements_graph/tools/entry_search_tool.py` | Registry của tool |
| Tool `search_items` | Có, ở mức assistant | `modules/assistant/infrastructure/tools/reads.py` | Registry của assistant |

Hướng phụ thuộc theo [target design](../target-design.md):

- Luật 4: chỉ `infrastructure` của module và entry point được import shared code, trừ shared types. Vì vậy domain và application của Artifacts không import `keyword_ranking`. Contract của import-linter hiện chưa cấm `shared.texts`, nhưng contract không được nới cho vừa code, nên thiết kế theo luật của target design.
- Application khai báo port `ItemTextRanker`. Infrastructure của Artifacts implement port này bằng `keyword_ranking`.
- Luật 6: Workflow chỉ import `domain` của Artifacts. Tool của workflow dùng `searchable_text_of` của domain và gọi thẳng `rank_by_keywords` của shared code. Nó không dùng use case, vì use case chỉ đọc phần đã lưu (mục 6.4).
- `shared/texts` không import module nào. Hàm của nó nhận mọi object có đủ thuộc tính của các `Protocol` mà nó khai báo. `ItemText` của domain có đủ các thuộc tính đó nên được truyền thẳng vào mà không phải import shared code, và không có lớp chuyển đổi nào bị viết hai lần.
- Bảng import của target design chưa ghi lý do cho việc Assistant import Artifacts, dù `reads.py` đã gọi `project_artifact_reads`. Khi làm PR 3 phải thêm một hàng lý do (luật 8).

### 6.2 Phần chung: `shared/texts/keyword_ranking.py`

```python
class RankedField(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def text(self) -> str: ...
    @property
    def weight(self) -> float: ...

class TextToRank(Protocol):
    """One text to rank: an id that the caller chose, and its fields."""
    @property
    def text_id(self) -> str: ...
    @property
    def fields(self) -> Sequence[RankedField]: ...

@dataclass(frozen=True, slots=True)
class KeywordQuery:
    words: tuple[str, ...]
    phrases: tuple[tuple[str, ...], ...]
    excluded_words: tuple[str, ...]

@dataclass(frozen=True, slots=True)
class RankedText:
    text_id: str
    score: float
    matched_field: str
    match_excerpt: str

def parse_keyword_query(query: str) -> KeywordQuery: ...
def rank_by_keywords(
    texts: Sequence[TextToRank], query: KeywordQuery, *, max_excerpt_chars: int
) -> list[RankedText]: ...
```

- `rank_by_keywords` là hàm thuần: không đọc database, đồng hồ hay settings. Mọi giới hạn đến qua tham số.
- Module chia thành ba nhóm hàm nhỏ: chuẩn hóa và tách từ, tính điểm BM25, cắt đoạn trích. `rank_by_keywords` chỉ ghép ba nhóm đó (Single Responsibility ở mức hàm). Ba nhóm vẫn nằm chung một file, vì chưa nơi nào khác dùng riêng một nhóm.
- Module dùng lại helper sẵn có của `shared/texts/plain_text.py`: `collapse_whitespace` khi chuẩn hóa, `page_of` và `shorten` khi cắt đoạn trích quanh lần khớp. Nó không viết lại các hàm này.
- Hằng số BM25 (`k1`, `b`) và hệ số cho từ chỉ khớp khi bỏ dấu là hằng số có tên trong module, kèm chú thích nguồn.

### 6.3 Phần nghiệp vụ trong Artifacts

**Domain** (`artifacts/domain/item_search.py`), chỉ có kiểu và hàm thuần:

```python
class SearchableItem(Protocol):
    """What the search reads of an item; an ItemEntry and a thin wrapper of a step record give it."""
    @property
    def id(self) -> ItemId: ...
    @property
    def kind(self) -> ItemKind: ...
    @property
    def key(self) -> str: ...
    @property
    def content(self) -> Mapping[str, object]: ...

@dataclass(frozen=True, slots=True, kw_only=True)
class ItemSearchQuery:
    """Parameter Object: what the user or the model typed, and the kinds to search in."""
    query: str
    kinds: frozenset[ItemKind] | None = None

@dataclass(frozen=True, slots=True)
class ItemTextField:
    name: str
    text: str
    weight: float

@dataclass(frozen=True, slots=True)
class ItemText:
    text_id: str  # the id of the item, as text
    fields: tuple[ItemTextField, ...]

@dataclass(frozen=True, slots=True)
class ItemMatch:
    item_id: ItemId
    matched_field: str
    match_excerpt: str

@dataclass(frozen=True, slots=True)
class ItemSearchResult:
    matches: tuple[ItemMatch, ...]
    match_count: int  # every match, before the limit

def searchable_text_of(item: SearchableItem) -> ItemText: ...
```

- `searchable_text_of` chọn field theo `KindLayout` của kind (mục 5.4, bước 4) và gắn trọng số. Trọng số là hằng số có tên trong file này: `KEY_WEIGHT`, `TITLE_WEIGHT`, `TEXT_FIELD_WEIGHT`.
- `KindLayout` có thêm `text_fields`, lấy từ content schema, để mọi caller dùng cùng một danh sách field.
- Kết quả trả id của item, không trả item. Caller đã có item trong tay và tra lại bằng id, nên domain không cần kiểu generic. Id được dùng thay cho key, vì `item_by_key` cho thấy hai item có thể trùng key.

**Application** (`artifacts/application/item_search.py`):

```python
class ItemSearchCandidates(Protocol):
    """Strategy: the live items of a project that may match the query."""
    async def candidate_items(
        self, project_id: ProjectId, query: ItemSearchQuery
    ) -> list[ItemEntry]: ...

class ItemTextRanker(Protocol):
    """Strategy: the order of the texts for the query, the best first."""
    def rank(
        self, texts: Sequence[ItemText], query: ItemSearchQuery, *, limit: int,
        max_excerpt_chars: int,
    ) -> ItemSearchResult: ...

class ProjectItemSearch:
    """Use case: the items of a project that hold the words, the best first."""
    def __init__(self, candidates: ItemSearchCandidates, ranker: ItemTextRanker) -> None: ...
    async def __call__(
        self, project_id: ProjectId, query: ItemSearchQuery, *, limit: int,
        max_excerpt_chars: int,
    ) -> FoundItems: ...

@dataclass(frozen=True, slots=True)
class FoundItem:
    item: ItemEntry
    matched_field: str
    match_excerpt: str

@dataclass(frozen=True, slots=True)
class FoundItems:
    items: tuple[FoundItem, ...]
    match_count: int
```

Use case ghép `ItemMatch` với `ItemEntry` mà nó đã đọc, nên caller nhận item trọn vẹn mà không phải tra lại.

**Hợp đồng của `ItemSearchCandidates` (Liskov).** Mọi adapter phải trả một tập chứa mọi item mà ranker sẽ giữ: được trả thừa, không được trả thiếu. Adapter full-text sau này chỉ lọc theo dạng bỏ dấu của các từ, nối bằng OR. Nó không xét cụm trong ngoặc kép và từ loại trừ, vì ranker xét hai điều đó. Lý do: tokenizer của PostgreSQL và SQLite khác tokenizer của `keyword_ranking`, nên lọc chặt hơn sẽ làm mất item. Một bộ test hợp đồng dùng chung chạy trên mọi adapter, với cùng dữ liệu và cùng truy vấn, và kiểm tra tập của adapter chứa tập mà adapter đọc hết trả về.

**Infrastructure:**

- `SqlItemSearchCandidates(ItemSearchCandidates)` đọc mọi item live của project, lọc theo `kinds` trong SQL. Đây là phương án B.
- `KeywordItemRanker(ItemTextRanker)` gọi `parse_keyword_query` và `rank_by_keywords`, rồi đổi `RankedText` sang `ItemMatch`.
- Facade của Artifacts có thêm `project_item_search(session) -> ProjectItemSearch`, theo cách của `item_directory(db) -> ItemDirectory`.
- Phương án C sau này là một adapter `ItemSearchCandidates` khác, được chọn ở composition root theo dialect của database. Phương án D thêm một `ItemTextRanker` gộp hai thứ hạng bằng RRF. Hàm `fused` của `shared/search/hits.py` đang gắn với `SearchHit`; khi làm D, phần RRF được tách thành hàm nhận thứ hạng theo id, để hai nơi dùng chung.

### 6.4 Adapter của tool

- **Workflow.** `entries_search` lấy item từ `ReadScope.current_items()` (gồm thay đổi chưa lưu, đã bỏ item bị supersede). Nó lọc theo `kinds`, bọc mỗi `ItemRecord` trong một class mỏng có thuộc tính của `SearchableItem` (id được đọc bằng `parse_item_id`, như `StagedEntryReader` đang làm), gọi `searchable_text_of` rồi `rank_by_keywords`, và in kết quả. Nó không gọi `ProjectItemSearch`, vì use case đó chỉ đọc phần đã lưu.
- **Assistant.** `search_items` gọi `project_item_search(ctx.session)`, và bỏ cách đọc `recently_changed_items`.
- **HTTP.** `search_project_items` gọi cùng use case khi `q` có chữ. Hàm `matches` trong `item_views.py` bị xóa.
- **`transcript_search`.** Tool này giữ hành vi và kết quả, nhưng dùng phép khớp cụm của `keyword_ranking` thay cho `in` trên chữ casefold, để "tai khoan" cũng tìm được trong transcript (S3).

### 6.5 Pattern và nguyên tắc

| Pattern hoặc nguyên tắc | Ở đâu | Lý do |
|---|---|---|
| Strategy | `ItemSearchCandidates` (đọc hết, full-text của database) và `ItemTextRanker` (BM25, sau này BM25 cộng embedding) | Đổi cách lấy ứng viên hay cách xếp hạng mà không đổi caller |
| Adapter và Anti-Corruption Layer | `KeywordItemRanker` đổi kiểu của shared code sang kiểu của domain; mỗi tool và route HTTP là adapter mỏng trên một operation | Domain không phụ thuộc shared code (luật 4); logic nằm một chỗ (S8) |
| Parameter Object | `ItemSearchQuery` | Thêm điều kiện lọc (ví dụ `review_status`) không đổi chữ ký của các hàm |
| Dependency Inversion | Use case nhận hai port qua constructor; domain và application không import shared code | Test của use case dùng fake, không cần database |
| Liskov | Hợp đồng "trả thừa, không trả thiếu" của `ItemSearchCandidates`, kiểm bằng test hợp đồng chung | Adapter mới không đổi kết quả |
| Interface Segregation | Mỗi port một method; `SearchableItem` chỉ có bốn thuộc tính mà tìm kiếm đọc | Fake trong test nhỏ; caller không phụ thuộc phần không dùng |
| Single Responsibility | Chọn field (domain), xếp hạng (shared), lấy ứng viên (infrastructure), in cho model (tool) là bốn chỗ | Mỗi chỗ đổi vì một lý do riêng |

### 6.6 Settings

| Key | Giá trị | Dùng cho | Ghi chú |
|---|---|---|---|
| `agents.read_tools.max_matches` | 20 (đã có) | Số item tối đa của `entries_search` | Dùng lại key của `transcript_search`: cùng một khái niệm "số kết quả của một lần tìm". Chú thích trong `app.yaml` sửa thành "the matches that one search returns" |
| `agents.read_tools.max_chars` | đã có | Giới hạn ký tự của kết quả | Như mọi read tool |
| `agents.read_tools.max_excerpt_chars` | 240 (mới) | Độ dài tối đa của đoạn trích | Tiền tố `max_` theo cách đặt tên giới hạn của skill naming; khoảng hai câu |
| `assistant_read_max_rows` | đã có | Số item tối đa của `search_items` | Giữ nguyên |
| `assistant_read_max_searched_items` | đã có | Không còn dùng | Xóa cùng PR bỏ `recently_changed_items` khỏi search |

## 7. Mức dễ mở rộng của code hiện tại

Thêm một tool đọc vào workflow hiện cần sửa các chỗ sau:

| Việc | Chỗ sửa | Loại chỗ |
|---|---|---|
| Hàm dựng tool và hằng tên | `tools/read_tools.py`, file này đã giữ `ReadScope` và năm tool | File riêng của tool |
| Đăng ký | `BUILDERS` trong `tools/tool_registry.py`, một lambda | Trung tâm |
| Giá trị cho placeholder của mô tả | `StepTools.description_values`, một dict viết tay gồm bốn key | Trung tâm |
| Giới hạn mới | `AgentSettings` và `config/app.yaml` | Trung tâm, nhưng đúng chỗ |
| Phụ thuộc mới mà step phải đưa vào | Một field mới trên `StepTools`, một lớp lỗi `No...Error` và một method truy cập, rồi `step_context.py` | Trung tâm |
| Mô tả tool | `prompts/tools/<name>.md` | File riêng |
| Role nào dùng tool | `execution.tools` của từng role trong `definition.v2.json`, sửa lại ở mỗi role | Dữ liệu, nhưng lặp lại theo số role |
| Chữ và icon cho client | Catalog `tools` của definition | Dữ liệu |
| Ba bản của definition | `requirements_graph/definition.v2.json`, `docs/workflow/requirements_engineering.v2.json`, mock của frontend | Dữ liệu chép tay |

Thêm một tool vào assistant hiện cần sửa các chỗ sau:

| Việc | Chỗ sửa |
|---|---|
| Hàm chạy và đăng ký | `tools/reads.py`: hàm, tuple `READ_TOOLS`, và có thể `_READS_WORDS` |
| Một tham số khác `key` | Không làm được nếu không đổi `Tool`, `ReadToolSpec`, `ToolCall`, `_ReadArgs`, `ReplyReads.tool_of` và `ReadLog.calls`. Mọi tool assistant hiện chỉ nhận đúng một chuỗi `key` |
| Mô tả và chữ của tham số | file chữ của assistant (`_WORDS`) |

**Kết luận.** Phía workflow đã có registry theo tên và mô tả theo file, nên một tool chỉ dùng `ReadScope` và các giới hạn sẵn có tốn một lambda và một file. Có hai chỗ vi phạm Open/Closed: `description_values` phải sửa khi có placeholder mới, và `StepTools` phải thêm field, lớp lỗi và method khi tool cần một phụ thuộc mới. `read_tools.py` đang giữ hai trách nhiệm: scope đọc và các tool. Muốn mọi role có một tool thì phải sửa danh sách của từng role, và role mới dễ bị thiếu tool đó. Phía assistant thì không thêm được `kinds` cho `search_items` nếu chưa đổi kiểu của tool. Ngoài ra có ba chỗ tìm bằng substring viết riêng (mục 1). Vì vậy cần refactor trước như mục 8.

## 8. Refactor trước khi thêm tính năng

### R1. Tool của assistant có tham số riêng (bắt buộc cho tính năng)

- **Hiện tại.** `Tool.run(ctx, key: str | None)`, `ToolCall(tool, key)`, `_ReadArgs(key)`. Một tool không khai báo được tham số khác.
- **Thiết kế.** Mỗi tool khai báo một Pydantic model cho tham số của nó, như read tool của workflow. Registry giữ một kiểu `Tool` không generic, và một hàm factory dựng nó:

  ```python
  @dataclass(frozen=True)
  class Tool:
      name: str
      description: str
      arguments: type[BaseModel]
      # Validates the arguments that the model sent, then runs the read.
      run: Callable[[ToolContext, Mapping[str, object]], Awaitable[str]]
      # What a call was about, for the note of the reply; replaces `key_is_words`.
      subjects: Callable[[Mapping[str, object]], Sequence[str]]

  def assistant_read_tool[ArgsT: BaseModel](
      name: str,
      arguments: type[ArgsT],
      run: Callable[[ToolContext, ArgsT], Awaitable[str]],
      subjects: Callable[[ArgsT], Sequence[str]] = lambda _: (),
  ) -> Tool: ...
  ```

  Kiểu cụ thể của tham số chỉ có trong factory. Nếu `Tool` generic theo `ArgsT`, tuple `READ_TOOLS` chứa nhiều kiểu tham số sẽ không qua type check, vì `run` nhận `ArgsT` làm tham số nên `Tool[SearchArgs]` không phải là `Tool[BaseModel]`. `shared/agents/tools.read_tool` cũng xóa kiểu theo cách này. `ToolCall` giữ `tool` và `arguments: Mapping[str, object]`. `ReplyReads.tool_of` dùng thẳng `arguments` của tool, thay cho `create_model` với một field `key`. `ReadLog.calls` giữ JSON của tham số.
- **Giữ nguyên kết quả.** 14 tool hiện có giữ một field tên `key`, cùng mô tả, nên schema gửi cho model không đổi. Snapshot trong `tests/model_requests/` phải giữ nguyên, và đó là cách kiểm tra refactor.
- **Nguyên tắc.** Open/Closed: tool mới có tham số mới mà không sửa loop. Dùng một khái niệm `subjects` cho cả workflow và assistant, thay cho `key_is_words`.

### R2. Giá trị của mô tả lấy từ settings (nhỏ)

- **Hiện tại.** `StepTools.description_values` viết tay bốn key.
- **Thiết kế.** Placeholder của mô tả tool là tên field của `AgentSettings` (ví dụ `{{ read_tools_max_keys }}`), và `AgentSettings.tool_description_values()` lấy giá trị bằng `model_dump()`, như assistant đang làm với `limits.model_dump()`. Settings vẫn phẳng, không gom thành một model lồng `ToolLimits`, vì tên env var là tên field (`READ_TOOLS_MAX_KEYS`) và variant của eval đặt settings theo tên đó. Thêm `read_tools_max_excerpt_chars` khi đó chỉ sửa `AgentSettings` và `app.yaml`. Tool `web_search` của corpus builder giữ placeholder `{{ max_searches }}`, vì node điền số lần gọi mà loop cho phép, không phải một setting.
- **Kiểm tra.** Một test đọc mọi file mô tả tool mà registry điền và báo placeholder nào không phải field của `AgentSettings`, để lỗi tên xuất hiện trong test chứ không phải lúc chạy.

### R3. Tách `read_tools.py` (nhỏ)

`ReadScope` chuyển sang `tools/read_scope.py`. Các tool `entries_*` ở lại `read_tools.py`, và `entries_search` có file riêng. Đây là một commit chỉ di chuyển code (cắt class sang file mới và sửa import), để `--color-moved` hiện đúng.

### R4. Registry nhận phụ thuộc theo capability (để sau, chưa cần cho tính năng này)

`entries_search` chỉ cần `ReadScope` và `AgentSettings`, nên không thêm field nào vào `StepTools`. Khi có tool cần một phụ thuộc mới, nhóm nên thay bốn lớp `No...Error` và các method truy cập bằng một phép `step.require(Capability)` chung (Interface Segregation: mỗi builder chỉ nhận phần nó cần). Việc này chưa làm bây giờ, vì chưa có caller thứ hai cần nó.

### R5. Tool cho mọi role chạy loop (bắt buộc cho mục tiêu S11)

- **Hiện tại.** Tool của một role chỉ đến từ `execution.tools` của role đó.
- **Thiết kế.** Definition có thêm `tools_of_every_loop_role`, mỗi phần tử có `name` như một tool của role. Schema của definition (`workflow/definition/definition.schema.json` và bản trong `docs/`) có thêm field này. `AgentRoles.execution_of` gộp danh sách chung vào `RoleExecution.tools`: tool chung đứng trước tool riêng, tên trùng chỉ giữ một lần, và chỉ role có mode `tool_loop` nhận. Gộp ở definition thay vì ở `tools_of`, vì `RoleExecution.tools` còn được đọc ở chỗ khác (`asks_user`, test mọi tool có builder), nên mọi chỗ đọc thấy cùng một danh sách. Test có sẵn "mọi tool mà role nêu đều có builder" đọc `execution_of`, nên cũng kiểm luôn tên trong `tools_of_every_loop_role`.
- **Giữ nguyên kết quả.** Khi `tools_of_every_loop_role` rỗng, danh sách tool của mọi role không đổi, nên PR này không đổi hành vi.
- **Pattern.** Đây vẫn là Registry hiện có, thêm một nguồn tên tool lấy từ dữ liệu. Không có điều kiện nào theo tên role.

### Phần không refactor

- `BUILDERS` vẫn là một dict trung tâm. Tách thành đăng ký phân tán theo từng file (plugin) không giảm số chỗ sửa: vẫn phải thêm một dòng import hay một phần tử tuple. Dict hiện tại còn cho thấy mọi tool ở một chỗ.
- Gom toàn bộ phép đọc (list, read, trace, coverage) vào Artifacts theo [D2] là việc lớn hơn tính năng này. Search là phép đọc đầu tiên đi theo cách đó, và các phép còn lại làm theo cùng mẫu ở PR riêng.

## 9. Kế hoạch PR

| PR | Nội dung | Thay đổi hành vi | Kiểm tra |
|---|---|---|---|
| 1 | `refactor(assistant)`: R1, tool có tham số riêng | Không | Snapshot model request không đổi; test của assistant |
| 2 | `refactor(workflow)`: R2, R3 và R5 (`tools_of_every_loop_role` rỗng) | Không | Test của `tool_registry`, test placeholder mới, test tên trong `tools_of_every_loop_role` |
| 3 | `feat(artifacts)`: `keyword_ranking`, `item_search`, `ProjectItemSearch`, route HTTP và `search_items` của assistant tìm trên mọi item, `transcript_search` khớp bỏ dấu | Có: route và assistant xếp theo điểm, tìm được item cũ | Test S1, S3 đến S9; tài liệu `API.md` và `assistance.md` |
| 4 | `feat(workflow)`: tool `entries_search`, mô tả, `tools_of_every_loop_role` có `entries_search`, phần tử trong catalog `tools`, ba bản của definition | Có: mọi role chạy loop có thêm tool | Test S2, S6, S7, S10, S11; snapshot; eval với model thật khi nhóm đồng ý vì có chi phí |
| Sau | Adapter full-text của database (phương án C) | Không đổi kết quả | Khi S9 không đạt hoặc có project vượt 5.000 item |
| Sau | Embedding và RRF (phương án D) | Có | Khi có yêu cầu tìm theo nghĩa |

PR 1 và 2 không phụ thuộc nhau. PR 3 cần PR 1, và PR 4 cần PR 2 và PR 3.

## 10. Kiểm thử

| Mức | Test | Yêu cầu |
|---|---|---|
| Unit, `shared/texts` | Chuẩn hóa (`đ`, NFC và NFD), tách từ, phân tích truy vấn (cụm, từ loại trừ, ngoặc kép lẻ), thứ tự BM25 trên tập nhỏ biết trước, đoạn trích cắt ở ranh giới từ | S3, S4, S5 |
| Unit, domain của Artifacts | Field được tìm lấy từ schema của từng kind; field có danh sách giá trị cố định không được tìm; lọc `kinds` | S8 |
| Benchmark | 5.000 item tổng hợp, có marker riêng và chạy trên máy dev khi đổi `keyword_ranking`; CI không chạy, để giữ giới hạn GitHub Actions | S9 |
| Hợp đồng của adapter | Một bộ test chung cho mọi `ItemSearchCandidates`: tập trả về chứa tập của adapter đọc hết, với cùng dữ liệu và truy vấn | Liskov, S8 |
| Bộ truy vấn có nhãn | 20 truy vấn với item đúng, chạy như test unit | S12 |
| Tool của workflow | Item vừa ghi được tìm thấy; kind không được đọc thì lỗi; kết quả quá dài thì có dòng nói phần còn lại; không có kết quả thì thông báo có gợi ý | S2, S6, S7 |
| Assistant | Item cũ hơn giới hạn cũ vẫn được tìm thấy; `kinds` lọc đúng | S1 |
| API | `q` cho cùng thứ tự với use case; `q` rỗng vẫn xếp theo key | S8 |
| Model request | Snapshot của role có `entries_search`; snapshot của assistant không đổi sau R1 | S10 |
| Definition | Duyệt mọi role: role có mode `tool_loop` thì có `entries_search`; role có mode `structured_output` thì không có tool | S11 |

## 11. Quyết định chờ nhóm

1. **Thứ tự của route HTTP khi có `q`.** Đề xuất: xếp theo điểm, phân trang theo vị trí như hiện nay. Ô tìm kiếm trên web sẽ thấy thứ tự khác so với bây giờ (hiện xếp theo key).
2. **Eval trước khi merge PR 4.** Mọi role chạy loop có thêm một tool, nên cách agent làm việc thay đổi. Cần eval với model thật để so với baseline, và eval tốn credit.
3. **Trọng số của field và hệ số cho từ chỉ khớp khi bỏ dấu.** Giá trị khởi đầu là 4, 2, 1 và 0,5, chọn để key và tiêu đề đứng trên và từ đúng dấu đứng trên. Các giá trị này được chỉnh bằng bộ truy vấn có nhãn của S12, không chỉnh bằng cảm nhận. Nhóm cần duyệt 20 truy vấn và item đúng của chúng.

## 12. Checklist

- [x] R1: tool của assistant có tham số riêng, snapshot không đổi (PR #320).
- [x] R2: placeholder là tên field của `AgentSettings` và test placeholder (PR #321).
- [x] R3: `ReadScope` sang `read_scope.py`, commit chỉ di chuyển (PR #321).
- [x] R5: `tools_of_every_loop_role` trong schema và trong `AgentRoles.execution_of`, danh sách rỗng (PR #321). PR này cũng tách `RunDefaultsRules` sang `run_defaults_rules.py` và đổi tên tool `search` thành `web_search`.
- [x] `shared/texts/keyword_ranking.py` dùng lại `plain_text`, với test unit, benchmark và bộ truy vấn có nhãn. Bộ 20 truy vấn lấy item của hai project eval ngày 2026-12-28 (`food-bank`, `vet-clinic`); cả 20 truy vấn có item đúng trong ba kết quả đầu, ngưỡng của test là 18. Nhóm vẫn cần duyệt các truy vấn và item đúng.
- [x] `KindLayout.text_fields` lấy từ content schema.
- [x] `artifacts/domain/item_search.py` không import shared code; `ProjectItemSearch` với hai port; `SqlItemSearchCandidates`, `KeywordItemRanker`, facade `project_item_search`; test hợp đồng của adapter.
- [x] Thêm hàng lý do cho việc Assistant import Artifacts vào bảng import của target design.
- [x] `search_items` dùng use case; route HTTP dùng cùng ranker và cùng `searchable_text_of` (xem mục 14); xóa `matches` và `assistant_read_max_searched_items`.
- [x] `transcript_search` dùng phép khớp chung.
- [x] `entries_search`, mô tả viết theo prompt-writing, `tools_of_every_loop_role`, catalog `tools`, ba bản của definition.
- [x] `x-search-excluded: true` trên field `text` của `source_document`, `KindLayout` đọc key này, test: chữ chỉ có trong `text` của nguồn thì không ra kết quả.
- [x] Rà prompt của các role có quy trình đọc tuần tự (`validator`). Không mâu thuẫn: validator phải đọc hết mọi requirement để kiểm, và `entries_search` không thay bước đó, nên prompt giữ nguyên.
- [x] Cập nhật [03 Tools design](03-tools-design.md) mục 5.1 và 6, `API.md`, `assistance.md`.
- [ ] Eval khi nhóm đồng ý.

## 13. Phản biện bản đầu

Bản đầu của tài liệu này (cùng ngày) được rà lại theo target design và các skill clean-architecture-python, evolutionary-modular-architecture, solid-principles, clean-code và naming. Các mục trên đã sửa theo bảng dưới.

| # | Vấn đề của bản đầu | Nguyên tắc | Cách sửa |
|---|---|---|---|
| 1 | Domain của Artifacts gọi thẳng `keyword_ranking` của shared code | Luật 4 của target design: chỉ `infrastructure` import shared code; không nới contract cho vừa code | Port `ItemTextRanker` ở application, adapter `KeywordItemRanker` ở infrastructure; domain chỉ còn kiểu và hàm thuần (mục 6.1, 6.3) |
| 2 | `Tool[ArgsT]` generic trong R1 không qua type check khi gom nhiều tool vào một tuple | Liskov và variance: `run` nhận `ArgsT` làm tham số | `Tool` không generic, kiểu cụ thể nằm trong factory `assistant_read_tool` (R1) |
| 3 | Hợp đồng "adapter full-text trả ít hơn nhưng không mất item nào" không kiểm được, vì tokenizer của database khác | Liskov | Adapter chỉ lọc OR theo dạng bỏ dấu, trả thừa không trả thiếu; một bộ test hợp đồng chung (mục 6.3, 10) |
| 4 | Viết mới phần chuẩn hóa và cắt đoạn trích | Clean code (DRY), quy tắc tìm trước khi viết | Dùng lại `collapse_whitespace`, `page_of`, `shorten` của `plain_text` (mục 6.2) |
| 5 | `search_items` là tên của hàm domain, tool assistant và hàm route | Naming: một từ, hai nghĩa | Domain chỉ còn `searchable_text_of`; tên `search_items` chỉ còn ở tool assistant (giữ vì là tên tool mà model gọi) và hàm route sẵn có |
| 6 | `RankableText.document_id`: "document" trong project này là artifact | Naming: một từ, hai nghĩa | `TextToRank.text_id` |
| 7 | `best_field` ở shared và `matched_field` ở domain | Naming: một khái niệm, hai từ | `matched_field` ở mọi nơi |
| 8 | Key `excerpt` trong kết quả `detailed` trùng field `excerpt` của `source_document` | Naming: một từ, hai nghĩa trong cùng output | `match_excerpt` |
| 9 | `total`, `excerpt_chars` không nói rõ là gì và là giới hạn | Naming: tên của quantity | `match_count`, `max_excerpt_chars` |
| 10 | `common_tools`: "common" là từ chung chung | Naming: vague word | `tools_of_every_loop_role` |
| 11 | `ItemMatch[ItemT]` và `ItemSearchResult[ItemT]` generic trong domain | Clean code (KISS) | Domain trả id; use case ghép lại thành `FoundItem` với `ItemEntry` |
| 12 | Kết quả trả key; hai item có thể trùng key | Đúng đắn | Trả id của item |
| 13 | Trọng số và hệ số 0,5 chọn theo cảm nhận, không có cách đo | Yêu cầu phải đo được | Yêu cầu S12 với 20 truy vấn có nhãn |
| 14 | Benchmark chạy trên CI | Giới hạn GitHub Actions | Marker riêng, chạy trên máy dev khi đổi `keyword_ranking` |
| 15 | Bảng import của target design chưa có lý do cho Assistant import Artifacts | Luật 8 của target design | Thêm hàng ở PR 3 (checklist) |

Các điểm đã xét và giữ nguyên:

- `BUILDERS` là dict trung tâm: vẫn là Registry hợp lý (mục 8, "Phần không refactor").
- Workflow gọi `rank_by_keywords` thay vì dùng use case: bắt buộc, vì chỉ bộ nhớ của bước có thay đổi chưa lưu. Logic vẫn nằm một chỗ, vì cả hai đường dùng `searchable_text_of` và `rank_by_keywords`.
- Mỗi lần gọi `entries_search` dựng lại văn bản của mọi item. Với khoảng 260 item, chi phí này nhỏ hơn nhiều so với một lần gọi model. Chỉ thêm cache khi benchmark S9 cho thấy cần.

## 14. Khác biệt giữa phần đã làm và thiết kế

| # | Thiết kế | Phần đã làm | Lý do |
|---|---|---|---|
| 1 | Mọi từ khớp nguyên từ | Từ cuối của truy vấn (khi không nằm trong ngoặc kép và không bị loại trừ) khớp cả phần đầu của từ dài hơn, với hệ số 0,5 | Người gõ thường chưa gõ hết từ cuối; route HTTP đã có test tìm `REQ-00` ra `REQ-001`. Meilisearch dùng cùng quy ước |
| 2 | Chưa nói rõ AND hay OR | Item phải chứa mọi từ và mọi cụm bắt buộc (AND); từ có `-` loại item | Kết quả ít hơn và đúng hơn; câu trả lời "không có kết quả" gợi ý bỏ bớt từ |
| 3 | Một từ là một chuỗi | `KeywordTerm(words, matches_prefix)`: một từ hay một cụm là một term, cụm khớp từng từ liền nhau | Một kiểu cho cả từ lẻ và cụm, nên phép khớp và BM25 không rẽ nhánh |
| 4 | Route HTTP gọi use case | Route giữ truy vấn SQL riêng, vì nó lọc theo `review_status` và `run_id` mà use case không có; nó xếp hạng bằng cùng `KeywordItemRanker` và cùng `searchable_text_of` | Cùng field và cùng thứ tự (S8), có test so thứ tự của route với use case; thêm hai bộ lọc vào use case chỉ khi caller thứ hai cần |
| 5 | `ItemSearchResult` | `FoundItems(items, match_count)` ở application, `ItemMatch` ở domain | Domain trả id, use case ghép item (mục 13, hàng 11) |
| 6 | Setting `max_excerpt_chars` cho workflow | Thêm cả `assistant.reads.max_excerpt_chars` (`assistant_read_max_excerpt_chars`) = 240 | Assistant có nhóm setting riêng |
| 7 | `entries_search` bọc `ItemRecord` trong class có thuộc tính của `SearchableItem` và đọc id bằng `parse_item_id` | Domain có thêm `searchable_fields_of(kind, key, content)`; tool đặt tên mỗi item theo vị trí của nó trong danh sách được tìm | Item chưa lưu của bước và fake trong test không có id dạng UUID |
| 8 | Hai item có thể khớp như nhau | Khi điểm bằng nhau, thứ tự đầu vào được giữ: theo key ở route và use case, theo thứ tự của `ReadScope` ở tool | Thứ tự ổn định giữa các lần gọi |
| 9 | `search_items` cắt kết quả bằng `truncate` | Dòng "N more items" luôn còn: kết quả giữ chỗ cho dòng này và chỉ hiện item vừa đủ chỗ | Model biết còn bao nhiêu item khớp kể cả khi kết quả dài |

