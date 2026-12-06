Chốt Phiên Làm Việc CrazyTop - 04/12/2026

# 1. Đồng bộ Google Drive & Tổ chức bộ nhớ (D:\JARVIS_AI\knowledge)
- Cơ chế đồng bộ:
  - Đẩy file mới/chỉnh sửa từ máy lên gdrive:CrazyTop: dùng modules\sync_drive.py push hoặc rclone copy D:\JARVIS_AI\knowledge gdrive:CrazyTop --progress.
  - Đồng bộ dọn dẹp (xóa file trên Drive nếu máy không còn): dùng rclone sync D:\JARVIS_AI\knowledge gdrive:CrazyTop --dry-run --progress kiểm tra trước, rồi chạy bỏ --dry-run.
  - Kéo tri thức về máy khi khởi động: sync_knowledge_safe() trong brain.py tự động chạy pull.
- Cấu trúc thư mục đã tạo trong D:\JARVIS_AI\knowledge:
  - novel/ (hồ sơ nhân vật, cốt truyện, văn phong Ngọc Đỉnh Chân Nhân)
  - coding/ (ghi chú kỹ thuật, script, Ollama, Playwright)
  - real_estate/ (bảng giá, mẫu tin, khu vực Hải Phòng)
  - workflows/ (quy trình vận hành tool, lọc nhóm Facebook)
  - general/ (ghi chú chung)

# 2. Khắc phục & Trạng thái hệ thống
- PowerShell: Dùng Set-Location D:\JARVIS_AI (không dùng cd /d).
- brain.py: Đã xác định nguyên nhân thoát sớm trước đó là do thiếu phần cuối file (main(), sync_knowledge_safe()), đã có hướng dẫn ghi đè bản chuẩn UTF-8 qua write_brain.py.
- fb_poster.py: Cơ chế tự bỏ qua và xóa nhóm không có nút Đăng (nhóm chợ) khi chạy song song 2 profile vẫn hoạt động bình thường.
- Ollama (qwen2.5:7b & qwen2.5:3b):
  - qwen2.5:7b đang chạy ~96% CPU / 4% GPU nên phản hồi chậm và dễ Read timed out (120s) khi viết dài.
  - Hướng xử lý: Tăng timeout=300 trong brain.py, bật OLLAMA_FLASH_ATTENTION=1 và OLLAMA_KEEP_ALIVE=30m, hoặc chuyển tạm sang qwen2.5:3b khi cần viết nhanh theo từng đoạn ngắn (300-500 chữ).

# 3. Việc cần làm tiếp ở phiên sau
- Kiểm tra phần cứng GPU rời trên máy (Win32_VideoController, nvidia-smi, log Ollama) để xem có tận dụng được GPU cho Ollama không.
- Tạo file hướng dẫn văn phong (style guide) trong D:\JARVIS_AI\knowledge\novel\ để CrazyTop viết đúng giọng văn Ngọc Đỉnh Chân Nhân hơn.
- Kéo dữ liệu mới từ Drive về máy (pull) khi bắt đầu phiên mới.

---

Chốt Phiên Làm Việc CrazyTop - 05/12/2026

# 1. Kết nối CrazyTop với Telegram (D:\JARVIS_AI\telegram_bot.py)
- Đã tạo bot Telegram riêng cho CrazyTop và cài đặt đầy đủ thư viện (pyTelegramBotAPI, ollama).
- Cấu hình bảo mật: Giới hạn quyền truy cập theo ALLOWED_USER_ID = 541277175 và dùng BOT_TOKEN riêng cho CrazyTop.
- Nối trực tiếp telegram_bot.py với brain.py (OLLAMA_MODEL, chat_with_ollama, detect_intent, build_module_args, run_module, run_post_fb_50_50, auto_clean_browser_groups).
- Tích hợp đa luồng (threading) để chạy các tác vụ tự động hóa Facebook ngầm mà không làm treo bot khi chat.
- Cho phép điều khiển CrazyTop từ xa qua Telegram (Wi-Fi khác hoặc 4G/5G) khi máy tính ở nhà đang bật (tắt chế độ Sleep), Ollama và telegram_bot.py đang chạy.

# 2. Bộ lệnh & Tiện ích đã hoàn thiện
- Lệnh hệ thống trên Telegram: /start, /help, /reset (xóa ngữ cảnh trò chuyện).
- Lệnh tự động hóa bằng tiếng Việt tự nhiên:
  - Đăng bài FB (đăng bài, post fb, đăng nhóm).
  - Tìm & tự tham gia nhóm (tìm nhóm, chưa tham gia, tự tham gia, join nhóm).
  - Quét nhóm đã tham gia (đã tham gia, joined, nhóm đã vào).
  - Đồng bộ chia đôi 50/50 (chia đôi, 50/50, đồng bộ nhóm).
  - Gộp & lọc trùng nhóm (gộp nhóm, merge, lọc trùng).
- Đã xuất sẵn file telegram_bot.txt và lenh_telegram.txt, kèm hướng dẫn tạo file .bat ngoài Desktop để khởi động nhanh CrazyTop.

# 3. Nâng cấp điều khiển từ xa & Quản lý dữ liệu qua Telegram (Cập nhật chiều 05/12/2026)
- Điều khiển file .bat & Dừng khẩn cấp:
  - Thêm lệnh /ca2, /chrome, /coccoc để chạy trực tiếp Chay_Ca_2.bat, Chay_Chrome.bat, Chay_CocCoc.bat tại D:\JARVIS_AI.
  - Thêm lệnh /dung (hoặc /stop) để dừng khẩn cấp các tiến trình module Python (modules, main.py) và đóng trình duyệt (chrome.exe, browser.exe).
- Báo cáo chi tiết sau tác vụ:
  - Nâng cấp build_summary_report để thống kê số dòng thay đổi trong các file kết quả (clean_*.txt, joined_*.txt, unjoined_*.txt, data/da_dang.txt) và gửi kèm tối đa 25 link mẫu để copy nhanh.
- Quản lý nội dung, ảnh & file .txt bằng bí danh (1, 2, 12):
  - Giữ nguyên cấu trúc thư mục thật (D:\JARVIS_AI\data\chrome\ và D:\JARVIS_AI\data\coccoc\) để không làm hỏng venv và các script hiện tại, nhưng gán bí danh trong telegram_bot.py: 1 (Chrome), 2 (Cốc Cốc), 12 (Cả 2).
  - Hỗ trợ nhắn sửa nội dung 1: ..., sửa nội dung 2: ..., sửa nội dung 12: ... để cập nhật trực tiếp noidung.txt.
  - Hỗ trợ gửi ảnh (lưu vào pic\) và gửi file .txt (lưu vào data\chrome\ hoặc data\coccoc\) kèm caption 1, 2, 12.

---

Chốt Phiên Làm Việc CrazyTop - 05/12/2026 (Nâng cấp AI Agent & Bộ công cụ)

# 1. Thiết kế quy trình AI Agent & Bộ công cụ chuẩn hóa (tools.py)
- Áp dụng vòng lặp Agent (Plan -> Execute -> Observe -> Re-plan) với giới hạn MAX_AGENT_STEPS = 5 trong brain.py, giữ nguyên toàn bộ luồng Facebook automation (POST_FB, SYNC_SPLIT_50_50, FIND_JOINED, FIND_UNJOINED, MERGE_GROUPS), knowledge_loader và sync_knowledge_safe.
- Xây dựng bộ 5 công cụ lõi trong tools.py với path sandboxing (khóa phạm vi trong D:\JARVIS_AI) và cấu trúc đầu ra đồng nhất {ok, data, error, hint}:
  - list_dir(path): Liệt kê tệp/thư mục trong dự án.
  - read_file(path, max_lines): Đọc nội dung tệp văn bản an toàn, tự động cắt gọn khi vượt ngưỡng.
  - write_file(path, content, mode, confirm_callback): Ghi mới/ghi đè (overwrite) hoặc nối thêm (append), bắt buộc xem trước nội dung và xác nhận trước khi ghi.
  - save_note(note, tag) & read_notes(limit, tag): Lưu và đọc ghi chú dài hạn ra memory_notes.json, nạp 10 ghi chú mới nhất vào ngữ cảnh đầu phiên.

# 2. Kiểm thử & Xác nhận ghi tệp từ xa qua Telegram
- Viết test_tools.py kiểm thử tự động cả 5 hàm trong tools.py (chạy đạt 100% trên D:\JARVIS_AI).
- Nâng cấp telegram_bot.py (ALLOWED_USER_ID = 541277175) hỗ trợ cơ chế xác nhận ghi tệp từ xa bằng lệnh /dongy hoặc /huy (timeout 60s) thông qua confirm_callback để không làm treo luồng bot.

# 3. Các tệp mã nguồn đã đồng bộ lên Google Drive (thư mục CrazyTop)
- brain.py, tools.py, test_tools.py, telegram_bot.py, main.py, poster.py, find_joined_groups.py, find_unjoined_groups.py, knowledge_loader.py.

---

Chốt Phiên Làm Việc CrazyTop - 05/12/2026 (Tối - Handoff & Tải video đa nền tảng)

# 1. Nguyên tắc đồng bộ & Quy tắc làm việc
- Luôn giữ tên tệp chuẩn (brain.py, tools.py), ghi đè/cập nhật trực tiếp lên tệp cũ, không thêm hậu tố _2, _3 để tránh sinh tệp rác trên Google Drive.
- Khi cung cấp mã nguồn hoàn chỉnh cho người dùng, LUÔN xuất ra file .txt để tránh lỗi thụt dòng khi copy/chép vào dự án.
- Bổ sung hàm sync_handoff_safe() để tự động đồng bộ tệp HANDOFF giữa D:\JARVIS_AI và gdrive:CrazyTop.

# 2. Tính năng mới: Tải video & Tách nhạc MP3 (D:\JARVIS_AI\modules\video_downloader.py)
- Xây dựng module video_downloader.py sử dụng yt-dlp và FFmpeg để tải video chất lượng cao nhất (.mp4) từ Facebook, TikTok, YouTube về D:\JARVIS_AI\downloads.
- Hỗ trợ tùy chọn audio_only=True để trích xuất riêng file nhạc .mp3 (192kbps).
- Tích hợp vào brain.py và telegram_bot.py: tự động nhận diện link và từ khóa (nhạc, tách nhạc, mp3) để tải và gửi thẳng file về Telegram.

---

Chốt Phiên Làm Việc CrazyTop - 06/12/2026 (Sáng - v0.3.0 & Git)

# 1. Cập nhật phiên bản JARVIS_AI v0.3.0 & Git
- Tạo nhánh cap-nhat-v0.3.0 từ main trên D:\JARVIS_AI, giữ nguyên file .env an toàn.
- Cấu hình giãn cách đăng bài qua .env tại D:\JARVIS_AI\.env: DELAY_MIN=30, DELAY_MAX=30, MAX_POSTS_PER_DAY=50.
- Rà soát bảo mật .env: tách bí mật khỏi file .py, đảm bảo .gitignore bỏ qua .env, không đẩy nhầm .env lên Drive.

---

Chốt Phiên Làm Việc CrazyTop - 06/12/2026 (Tối - Semantic Memory, Google Drive API v3 & Nối Tool)

# 1. Quy ước chốt phiên & vận hành bắt buộc cho các phiên sau
- Khi người dùng báo **"Chốt phiên"**, luôn đọc/dựa vào bản `HANDOFF` mới nhất trên Google Drive, giữ nguyên toàn bộ lịch sử các phiên trước, nối thêm phần tổng kết của phiên hiện tại, và xuất ra file `Handoff.txt` hoàn chỉnh để người dùng lưu vào thiết bị (`D:\JARVIS_AI`), sau đó chạy `"chốt phiên"` hoặc `/update` trên Telegram để đồng bộ lên Google Drive.
- Với các phiên tiếp theo: bám sát đúng trạng thái hiện tại, ưu tiên hoàn thiện các đầu việc còn tồn đọng trong mục Việc cần làm tiếp ở phiên sau, giữ tên file chuẩn, xuất mã nguồn hoàn chỉnh ra file `.txt` (encoding UTF-8) và không tự ý xóa đè lịch sử cũ.

# 2. Bộ nhớ ngữ nghĩa & Tối ưu tiếng Việt (modules/semantic_memory.py & brain.py)
- Hoàn thiện khối chạy CLI và khởi tạo cache `data/semantic_cache.sqlite`.
- Tối ưu tìm kiếm tiếng Việt (hỗ trợ có dấu/không dấu, lọc stopwords, chống lặp đoạn trùng) và nối `format_semantic_context` vào `brain.py`.

# 3. Kết nối Google Drive API v3 (modules/gdrive_agent.py & telegram_bot.py)
- Cài đặt thư viện Google Drive API vào `venv` và xác thực thành công với `credentials.json` / `token.json` (dùng 1 Drive chính, các Drive phụ chia sẻ thư mục sang Drive chính).
- Thêm 3 lệnh tách biệt trên Telegram bot để tránh nhầm với chat thường:
  - `/drive_tim <từ khóa>` : tìm file trên Drive và lấy ID.
  - `/drive_doc <file_id>` : đọc nội dung file (Docs, Sheets, PDF, TXT, MD, JSON...).
  - `/drive_xoa <file_id>` : chuyển file vào Thùng rác (có nút xác nhận an toàn).

# 4. Nối công cụ Drive vào chat tự nhiên (tools.py & brain.py)
- Đã thêm `drive_search`, `drive_read`, `drive_trash` vào `TOOLS` và `TOOL_SCHEMAS` trong `tools.py`.
- Cập nhật `brain.py` để đồng bộ danh sách tool động từ `TOOLS` và truyền `confirm_callback` cho các thao tác cần xác nhận (`write_file`, `drive_trash`).

---

Chốt Phiên Làm Việc CrazyTop - 06/12/2026 (22:12 - GitHub Private, Dọn Lịch Sử & Tự Động Hóa /update)

# 1. Thiết lập GitHub Private & Giữ 100% Thụt Dòng Cho AI
- Xác định nguyên nhân file `.py` bị mất thụt dòng khi đọc qua công cụ trích xuất Drive là do bộ lọc `strip` khoảng trắng đầu dòng của trình đọc, không phải do `rclone` làm hỏng file.
- Tạo repository Private `https://github.com/vnbewd/CrazyTop.git` trên GitHub, cập nhật `.gitignore` chặn `token_drive.json`, `*.token`, `credentials.json`, `client_secret*.json` và gỡ các file dữ liệu nhóm (`data/chrome/da_dang.txt`, `data/chrome/groups.txt`, `data/coccoc/groups.txt`, `merged_groups.txt`) khỏi chỉ mục Git (`git rm --cached`) mà vẫn giữ nguyên bản trên máy.
- Đẩy thành công mã nguồn lên nhánh `main` của `vnbewd/CrazyTop` để Claude/AI đọc chuẩn thụt dòng mà không cần gửi lại toàn bộ file tốn token.

# 2. Dọn `tools/rclone` Khỏi Lịch Sử Git
- Thêm `tools/rclone/` vào `.gitignore`, commit thay đổi, chạy `git filter-branch` dọn `tools/rclone` khỏi lịch sử các nhánh và đẩy lại (`git push -u origin main --force`), đưa gói đẩy từ `48.06 MiB` xuống `17.19 MiB` (file `rclone.exe` thật trên `D:\JARVIS_AI` vẫn giữ nguyên).

# 3. Nối Tự Động Đẩy GitHub Vào `/update` & `chốt phiên` (`telegram_bot.py`)
- Thêm hàm `push_repo_to_github()` vào `telegram_bot.py` (`git add -A`, kiểm tra `git status --porcelain`, tự commit nếu có thay đổi và `git push origin main`).
- Tích hợp `push_repo_to_github()` vào cả `start_update()` (`/update`) và `start_chot_phien()` (`chốt phiên`) để tự động đồng bộ Drive/HANDOFF song song với đẩy repo lên GitHub.

# 4. Việc cần làm tiếp ở phiên sau (Thứ tự ưu tiên thực thi)
1. Lưu đè bản `telegram_bot_updated.py` thành `D:\JARVIS_AI\telegram_bot.py` (cùng `tools_full.txt` -> `tools.py` và `brain_full.txt` -> `brain.py` nếu chưa lưu) và khởi động lại bot Telegram.
2. Kiểm thử thực tế lệnh `/update` và `"chốt phiên"` trên Telegram để xác nhận cả Drive, HANDOFF và GitHub (`vnbewd/CrazyTop`) đều đồng bộ trơn tru.
3. Rà soát/dọn file trùng trong `D:\JARVIS_AI\knowledge\` và dọn các bản trùng trên Google Drive qua `/drive_xoa <ID>` (có nút xác nhận).