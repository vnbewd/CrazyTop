# HANDOFF - CRAZYTOP (D:\JARVIS_AI)
Cập nhật: 09/12/2026

## 1. Trạng thái hiện tại (Đã hoàn thành)
- **Quét & lọc nhóm chung 2 trình duyệt (`Loc_Nhom_Da_Tham_Gia.bat`, `modules/merge_groups.py` - bản v28):**
  - Mục 3: Quét **song song** Chrome và Cốc Cốc cùng lúc, sau đó tự động lọc giao nhau.
  - Mục 4: Lọc giao nhau theo từ khóa trên cả **tên nhóm + link** (giữ được cả link ID số). Đã mở rộng từ đồng nghĩa cho BĐS (`bds`, `bat dong san`, `nha dat`, `dat nen`, `nha pho`, `du an`, `nha gia`, `mua ban`) và khu vực (`an duong`, `hai phong`, `hp`).
  - Mục 5: Lấy **toàn bộ nhóm chung** giữa Chrome và Cốc Cốc (`--all-common`), không lọc từ khóa.
  - Kết quả lọc lưu tại `D:\JARVIS_AI\data\shared\clean_groups.txt` (không ghi đè `groups.txt` riêng của Chrome/Cốc Cốc).

- **Auto đăng bài (`modules/fb_poster.py` - bản v30):**
  - Gặp nhóm chợ / nhóm không có nút đăng (`Bạn viết gì đi` / `Write something`): tự động bỏ qua **và xóa luôn** link đó khỏi file danh sách nhóm đang chạy.
  - Chống đăng trùng khi dừng đột ngột: đọc lại `da_dang.txt` trước mỗi nhóm; mở lại tool sẽ tự bỏ qua các link đã đăng và chạy tiếp phần còn lại.
  - Cấu hình giãn cách an toàn (sửa trực tiếp đầu file hoặc truyền qua CLI):
    - `DEFAULT_MIN_DELAY = 35` (`--min-delay`)
    - `DEFAULT_MAX_DELAY = 75` (`--max-delay`)
    - `DEFAULT_BATCH_SIZE = 10` (`--batch-size`)
    - `DEFAULT_BATCH_REST = 900` (`--batch-rest`, 15 phút)

## 2. File đang sử dụng chính
- `D:\JARVIS_AI\Loc_Nhom_Da_Tham_Gia.bat`
- `D:\JARVIS_AI\modules\merge_groups.py`
- `D:\JARVIS_AI\modules\fb_poster.py`
- `D:\JARVIS_AI\data\shared\clean_groups.txt`

## 3. Việc tiếp theo (Nếu cần tinh chỉnh)
- Theo dõi thực tế khi chạy `Chay_Ca_2.bat` với nhịp nghỉ mới (35–75s/bài, nghỉ 15 phút sau mỗi 10 bài).
- Nếu cần chỉnh nhịp nhanh/chậm hơn cho từng nick, truyền tham số `--min-delay`, `--max-delay`, `--batch-size`, `--batch-rest` vào `Chay_Chrome.bat` / `Chay_CocCoc.bat`.