# Cập nhật D:\JARVIS_AI lên v0.2.0 (PowerShell)

Làm đúng thứ tự. Bước 0 là bắt buộc.

## 0. Thu hồi token cũ
Token cũ đã nằm trong nhiều file và có thể đã lên Drive. Mở Telegram, chat với @BotFather, gõ `/revoke`, chọn bot, lưu **token mới**. Đừng dán token này vào chat hay file `.txt`.

## 1. Giải nén bản mới ra thư mục tạm
Giải nén `JARVIS_AI_v0.2.0.zip` vào `D:\JARVIS_AI_v020\` (bên trong có thư mục `JARVIS_AI`).

## 2. Đưa dự án hiện tại vào git (ảnh chụp trạng thái cũ)
```powershell
Set-Location D:\JARVIS_AI
Copy-Item D:\JARVIS_AI_v020\JARVIS_AI\.gitignore .
git init -b main
git add -A
git commit -m "baseline: trạng thái trên máy trước khi cập nhật"
git switch -c cap-nhat-v0.2.0
```
Nếu Git hỏi tên/email: `git config user.name "CrazyTop"` và `git config user.email "crazytop@localhost"`.

## 3. Chép bản mới đè lên
```powershell
Copy-Item D:\JARVIS_AI_v020\JARVIS_AI\* D:\JARVIS_AI -Recurse -Force
Copy-Item .env.example .env
notepad .env
```
Trong `.env` điền `TELEGRAM_BOT_TOKEN=` (token MỚI) và `TELEGRAM_ALLOWED_USER_ID=` (ID số của bạn). Các file `.bat`, `venv`, `profiles`, `data`, `main.py` của bạn không bị đụng tới.

## 4. Xem thay đổi, cài thư viện, chạy thử
```powershell
git diff --stat
.\venv\Scripts\pip install -r requirements-dev.txt
.\venv\Scripts\python -m pytest tests
.\venv\Scripts\python telegram_bot.py
```
Trên điện thoại: gõ `/menu`, `/trangthai`, rồi thử `tìm nhóm bds đã tham gia giới hạn 3 trên chrome` (sẽ hiện nút Chạy/Hủy). Chỉ thử đăng bài sau cùng, với `giới hạn 1`.

## 5. Chốt vào git
```powershell
git add -A
git commit -m "cập nhật lên v0.2.0"
git switch main
git merge cap-nhat-v0.2.0
```

## 6. Google Drive (một lần)
Tri thức giờ nằm ở `CrazyTop/knowledge`, mã ở `CrazyTop/code`. Trên Drive, tạo thư mục `knowledge` trong `CrazyTop` rồi kéo các thư mục `novel`, `coding`, `real_estate`, `workflows`, `general` vào đó. Sau đó gõ `/update` trên Telegram.

## Những thứ đã đổi mà bạn sẽ thấy
- `/dung` chỉ tắt việc bot đang chạy (kèm trình duyệt do việc đó mở). Muốn đóng hết Chrome/Cốc Cốc thì bấm nút "Đóng hết" hiện ra sau đó.
- Đăng bài nghỉ 90-240s, tối đa 15 bài mỗi trình duyệt mỗi ngày, hết nhóm mới thì dừng (không tự đăng lại). Chỉnh trong `.env`.
- Ảnh gửi qua Telegram lưu vào `data\chrome\pic` / `data\coccoc\pic` (đúng thư mục mà `fb_poster` đọc).
- Model mặc định `qwen2.5:3b` (đổi bằng `OLLAMA_MODEL`).
