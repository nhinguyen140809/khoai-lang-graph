# 14. Cấu hình của role là data

- **Loại tài liệu:** thiết kế, đã chọn ngày 2026-12-15 (role spec là data trong definition, theo mục 4 và 5).
- **Nội dung:** cách prompt của role được đưa vào request; phần nào của một role đang nằm trong code mà nên thành data; definition cần thêm gì để code chỉ đọc.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Ba nơi giữ một role](#1-ba-nơi-giữ-một-role)
- [2. Prompt của role trong request](#2-prompt-của-role-trong-request)
- [3. Hiện trạng: phần đã là data và phần còn trong code](#3-hiện-trạng-phần-đã-là-data-và-phần-còn-trong-code)
- [4. Role spec trong definition](#4-role-spec-trong-definition)
- [5. Catalog: phần code mà definition chọn](#5-catalog-phần-code-mà-definition-chọn)
- [6. Kiểm tra](#6-kiểm-tra)
- [7. Kế hoạch](#7-kế-hoạch)
- [8. Checklist](#8-checklist)

## 1. Ba nơi giữ một role

| Nơi | Giữ gì | Ví dụ | Đổi thế nào |
|---|---|---|---|
| File prompt `<role>.v<n>.md` | Chỉ dẫn gửi cho model: vai trò, mục tiêu, quy trình, luật, mô tả từng input | `analyst.v2.md` | Tạo version mới của file, rồi trỏ definition tới version đó |
| Definition `definition.v<n>.json` | Lựa chọn và con số: role đọc gì, ngân sách bao nhiêu, dùng tool nào, giới hạn nào, đọc ký ức của ai | `agent_roles[].prompt_version` | Version mới của definition; run ghim version |
| Code | Cách làm: cách đọc một nguồn, cách chạy tool, cách kiểm tra, cách lưu | `ContextBuilder`, `entries_read`, `ChangeSet` | PR code, có test |

Theo luật này, chỉ dẫn gửi cho model chỉ nằm trong file prompt, còn các lựa chọn và con số chỉ nằm trong definition; code không chứa tên role hay con số chính sách mà nhận chúng từ definition. Cấu hình của environment (model nào, key nào) vẫn ở `models.yaml` và settings như hiện nay.

## 2. Prompt của role trong request

File `.md` của role vẫn là phần đầu của mọi request mà role đó gửi:

1. `modules/workflow/prompts.py` đọc file, kiểm tra front matter và các heading bắt buộc, bỏ comment HTML.
2. Phần System gồm `_common.v<n>.md` (nếu file khai `common`) rồi các section của role; phần User có các placeholder `{{ name }}` khai trong `inputs`.
3. `assemble_prompt` trả cặp message: system trước, user sau.

Trong target design (`04-context-design.md` mục 5), thứ tự giữ nguyên và chi tiết hơn: phần System của file prompt và định nghĩa tool là phần `FIXED` ở đầu (breakpoint cache 1), rồi phần `SLOW`, rồi task brief và dữ liệu của bước, rồi các lượt của loop. `ContextBuilder` render các section rồi gọi `assemble_prompt` để điền placeholder; nó không thay file prompt.

Thiết kế có một thay đổi so với hiện tại. Hiện front matter `inputs` của file prompt là nơi duy nhất liệt kê input. Trong target design, definition liệt kê section của material (mục 4), file prompt giữ mô tả của từng placeholder, và một test kiểm tra hai danh sách trùng nhau (mục 6).

## 3. Hiện trạng: phần đã là data và phần còn trong code

### 3.1 Đã là data trong `definition.v2.json`

`agent_roles` (`key`, `label`, `description`, `prompt_version`, cùng `reads` và `writes`: các artifact kind mà bước của role được đọc và ghi, và `execution` của role chạy kiểu `tool_loop`, hiện là analyst), `stages`, `nodes`, `edges` (builder vẫn viết tay trong `graph.py`), `artifact_kinds`, `item_kinds`, `link_types`, `tools`, `value_lists`, `persona_aspects`, `directive_kinds`, `export_templates`, `run_parameters_schema` (`max_turns`, `max_iterations`, số persona, số nguồn), `state_schema`.

### 3.2 Còn trong code

| Nơi | Hằng số hoặc logic | Loại | Nên chuyển tới |
|---|---|---|---|
| `nodes.py`, từng hàm node | Role nào nhận input nào (material), ghép `prompt_values` | Material | `material` của role (mục 4) |
| `nodes.py:3206` | `runs.message_history.max_interview_messages = 8` | Ký ức | Đã chuyển: `conversation.summary` của interviewer và persona_agent |
| `features/assistant/service.py:65`, `features/runs/executor.py:96` | `runs.message_history.max_messages = 8`, `runs.message_history.max_message_chars = 300` | Ký ức | Đã chuyển: `conversation.summary` của assistant (`kind: thread`); intent_router đọc cùng bản tóm tắt |
| `features/assistant/service.py:64` | `ASSISTANT_PROMPT_VERSION` | Version prompt | Đã đọc từ `assistance.v1.json`, definition của workflow thứ hai, trong đó assistant là role duy nhất |
| `config/app.yaml`, mục `agents.persona` | `max_answer_chars`, `max_knowledge_lines`, `max_knowledge_chars` | Giới hạn output và material | `output.max_chars`, ngân sách section của persona_agent |
| `nodes.py:1823` | `ITEM_WRITE_ATTEMPTS = 3` | Thử lại | `execution.max_attempts` |
| `nodes.py:128` | `SOURCE_EXCERPT_LENGTH = 400` | Material | Ngân sách section |
| `nodes.py:1024`, `1025` | `SALVAGE_SENTENCE_MIN`, `SALVAGE_SENTENCE_MAX` | Sửa output | Bỏ ở giai đoạn 6 (lỗi quay về model), không chuyển |
| `config/app.yaml`, mục `agents.corpus_search` | `max_rounds`, `max_searches`, `max_shown_pages`, `max_snippet_chars` | Giới hạn loop và tool | `execution.loop` và `tools[].limits` của corpus_builder |
| `prompts/_search_task.v1.md`, `prompts/_search_brief.v1.md`, `prompts/tools/search_web.md` | `SEARCH_TASK`, `BRIEF`, `SEARCH_TOOL_DESCRIPTION` | Chỉ dẫn gửi cho model, đã ở trong file | File prompt của corpus_builder và mô tả tool trong definition |
| `prompts/_planner_*.v1.md`, `_personas_*.v1.md`, `_specification_*.v1.md` | `PLANNER_CLARIFY_TASK`, `PLANNER_PLAN_TASK`, `PERSONAS_ASK_TASK`, `PERSONAS_WRITE_TASK`, `PERSONAS_REVISE_TASK`, `SPEC_ASK_TASK`, `SPEC_WRITE_TASK` | Chỉ dẫn gửi cho model, đã ở trong file | File prompt của planner |
| `review.py:28` đến `33` | Các giới hạn độ dài (`PROMPT_LENGTH`, `QUESTION_LENGTH`, ...) | Giới hạn của review | `question_rules` của definition, như ba giới hạn số lượng đã chuyển |
| `review.py:38` | `OTHER_LABEL` | Lời cho người dùng | Bảng chữ của definition (như `label` của role) |
| `routing.py:185` | `CHECKPOINT_ROUTES` | Cạnh của graph | `edges` (giai đoạn 7, `../definition-driven-graph.md`) |
| `executor.py:99` | `ENTRY_NODES` | Cạnh của graph | `entry` của definition (definition đã có khối `entry`; code dùng hằng số riêng) |
| Chưa có | Danh sách chặn của report | Material | `material.deny` (mục 4); `memory.recap_scope` đã có trong definition |

`prompts.py` ghi "no prompt text lives in Python", nhưng `corpus_search.py` và planner vẫn có chỉ dẫn gửi cho model trong code. Đây là vi phạm luật hiện có, không phải thiết kế mới.

## 4. Role spec trong definition

Mỗi phần tử của `agent_roles` mở rộng như sau. Tên field là đề xuất; giá trị là ví dụ của analyst.

```json
{
  "key": "analyst",
  "label": "Analyst",
  "description": "Extracts and analyzes requirements.",
  "prompt_version": 4,
  "execution": {
    "mode": "tool_loop",
    "tools": [
      { "name": "entries_overview" },
      { "name": "transcript_read" },
      { "name": "change_add_raw_requirement" },
      { "name": "change_supersede" },
      { "name": "change_review" },
      { "name": "step_submit" }
    ],
    "max_turns_parameter": "analyst_max_turns",
    "max_tool_calls_parameter": "analyst_max_tool_calls",
    "result_max_tokens": 2000,
    "clear_above_tokens": 42000
  },
  "material": {
    "sections": [
      { "source": "plan_topics", "stability": "project", "budget_tokens": 1000, "overflow": "refuse" },
      { "source": "personas_index", "stability": "project", "budget_tokens": 2000, "overflow": "index" },
      { "source": "task_brief", "stability": "step", "budget_tokens": 2000, "overflow": "refuse" },
      { "source": "transcripts_index", "stability": "step", "budget_tokens": 6000, "overflow": "index" },
      { "source": "analysis_index", "stability": "step", "budget_tokens": 4000, "overflow": "index" }
    ],
    "comments": "assigned_and_list",
    "deny": []
  },
  "memory": {
    "recap_scope": "upstream",
    "agent_notes": { "max_notes": 3, "max_chars": 300 },
    "previous_runs": 1,
    "recap_summary": { "tail_tokens": 2000, "summarize_after_tokens": 1500, "summary_prompt_version": 1 }
  },
  "output": { "max_chars": null }
}
```

Các role có hội thoại thêm `conversation`; `kind` là `interview` với interviewer và persona_agent, `thread` với assistant:

```json
"conversation": {
  "kind": "interview",
  "summary": { "tail_tokens": 1500, "summarize_after_tokens": 1000, "summary_prompt_version": 1 }
}
```

Ràng buộc của report được viết thành `deny` và `comments`:

| Role | `comments` | `deny` |
|---|---|---|
| persona_agent | `none` | `user_messages`, `comments`, `other_interviews`, `recaps_of_other_roles` |
| validator | `none` | `comments` |
| interviewer | `assigned` | |
| các role còn lại | `assigned_and_list` | |

`memory.recap_scope` theo `13-agent-memory.md` mục 5.2; `memory` và `conversation` đã có trong definition v2 và `assistance.v1`. Giới hạn của câu hỏi cho người dùng nằm ở `question_rules` cấp definition (đã làm ở definition v2 cho `max_questions`, `min_choices`, `max_choices`), không ở từng review point: mọi node hỏi dùng chung một bộ luật, và prompt, output model và phần kiểm tra câu hỏi đều đọc từ cùng nguồn đó. Node nào cần luật riêng thì mới thêm trường ghi đè ở node đó.

## 5. Catalog: phần code mà definition chọn

Definition chỉ chọn từ những thành phần code đã có; code giữ cách làm:

| Catalog | Ở đâu | Phần tử |
|---|---|---|
| Source của material | `shared/agents/context.py` (phần trừu tượng: `Section`, `Overflow`) và `modules/workflow/` (phần business: đọc plan, đọc transcript qua public interface của module sở hữu dữ liệu, rồi dựng text cho model) | `plan_topics`, `personas_index`, `transcripts_index`, `analysis_index`, `spec_index`, `backlog_index`, `open_issues`, `task_brief`, `recap`, `conversation`, `comments_assigned`, `comments_list` |
| Tool | Danh mục tool của workflow | Theo `03-tools-design.md` |
| Overflow | `shared/agents/context.py` | `refuse`, `latest`, `index` (`RefuseOverflow`, `LatestOverflow`, `IndexOverflow`) |
| Phạm vi ký ức | `shared/agents/memory.py` | `own`, `upstream`, `run` |
| Mục bị chặn | module dựng material | `user_messages`, `comments`, `other_interviews`, `recaps_of_other_roles` |

Module sở hữu dữ liệu (artifacts, documents) chỉ trả dữ liệu qua public interface và không biết dữ liệu được hiển thị cho model thế nào. Cách hiển thị là phần dịch giữa model và domain, cùng chỗ với domain tool, nên thuộc workflow.

Thêm một nguồn hay một tool mới cần code; chọn nguồn, đổi ngân sách, đổi giới hạn, đổi phạm vi chỉ cần version mới của definition.

## 6. Kiểm tra

| Kiểm tra | Cách |
|---|---|
| Definition hợp lệ | JSON Schema của definition có `agent_roles[].execution`, `material`, `memory`, `conversation`, `output`; test đọc mọi version |
| Tên trong catalog | Mọi `source`, tool, `overflow`, `scope`, `deny` có trong catalog |
| Prompt và material khớp | Placeholder của file prompt trùng danh sách section của role |
| Ràng buộc của report | Bảng case: persona_agent không có `user_messages` hay `comments`; validator không có `comments`; test đọc definition, không đọc code |
| Không còn hằng số chính sách | `tests/architecture/policy_constants.py`: không thêm hằng số tên `MAX_*`, `*_LIMIT`, `*_TAIL`, `HISTORY_*` mang giá trị số trong module của agent. Đã có; hằng số cũ nằm trong baseline |
| Không có chỉ dẫn gửi cho model trong Python | `tests/architecture/model_text.py`: không thêm message gửi model có câu chữ viết trong code. Đã có; chỗ cũ nằm trong baseline |

## 7. Kế hoạch

Thuộc giai đoạn 7 (workflow điều khiển bằng definition) của `08-migration-plan.md`, sau giai đoạn 4 vì cần `ContextBuilder`:

| PR | Nội dung |
|---|---|
| 7.a schema của role spec | Schema của role spec trong definition: definition có `execution`, `material`, `memory`, `conversation`, `output` cho mọi role với giá trị bằng hằng số hiện tại, nên hành vi không đổi |
| 7.b material từ definition | `ContextBuilder` đọc `material` từ definition thay cho công thức viết trong code; snapshot test của [context design](04-context-design.md) mục 9 không đổi |
| 7.c prompt ra khỏi Python | Chuyển chỉ dẫn gửi cho model trong `corpus_search.py` và planner vào file prompt; role spec của assistant nằm trong definition `assistance` |
| 7.d giới hạn của review | Ba giới hạn số lượng đã ở `question_rules`; chuyển nốt các giới hạn độ dài |
| 7.e test của role spec | Test của mục 6 |

## 8. Checklist

- [ ] Prompt của role là phần đầu cố định của mọi request của role.
- [ ] Không còn chỉ dẫn gửi cho model trong code Python.
- [ ] Material, giới hạn, ký ức và ràng buộc của report của mỗi role đọc từ definition.
- [ ] Code chỉ giữ catalog nguồn, tool và cách kiểm tra.
- [ ] Test kiểm tra ràng buộc của report trên definition.
