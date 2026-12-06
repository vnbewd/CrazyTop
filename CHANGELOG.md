# Nhật ký thay đổi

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
