# Nhật ký thay đổi

## [0.6.0] - 2026-12-06
- Lịch tự chạy `/lich them|xoa|tat|bat|baocao` và báo cáo `/baocao` (tự gửi 08:00, 20:00): `modules/scheduler.py`, dữ liệu `data/schedule.json`.

## [0.5.0] - 2026-12-06
- LLM gọi công cụ bằng `tools` gốc của Ollama (`OLLAMA_NATIVE_TOOLS`), tự lùi về cách JSON cũ nếu model không hỗ trợ; model không được tự đưa hàm xác nhận ghi tệp.
- Bot ghi mọi tác vụ vào SQLite (`task_manager`); `/dung` đánh dấu tác vụ `paused`.
- `OLLAMA_TIMEOUT_SEC` cấu hình được.

## [0.4.0] - 2026-12-06
- Nhập agent_router, planner, post_verifier, long_term_memory, task_manager, tools_registry từ phiên chat khác.
- `.bat` chạy `modules/fb_poster.py`; không chia chẵn/lẻ danh sách nhóm chọn tay; POST_FB không dùng `main.py` cũ.
- Sửa log bot không ghi file; bỏ đường dẫn cứng; chỉ mục tri thức bỏ qua file có token.

## v0.3.0
### Gọn mã
- `modules/common.py`: gom các hàm trước đây chép lặp ở 2-3 file (`normalize_text`, `clean_group_url`, `load_urls_from_file`, `browser_slug`, `get_profile_dir`, `get_executable_path`). Xóa khoảng 150 dòng trùng lặp ở `find_joined_groups`, `find_unjoined_groups`, `merge_groups`.
- `keywords.json`: một danh sách từ khóa mở rộng duy nhất (trước đây có 3 danh sách khác nhau ở `find_joined_groups`, `merge_groups`, `fb_poster`). Sửa file này để thêm/bớt từ, không cần sửa code.
### Thay đổi hành vi (có chủ đích)
- Từ khóa "can ho", "chung cu", "dat nen" nay mở rộng giống nhau ở cả ba module (trước đây chỉ `fb_poster` làm vậy).
- `fb_poster` khi lọc theo từ khóa BĐS nay cũng khớp thêm: biệt thự, nhà phố, cho thuê nhà, đất thổ cư, muabanre, raovat, hải phòng (các từ này vốn có ở hai module kia). Muốn chặt hơn thì xóa bớt trong `keywords.json`.
- `merge_groups` báo số nhóm ID số mà link không cho biết chủ đề; `fb_poster` vẫn kiểm tra tên nhóm trên trang trước khi đăng.
### Khác
- `.env.example` và HANDOFF ghi giá trị chủ dự án chọn: nghỉ 30s, 50 bài/trình duyệt/ngày.
- 81 kiểm thử; thêm kiểm thử chạy từng script độc lập từ thư mục bất kỳ (đúng cách `brain` gọi).

## v0.2.0
### Bảo mật
- Token và user id chuyển sang `.env`; thiếu cấu hình thì bot không chạy (trước đây `ALLOWED_USER_ID=0` là mở cho mọi người).
- Trợ lý AI không đọc được `.env`, `profiles`, `venv`, `.git` và không ghi được tệp mã/thực thi.
- Log che token; bỏ tin nhắn tồn đọng khi khởi động; chỉ nhận chat riêng từ chủ; nút bấm từ người lạ bị bỏ qua.
### Sửa lỗi
- `fb_poster`: thêm `--groups-file`; import `ThreadPoolExecutor`; hai trình duyệt không đăng trùng nhóm; lỗi tạm thời không làm mất nhóm; tắt tự xoay vòng đăng lại.
- `sync_drive`/`update_drive`: tách thư mục `code`/`knowledge`; `--update`; HANDOFF hai chiều thật.
- `find_joined_groups`: không ghi đè danh sách chung; `--limit` mặc định không giới hạn.
- `find_unjoined_groups`: không nhận nhầm "thành viên" là đã tham gia; nghỉ lâu hơn.
- `brain.detect_intent`: "tìm nhóm X đã tham gia" không còn bị hiểu thành xin tham gia nhóm mới.
### Tính năng
- Bot Telegram nút bấm, hàng đợi tác vụ, dừng khẩn cấp, nhận ảnh/file, `nd 1/2/12`, báo cáo thay đổi file, gửi video/nhạc về Telegram.
- Trần số bài mỗi ngày và nghỉ lâu hơn khi đăng bài.
- 67 kiểm thử (`pytest`).

## v0.1.0
- Mã gốc nhập vào git (đã xóa token).
