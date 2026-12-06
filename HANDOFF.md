# HANDOFF — CrazyTop (`D:\JARVIS_AI`)

## 1. Mục tiêu & Tổng quan hệ thống
- **Tool hiện tại:** Trợ lý tự động hóa & điều khiển từ xa qua Telegram chạy trên PC cá nhân (`D:\JARVIS_AI`), kết hợp LLM cục bộ qua Ollama (`qwen2.5:3b` / `qwen2.5:7b`) với các module tự động hóa trình duyệt (Chrome & Cốc Cốc) cho Facebook và quản lý tri thức cá nhân.
- **Mục tiêu cuối:** Vận hành ổn định liên tục từ xa qua Telegram (nhắn lệnh tự nhiên, gửi ảnh/file/nội dung, chạy file `.bat`, dừng khẩn cấp, nhận báo cáo kết quả) và hỗ trợ sáng tác/quản lý tri thức mượt mà trên máy cá nhân.

## 2. Cấu hình & Môi trường cốt lõi
- **Thư mục dự án:** `D:\JARVIS_AI` (dùng môi trường ảo `venv`, trên PowerShell ưu tiên `Set-Location D:\JARVIS_AI`).
- **Telegram Bot:**
  - `BOT_TOKEN`: `9046457182:AAFClRNL3gJhWZIjhN5Bvlrky183TOMf8oc`
  - `ALLOWED_USER_ID`: `541277175`
- **Model AI:** `qwen2.5:3b` (ưu tiên phản hồi nhanh) và `qwen2.5:7b` qua Ollama.
- **Các file `.bat` hiện có:** `Chay_Ca_2.bat`, `Chay_Chrome.bat`, `Chay_CocCoc.bat` (cùng các file hướng dẫn/xuất tạm `.txt` khi cập nhật code).

## 3. Tiến độ hiện tại
- **Cầu nối Telegram ↔ Brain (`telegram_bot.py` & `brain.py`):**
  - Đã nối `telegram_bot.py` với `brain.py` (`chat_with_ollama`, `detect_intent`, `build_module_args`, `run_module`, `run_post_fb_50_50`, `auto_clean_browser_groups`).
  - Dùng `threading` để chạy tác vụ tự động hóa ở luồng nền, tránh treo bot khi trò chuyện.
- **Điều khiển file `.bat` & Dừng khẩn cấp:**
  - Hỗ trợ lệnh `/ca2`, `/chrome`, `/coccoc` để chạy trực tiếp các file `.bat` có sẵn.
  - Hỗ trợ `/dung` hoặc `/stop` để ngắt các tiến trình module/main và đóng `chrome.exe` / `browser.exe`.
- **Quản lý dữ liệu từ xa & Báo cáo:**
  - Sửa nhanh `noidung.txt` qua tin nhắn (`nd 1: ...`, `nd 2: ...`, `nd 12: ...` / `sửa nội dung ...`).
  - Nhận ảnh (lưu vào `pic\`) và file `.txt` (lưu vào `data\chrome\` hoặc `data\coccoc\`) kèm bí danh caption.
  - Báo cáo sau tác vụ thống kê số dòng thay đổi ở các file kết quả (`clean_*.txt`, `joined_*.txt`, `unjoined_*.txt`, `data/da_dang.txt`) và trích danh sách mẫu để copy nhanh.
- **Tải video đa nền tảng & Tách nhạc MP3 (`modules/video_downloader.py`):**
  - Hỗ trợ tải video `.mp4` và tách nhạc `.mp3` từ Facebook, TikTok, YouTube về `D:\JARVIS_AI\downloads`, nhận diện từ khóa ngắn gọn như `nhạc <link>`, `tách nhạc <link>`, `mp3 <link>`.
- **Tri thức & Đồng bộ Drive (`modules/update_drive.py` & `modules/sync_drive.py`):**
  - Tổ chức bộ nhớ trong `D:\JARVIS_AI\knowledge` (`novel`, `coding`, `real_estate`, `workflows`, `general`) và đồng bộ chốt phiên trên Google Drive.
  - Hỗ trợ lệnh `/update` đẩy file `.py` lên `gdrive:CrazyTop` và kéo `HANDOFF` về `D:\JARVIS_AI`.

## 4. Các quyết định quan trọng & Lý do (Không gợi ý lại hướng cũ)
- **Giữ nguyên cấu trúc thư mục gốc (`D:\JARVIS_AI`, `chrome`, `coccoc`):** Không đổi tên thư mục gốc hay thư mục trình duyệt thành `X`, `1`, `2` trên ổ đĩa để tránh làm hỏng `venv` và các đường dẫn cứng trong script. Thay vào đó, dùng **bí danh `1` (Chrome), `2` (Cốc Cốc), `12` (Cả 2)** ngay trong `telegram_bot.py`.
- **Ưu tiên `qwen2.5:3b` cho phản hồi nhanh:** Model lớn hơn chạy CPU cao dễ gây trễ/timeout trên máy hiện tại; giữ `qwen2.5:3b` cho tác vụ tương tác/điều khiển nhanh.
- **Luôn xuất code đầy đủ ra file `.txt` khi cập nhật:** Người dùng muốn nhận bản code hoàn chỉnh kèm sẵn `BOT_TOKEN` và `ALLOWED_USER_ID` qua file `.txt` để tránh lỗi thụt dòng khi sao chép.
