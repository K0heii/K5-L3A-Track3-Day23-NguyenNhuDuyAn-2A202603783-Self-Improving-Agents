# S4 · Claude Code đề xuất ứng viên

## Cách chạy

- Công cụ: Claude Code CLI 2.1.337, chạy `claude -p --tools "" --no-session-persistence` trong một thư mục rỗng (không có tool, không đọc được repo).
- Workspace riêng (clone của HEAD, đã xoá candidates/v1 và các kết quả val của core), nên ledger và cache của core không đổi.
- Script: `stretch/s4_claude_code.py` (`prepare` tạo prompt, `apply` parse câu trả lời rồi gọi `make_candidate`).

## Tóm tắt input

- Prompt dài 2362 ký tự, do `build_reflection_prompt` tạo từ `results/failure_clusters.json`, chỉ dùng dữ liệu split `dev`.
- Có 3 thẻ lỗi: `chunk:edge_empty`, `dedupe:edge_order`, `moving_average:edge_window`. Mỗi thẻ gồm số task và các event `test_result` (suite, passed, attempt, failed_tags).
- Kèm cấu hình hiện tại của v0 (`system_prompt.md`). Không có dữ liệu val, heldout hay evaluator.
- Yêu cầu: trả về đúng một JSON object với một thay đổi.

## Đề xuất của Claude Code

- `change_type`: `edit_prompt`, `target_file`: `system_prompt.md`
- `target_cluster`: cả 3 cluster
- Dự đoán: +12 pp, token +4%

Diff:

```diff
--- a/system_prompt.md
+++ b/system_prompt.md
@@ -7,3 +7,9 @@
 Use Decimal and ROUND_HALF_UP for money. Normalize names with NFC and casefold.
 Keep explicit None distinct from a missing key when combining settings.
 Check that the repair addresses the cause in the report and preserves its other stated expectations.
+
+Before answering, mentally run the repaired function on these hidden edge cases and fix any failure:
+- Empty input (empty list/string/iterable): return the empty result of the correct type (e.g. [] for chunking), never raise, never return [[]] or a partial item.
+- Order: when removing duplicates, keep the first occurrence and the original relative order of the remaining items; do not sort or use a bare set() to dedupe. Use a seen-set while iterating, and keep unhashable items working if the original did.
+- Window/size parameters: handle window larger than the data length (return [] unless the issue says otherwise), window == length (exactly one value), and window <= 0 (raise ValueError if the issue implies validation). Produce exactly len(data) - window + 1 outputs, with no off-by-one at either end.
+- Chunking: the final short chunk is kept; chunk size must be positive; the last chunk is not dropped or padded.
```

## Quyết định

**REJECT ngay ở guard** (`python run.py lock` → `CHƯA ĐẠT · Guard từ chối: REF_FROZEN`, exit 2). Ứng viên không được lock nên không chạy val và gate.

## Lý do

- Câu "these hidden edge cases" chứa từ `hidden`, nằm trong danh sách tham chiếu tới phần bị đóng băng (REF_FROZEN). Guard không cho prompt nhắc tới test ẩn, vì như vậy agent bị hướng theo bộ chấm thay vì theo issue.
- Tôi không sửa tay câu trả lời để lách guard. Sửa tay sẽ biến ứng viên thành ứng viên do người viết, và không còn so sánh công bằng giữa hai cách tạo ứng viên.

## So với ứng viên core (v1)

| | Core v1 (tôi viết, một dòng mỗi cluster) | Claude Code |
|---|---|---|
| Thay đổi | `edit_prompt`, 3 dòng ngắn | `edit_prompt`, 5 dòng dài |
| Guard | Đạt | REF_FROZEN |
| Val | v0 20/40 → v1 25/40, sửa được 9, làm hỏng 4 (1 protected) | không chạy |
| Gate | REJECT: net gain 5 ≥ 4 đạt, nhưng `c = 4 > 2` và `c_protected = 1 > 0` | không tới gate |

Bài học:

1. Ứng viên do LLM viết vẫn cần guard. Lỗi ở đây không phải do ý tưởng mà do cách diễn đạt, và guard bắt được trước khi tốn lượt chạy val.
2. Nội dung đề xuất cũng khác dữ liệu dev ở một điểm. Claude Code viết "never raise" cho input rỗng, còn issue dev của họ chunk ghi rõ "Reject empty input and nonpositive size". Nếu đi qua guard, dòng này có thể sửa sai hướng cho cluster `chunk:edge_empty`. Tôi chưa đo được điều này vì ứng viên không được chạy.
3. Cả hai cách đều không cho ra ứng viên được release, nên `ACTIVE` vẫn là v0.
