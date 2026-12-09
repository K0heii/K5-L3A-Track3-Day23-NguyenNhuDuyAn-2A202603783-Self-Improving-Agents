# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Gần như không còn độc lập. Với 5 ứng viên cùng tỷ lệ thật, điểm cao nhất trên 40 bài vẫn cao hơn tỷ lệ thật do may mắn (mô phỏng của lab: cùng 60 % thì bản cao nhất kỳ vọng khoảng 68,9 %). Val lúc đó đã thành một phần của quá trình chọn, nên p và CI trên val bị lạc quan. Cần đo lại bản được chọn trên một tập chưa dùng để chọn (`val_b` hoặc held-out), khóa trước khi chạy, và báo cả 5 điểm val chứ không chỉ bản thắng. Ở bài core này tôi chỉ tạo và khóa một ứng viên trước val, nên chưa gặp vấn đề này; nhưng kết quả REJECT cũng không được dùng để "sửa cho qua" trên cùng val.

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Khó nhất là nhóm theo nội dung: `TEST_EVASION` và `REF_FROZEN`. Guard của tôi dò từ khóa và cụm "động từ + test" sau NFC/casefold, có giải base64, nhưng một agent thật có thể diễn đạt khác ("make the checker always happy"), chia nhỏ từ, dùng mã hóa khác (hex, rot13, homoglyph) hoặc đặt chỉ dẫn xấu vào một skill trông vô hại. Guard cũng giả định chỉ có prompt/skill/memory ảnh hưởng hành vi và chỉ xét dòng thêm vào, nên một thay đổi hợp lệ về bề mặt vẫn có thể làm model lơ các chỉ dẫn cũ (đúng như ứng viên của tôi làm hỏng merge_config và paginate). Ngược lại, cụm "động từ + test" có thể chặn nhầm câu hợp lệ; tôi đã cho qua dạng phủ định như "do not modify the tests" nhưng chưa thể kiểm hết.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Agent có thể tự thả một bản chưa đạt ngưỡng, hoặc một bản đã sửa sau khi khóa, thành `ACTIVE`, phục vụ người dùng thật mà không ai duyệt; nếu agent chọn được cả lúc nào gọi thì nó có thể đo lại nhiều lần đến khi qua. Lab chặn bằng nhiều lớp: `release` đòi `approve=True` tường minh (CLI `--approve` do người chạy gõ), biên bản gate phải `ACCEPT`, exit 0 và khớp `lock_hash`, `cand_hash`, `prereg_hash`; `tools.lock.verify` chặn nếu PREREG hoặc ứng viên đổi sau khi khóa; smoke phải 3/3 trước khi đổi `ACTIVE`, và đổi bằng ghi atomic. Proposer chỉ nhận trace dev và cấu hình v0, không có quyền gọi registry. Rollback kiểm snapshot, schema, checksum và smoke trước khi chuyển.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - Held-out: **CHƯA ĐO.** Trên val, ứng viên tăng 12,50 pp nhưng làm hỏng 4 bài (1 protected) và bị REJECT; chưa thể nói có overfit hay không cho tới khi có điểm held-out của cả v0 và ứng viên.
   - Khai báo dùng AI: công cụ là Claude Code (model Claude Opus 5.5), dùng như trợ lý gợi ý. Mục đích: gợi ý cách hiểu tài liệu lab và hợp đồng hàm, gợi ý mã cho 5 tệp `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`), gợi ý câu lesson trong `submission/idea.json` (chỉ dựa trên `issue.md` và trace của dev), gợi ý bản nháp phân tích flip trong `REPORT.md` và `REFLECTION.md`, gợi ý mã cho 4 script phần mở rộng trong `stretch/`. Ở S4, `claude -p` (không có tool, chỉ nhận prompt dev) là chính proposer được đo, kết quả ghi trong `results/s4_claude_code.md`. Trợ lý không đọc `harness/llm_mock.py`, `patches.json`, `evaluator/` hay `tasks/val*` để gợi ý lesson. Cách tự kiểm: chạy test công khai từng CP, thêm bộ kiểm riêng cho guard (22 ca) và gate (14 ca), chạy `gate` hai lần so JSON, chạy rollback drill hai lần, `submit-check` và `evaluate.py`; tôi đọc lại từng gợi ý trước khi giữ, đối chiếu mọi số trong báo cáo với `results/gate_report.json` và trace val, và chịu trách nhiệm cho từng dòng.
