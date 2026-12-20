# 12. Thay đổi phía frontend theo contract mới

- **Loại tài liệu:** đánh giá ảnh hưởng.
- **Nội dung:** phần frontend phải đổi khi `API.md` và `DATA_SHAPE.md` bỏ sửa tay, thêm `inputs` cho version và thêm luật đặt tên item.
- **Phương pháp:** grep code trên `main` theo endpoint và tên field; đường dẫn tính từ `frontend/src`.
- **Ngày:** 2026-12-15.

## Mục lục

- [1. Tóm tắt](#1-tóm-tắt)
- [2. Thay đổi theo contract](#2-thay-đổi-theo-contract)
- [3. Mock và test](#3-mock-và-test)
- [4. Phần không đổi](#4-phần-không-đổi)
- [5. Thứ tự và cách chia PR](#5-thứ-tự-và-cách-chia-pr)
- [6. Checklist](#6-checklist)

## 1. Tóm tắt

| Contract đổi | Hệ quả ở frontend |
|---|---|
| Bỏ `PATCH /artifacts/{id}`, `POST /artifacts/{id}/items`, `PATCH /items/{id}` | Bỏ feature `modules/artifact/features/edit/` và nút sửa ở trang document, trang item |
| Bỏ `POST /artifacts/{id}/items/reorder`, `POST /items/{id}/move` | Bỏ hàm API và endpoint constant; hiện không có giao diện gọi |
| Bỏ `POST /projects/{id}/trace-links`, `DELETE /trace-links/{id}` | Bỏ feature `add-link` và `remove-link` của `modules/trace`; `GET` của trace link giữ |
| Restore và delete chỉ khi không có bước nào chạy, kèm `If-Match` | Feature `restore` thêm điều kiện và header; delete phải hiện các item phụ thuộc trước khi xác nhận |
| `change_reason` bỏ `user_edit`; version có `inputs` | Bỏ nhãn "Your edit"; danh sách version hiện input gây ra version |
| `allow_edits`, `modified_items` bỏ khỏi interrupt và resume | Code của module không dùng; chỉ mock dùng |
| `ItemRef` thêm `title`; text của agent kèm `mentions` | Mọi chỗ hiện item tham chiếu gọi bằng kind và title, key ở cuối và không bắt buộc |
| Role thành viên chỉ còn `owner`, `viewer` | Không có code dùng `editor`; không đổi |

## 2. Thay đổi theo contract

### 2.1 Bỏ sửa artifact và item

| Nơi | File | Việc |
|---|---|---|
| Feature | `modules/artifact/features/edit/` (form `EditArtifactForm`, `EditItemForm`, `ContentFieldInputs`, `EditFormFooter`, `EditRecordButton`, `DiscardChangesDialog`; hook `useUpdateArtifact`, `useUpdateItem`, `useEditForm`, `useEditingRecord`, `useEditRecordAction`, `useFocusOnEditEnd`, `useOpenDiscardChangesDialog`; store, schema, constants, utils và test) | Xóa cả thư mục |
| Entity | `modules/artifact/entities/items/items.api.ts`: `createItem`, `updateItem`; `modules/artifact/entities/artifacts/artifacts.api.ts`: `updateArtifact`; export tương ứng trong `modules/artifact/entities/index.ts` | Xóa hàm, body type và test của chúng |
| Widget gọi feature | `modules/documents/widgets/document/components/DocumentActionsMenu.tsx`, `LoadedDocument.tsx`; `modules/documents/widgets/item/components/ItemPage.tsx`, `ItemBody.tsx`, `ItemActionsMenu.tsx`; `modules/documents/widgets/dialogs/DocumentDialogs.tsx` | Bỏ menu item "Edit", trạng thái đang sửa và dialog bỏ thay đổi; trang item chỉ còn chế độ đọc |
| Input của content field | `modules/workflow/entities/components/content-input/` | Sau khi bỏ feature `edit`, đếm caller còn lại; không còn caller thì xóa |
| Endpoint | `shared/api/endpoints/api-endpoints.constants.ts` | Giữ `artifact`, `item` cho `GET`; không còn hàm gửi `PATCH` tới chúng |

Nút sửa được thay bằng hành động "Comment" trên item (FR `comments`), vì người dùng yêu cầu thay đổi qua comment, message hoặc câu trả lời review. Feature comment chưa có trên `main` (không có endpoint comment trong `api-endpoints.constants.ts`), nên PR bỏ sửa tay không thêm nút thay thế; trang item chỉ đọc cho tới khi có comment.

### 2.2 Bỏ sắp xếp và di chuyển item

| File | Việc |
|---|---|
| `modules/artifact/entities/items/items.api.ts`: `reorderItems`, `moveItem` | Xóa hàm và test |
| `shared/api/endpoints/api-endpoints.constants.ts`: `artifactItemsReorder`, `itemMove` | Xóa |

`ItemMove` (`previous`, `next`) trong `modules/documents/widgets/item/` là điều hướng giữa các item, không gọi endpoint di chuyển, nên giữ.

### 2.3 Bỏ thêm và xóa trace link

| Nơi | File | Việc |
|---|---|---|
| Feature | `modules/trace/features/add-link/`, `modules/trace/features/remove-link/` | Xóa cả hai thư mục |
| Entity | `modules/trace/entities/links/trace-links.api.ts`: hàm tạo link (`POST projectTraceLinks`) và hàm xóa link (`DELETE traceLink`) | Xóa hai hàm; giữ hàm đọc |
| Widget gọi feature | `modules/trace/widgets/dialogs/TraceDialogs.tsx`, `modules/traceability/widgets/chain/components/ChainNodeCard.tsx`, `ChainEdgeLine.tsx`, `modules/documents/widgets/item/components/ItemActionsMenu.tsx`, `RemoveLinkMenuItem.tsx` | Bỏ hành động thêm và gỡ link; xóa `RemoveLinkMenuItem.tsx` |
| Endpoint | `traceLink` | Xóa; `projectTraceLinks` giữ cho `GET` |

### 2.4 Restore và delete

| File | Việc |
|---|---|
| `modules/artifact/features/restore/` (`useRestoreVersion`, `RestoreVersionDialog`, `RestoreVersionMenuItem`) | Gửi `If-Match` với version đang xem; tắt menu item và ghi lý do khi project có run đang chạy một bước; xử lý `409` bằng thông báo và tải lại version |
| `modules/artifact/entities/items/items.api.ts`: `deleteItem` | Hiện chưa có giao diện gọi. Khi thêm: đọc `GET /items/{id}/trace?direction=forward`, hiện danh sách item phụ thuộc trong dialog xác nhận, gửi `If-Match`, cùng điều kiện "không có bước nào chạy" như restore |

Điều kiện "có bước đang chạy" lấy từ trạng thái run của project mà frontend đã có, không tính lại ở client; server vẫn trả `409` nếu điều kiện đổi giữa lúc mở dialog và lúc gửi.

### 2.5 Lịch sử version

| File | Việc |
|---|---|
| `modules/artifact/entities/revisions/revisions.constants.ts`: `changeReasonLabels.user_edit`, `changeReasonLooks.user_edit` | Xóa key `user_edit` |
| Schema của revision trong `modules/artifact/entities/revisions/` | Thêm `inputs: { kind: 'decision' \| 'message' \| 'comment', id }[]` |
| `modules/artifact/entities/revisions/components/VersionItem.tsx` | Hiện input gây ra version: câu trả lời review, message hoặc comment; mỗi input mở được bản gốc |

### 2.6 Tên của item

| File | Việc |
|---|---|
| `modules/artifact/entities/items/items.types.ts`: `itemRefSchema` | Thêm `title: z.string()` |
| Mọi component hiện `ItemRef` (item của step, item của message, item của directive) | Dùng `RecordName` với kind và title; key là `code` tùy chọn ở cuối |
| Text của agent (report của step, mô tả issue, câu hỏi và lựa chọn của review) | Đọc `mentions` đi kèm text; mỗi key trong text hiện bằng kind và title của `ItemRef` tương ứng, key thành tooltip. Key không có trong `mentions` hiện như chữ thường |

Trước khi làm, grep các chỗ đang render `.key` của item để liệt kê chỗ còn hiện key đứng một mình.

## 3. Mock và test

| File | Việc |
|---|---|
| `mocks/artifacts/handlers/item-edits.handlers.ts` và test của nó | Xóa handler tạo, sửa, xóa tay, sắp xếp, di chuyển; giữ restore và delete theo điều kiện mới |
| `mocks/artifacts/handlers/artifacts.handlers.ts` | Xóa handler `PATCH` |
| `mocks/artifacts/artifacts.changes.ts`, `artifacts.lookup.ts` | Bỏ `user_edit`; version của mock ghi `inputs` |
| `mocks/artifacts/artifacts.validators.ts`: `validateItemMove` và validator của sửa tay | Xóa |
| `mocks/artifacts/artifacts.problems.ts` | Bỏ điều kiện theo `allow_edits` |
| `mocks/trace/handlers/trace-links.handlers.ts`, `mocks/trace/trace-links.changes.ts`, `mocks/trace/validators/` | Xóa handler `POST`, `DELETE` và validator của luật tạo link; giữ `GET` |
| `mocks/interrupts/interrupts.validators.ts`, `interrupts.lookup.ts` và test | Bỏ `modified_items`, `allow_edits` |
| Test của các widget ở mục 2.1 và 2.3 | Bỏ kịch bản sửa, thêm và gỡ link |

Mock theo đúng contract mới: request tới route đã bỏ trả `404` như server.

## 4. Phần không đổi

- Form trả lời review (`modules/review/features/answer`): không gửi `modified_items`.
- Role thành viên: không có code dùng `editor`.
- Điều hướng `previous` và `next` giữa các item.
- Đọc trace link, ma trận, coverage và chuỗi nguồn gốc.

## 5. Thứ tự và cách chia PR

1. **Frontend trước backend.** Khi frontend bỏ caller trước, không màn hình nào còn gọi route sắp bị xóa, nên backend xóa route sau (issue #148) mà không làm hỏng giao diện.
2. **FE-1 `refactor/fe/remove-direct-edits`**: mục 2.1, 2.2, 2.3 và mock của chúng. Một PR vì cùng một thay đổi contract; nếu quá lớn, tách theo mục (edit, link) thành hai commit.
3. **FE-2 `feat/fe/restore-conditions`**: mục 2.4.
4. **FE-3 `feat/fe/revision-inputs`**: mục 2.5, sau khi backend trả `inputs`.
5. **FE-4 `feat/fe/item-names`**: mục 2.6, sau khi backend trả `title` trong `ItemRef` và `mentions`; test contract `backend/tests/test_api_item_names.py` hết pending cùng lúc.

Mỗi PR cắt từ `main`, cập nhật mock và hook của entity trong cùng PR.

## 6. Checklist

- [ ] Không còn hàm API gửi `PATCH`, `POST` hay `DELETE` tới artifact, item hay trace link ngoài restore và delete.
- [ ] `grep -rn "user_edit\|allow_edits\|modified_items" frontend/src` không còn kết quả.
- [ ] Restore gửi `If-Match` và bị tắt khi có bước đang chạy.
- [ ] Danh sách version hiện input của người dùng.
- [ ] Không chỗ nào hiện key của item đứng một mình.
