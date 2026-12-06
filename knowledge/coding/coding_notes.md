# KỸ NĂNG & GHI CHÚ VIẾT TOOL (CRAZYTOP)

## 1. Môi trường & Cấu hình hệ thống
- Thư mục gốc: `D:\JARVIS_AI`
- Máy chạy: Dual Xeon v3, 64GB RAM, Windows.
- Python venv: `D:\JARVIS_AI\venv\Scripts\python.exe`
- Trình duyệt sử dụng: Google Chrome & Cốc Cốc (tái sử dụng profile có sẵn trong `profiles\chrome` và `profiles\coccoc`, tuyệt đối không tạo profile trắng bắt đăng nhập lại).
- Kích thước cửa sổ: Chỉ thiết lập nửa màn hình bên trong tool `JARVIS_AI`, không áp dụng toàn cục.

## 2. Quy tắc Playwright & Facebook Automation
- Luôn dùng `launch_persistent_context` với `user_data_dir` trỏ tới profile có sẵn.
- Thêm `--disable-blink-features=AutomationControlled` để giảm phát hiện automation.
- Khi tham gia nhóm (`find_unjoined_groups.py`):
  + Kiểm tra bỏ qua nhóm đã tham gia ở 3 tầng: file `joined_<browser>.txt` / `joined_groups.txt`, nhãn trạng thái trên kết quả tìm kiếm, và kiểm tra nút "Đã tham gia" / "Đã gửi yêu cầu" trực tiếp trên trang nhóm.
  + Hỗ trợ `--from-file` đọc từ `unjoined_<browser>.txt`, nếu chưa có thì fallback sang `unjoined_groups.txt`.
- Khi đăng bài (`main.py`):
  + Hỗ trợ chia tải 50/50 giữa Chrome (`groups_chrome.txt`) và Cốc Cốc (`groups_coccoc.txt`).
  + Có cơ chế phát hiện giới hạn tốc độ (rate-limit) và tự động nghỉ cooldown.

## 3. Quy tắc điều phối trong `brain.py`
- Ưu tiên nhận diện `[FIND_UNJOINED]` khi câu lệnh chứa "tham gia", "danh sách có sẵn", "bỏ qua nhóm đã tham gia".
- Tự động nạp file trong `knowledge\coding\` hoặc `knowledge\novel\` tùy theo ngữ cảnh câu hỏi trước khi gọi Ollama (`qwen2.5:7b`).
