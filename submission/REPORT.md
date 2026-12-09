# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` cho toàn bộ core (dev, propose, val theo cặp, smoke), model ghi trong trace là `qwen/qwen3-coder-30b-a3b-instruct`, seed 2311, run val `val-263a109ec556400997773d85f3741c8c`. Không gọi API thật. Chạy bằng Python 3.12.16 trong WSL Ubuntu vì trên Windows `tools/gen_tasks.py` (tệp frozen) ghi CRLF nên preflight báo `task_hashes_ok: false`; dữ liệu tác vụ trong repo vẫn khớp checksum. |
| Lý do chọn ngưỡng trước val | Khóa ở CP2, trước khi có ứng viên và trước mọi lượt v1-val. `min_net_gain` = 4: trên 40 cặp, b − c ≥ 4 tương đương +10 pp, đủ lớn để không chỉ là dao động vài bài. `max_broken` = 2: tăng ròng không được che việc làm hỏng nhiều bài v0 vốn đạt. `max_protected_broken` = 0, `max_critical` = 0, `smoke_required` = 3 là mức cố định. `max_token_increase_pct` = 20: chặn kiểu "cải thiện" bằng cách nhồi thêm context. `require_significance` = false, `alpha` = 0,10: với n = 40 McNemar ít lực, nên vẫn báo p và CI 90 % nhưng không dùng p làm ngưỡng chặn. |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không. `used_example: false`, `edited_by_human: false`. Ứng viên sinh bằng `python run.py propose` từ `submission/idea.json`; không lấy câu chữ từ `candidates/example_v1/`. |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | 748a0d62efcbc63f7d0d71bc0b8c5320b2591846b95ceb073629a67134d3a7de |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 20 pp |
| Dự đoán Δtoken | 13 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 16 / 9 / 4 / 11 |
| Hồi quy protected | 1 |
| Δpass | 12,50 pp |
| McNemar exact p | 0,2668 |
| Khoảng tin cậy 90 % | -2,50 đến 27,50 pp |
| Δtoken | 10,80 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Lesson gồm 3 câu, mỗi câu một cụm dev (mỗi cụm 3 tác vụ, cả 3 đạt suite visible nhưng trượt evaluator). (1) "Chunk: reject empty input and size <= 0; keep the last partial batch." ← `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`, tag `edge_empty`; issue ghi "Reject empty input and nonpositive size" và "keep the final partial batch". (2) "Dedupe: keep first occurrences in input order; do not sort or use set." ← `dev-dedupe-0ca8583033`, `-8b4a15e2ea`, `-d3da4beb4a`, tag `edge_order`; issue ghi "Keep the first occurrence of each item in encounter order. Accept lists as items", source gốc dùng `sorted(set(items))`. (3) "Moving average: reject window <= 0 or window > len(items)." ← `dev-moving-average-67f4d2b7bd`, `-e03ee8f35c`, `-fb26dc304b`, tag `edge_window`; issue ghi "Reject a nonpositive window and a window longer than the input, including empty input". |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | **REJECT**, `python run.py gate` thoát 1 (chạy hai lần ra cùng JSON). Hai ngưỡng bị vi phạm: `max_broken` (c = 4 > 2) và `max_protected_broken` (c_protected = 1 > 0). Các ngưỡng còn lại đạt: b − c = 5 ≥ `min_net_gain` 4, Δtoken 10,80 % ≤ 20 %, critical = 0. `require_significance` = false nên p = 0,2668 chỉ để báo cáo; CI 90 % [-2,50; 27,50] pp chứa 0. Không release, `ACTIVE` giữ v0; rollback drill smoke 3/3, chặn được snapshot không tương thích. |
| Δpass và Δtoken: dự đoán so với đo thật | Δpass dự đoán +20 pp, đo được +12,50 pp (20/40 → 25/40): đoán quá cao 7,5 pp, vì hai trong ba họ được nhắc (chunk, moving_average) không cải thiện và có 4 bài bị làm hỏng. Δtoken dự đoán +13 %, đo được +10,80 % (466,55 → 516,93 token/tác vụ): gần đúng, hơi cao; lesson dài 199 ký tự (~49 token) cộng vào prompt mỗi tác vụ. |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | 13 flip. **b = 9:** cả 5 bài dedupe (`edge_order` → đạt; gồm bài protected `val-dedupe-461eceb584`), đúng họ có câu lesson riêng; thêm 4 bài ở họ không được nhắc trong lesson: `val-merge-config-ab1d9cd77f` (`edge_none`), `val-normalize-name-9e8f1ddaab` (`edge_unicode`), `val-parse-ts-8ddd7cdd5c` (`edge_tz`), `val-round-money-a9c0827bec` (`edge_rounding`). **c = 4:** `val-merge-config-47b56aaf6e` (**protected**) và `val-merge-config-49cb7a0c98` chuyển sang trượt `edge_none`; `val-paginate-5fb5a41903` và `val-paginate-f342dc4d55` chuyển sang trượt `edge_bounds`. Cả 4 bài hỏng thuộc họ lesson không nhắc tới, nên nhiều khả năng thêm chỉ dẫn ca biên cho họ khác làm model lơ các chỉ dẫn sẵn có của v0 ("Keep explicit None distinct…", "Pagination must return empty past the end"). **Không đổi:** chunk 0/5 và moving_average 0/5 ở cả hai bản, vẫn trượt `edge_empty`/`edge_window`: câu lesson cho hai họ này không có tác dụng ở mock. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Chỉ 40 cặp, 5 bài mỗi họ, 8 bài protected: một bài đổi kết quả là 2,5 pp, và quyết định phụ thuộc vào 1 bài protected. CI 90 % rộng 30 pp và chứa 0, p = 0,27: chưa đủ bằng chứng cả về mức tăng. Kết quả là của mode mock, một lượt, một seed; ở live b có thể dao động (BENCHMARK ghi b của cùng ứng viên đổi 2–4 giữa các lượt). Ở đây chỉ thử một ứng viên và khóa trước val nên chưa có thiên lệch chọn ứng viên; nếu thử nhiều bản rồi chọn bản tốt nhất trên val thì điểm val sẽ bị thổi phồng (winner's curse) và cần tập riêng như `val_b` để kiểm lại. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO.** Giảng viên đo held-out sau freeze (commit `2365a2f`, `ACTIVE` = v0) trên cả v0 và ứng viên đã khóa. |
| Bước tiếp theo và cách kiểm chứng | Vì REJECT: (1) Thu hẹp ứng viên về đúng một họ có tác dụng (dedupe) để tránh làm hỏng merge_config/paginate, và đề xuất lại từ trace dev mới, không dựa vào kết quả val này. (2) Với chunk và moving_average, thử dạng thay đổi khác (một skill riêng cho kiểm tra đầu vào thay vì nối prompt). (3) Mỗi bản mới phải qua guard, khóa trước khi chạy, so theo cặp với cùng PREREG; vì val đã bị xem, kiểm lại trên `val_b` hoặc held-out và theo dõi riêng c và c_protected ở merge_config và paginate. |
