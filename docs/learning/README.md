# Learning

Thư mục này chứa study note: kiến thức nền cần biết trước khi đọc thiết kế của hệ thống. Note trình bày khái niệm và cơ chế chung; quyết định riêng của khoai-lang-graph nằm ở [`docs/architecture/agent-harness/`](../architecture/agent-harness/README.md).

| Note | Nội dung | Nên đọc khi |
|---|---|---|
| [LLM agent API fundamentals](llm-agent-api-fundamentals.md) | Cơ chế của LLM API: tính stateless, agent loop ở mức lời gọi API, streaming, connection, token, prompt caching, quản lý context, case study Claude Code, khác biệt giữa provider, chuyển từ CLI sang web app nhiều người dùng | Cần hiểu chi phí, cache và cách một agent gọi API |
| [Agent harness concepts](agent-harness-concepts.md) | Các thành phần của một agent harness: kiểu workflow và agent, tool, context, compaction, memory, control, prompt injection, tracing, evaluation | Trước khi đọc bộ tài liệu agent harness |

Note agent harness concepts trước đây là file `01-harness-concepts.md` trong `docs/architecture/agent-harness/`; note được chuyển sang đây ngày 2026-12-16 cùng các phần kiến thức nền của các file khác trong bộ tài liệu đó (định nghĩa memory theo CoALA, các cách làm compaction, các pattern chống prompt injection).
