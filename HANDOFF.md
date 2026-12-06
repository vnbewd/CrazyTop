# HANDOFF — CrazyTop (`D:\JARVIS_AI`)

## 1. Mục tiêu & Tổng quan hệ thống
- **Tool hiện tại:** Trợ lý tự động hóa & điều khiển từ xa qua Telegram chạy trên PC cá nhân (`D:\JARVIS_AI`), kết hợp LLM cục bộ qua Ollama (`qwen2.5:3b` mặc định, `qwen2.5:7b` tùy chọn) với các module tự động hóa trình duyệt (Chrome & Cốc Cốc) cho Facebook và quản lý tri thức cá nhân.
- **Mục tiêu cuối:** Vận hành ổn định liên tục từ xa qua Telegram (nút bấm, gửi ảnh/file/nội dung, chạy file `.bat`, dừng khẩn cấp, nhận báo cáo) và hỗ trợ sáng tác/quản lý tri thức mượt mà trên máy cá nhân.

## 2. Cấu hình & Môi trường cốt lõi
- **Thư mục dự án:** `D:\JARVIS_AI` (dùng `venv`, trên PowerShell ưu tiên `Set-Location D:\JARVIS_AI`). Dự án được quản lý bằng **git**.
- **Bí mật nằm trong `.env`** (không commit, xem `.env.example`): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`. Thiếu một trong hai thì bot **từ chối chạy**. KHÔNG ghi token vào mã nguồn, HANDOFF hay file `.txt` gửi qua chat.
- **Model AI:** `qwen2.5:3b` (mặc định, phản hồi nhanh) qua Ollama; đổi bằng `OLLAMA_MODEL` trong `.env`.
- **File `.bat`:** `Chay_Ca_2.bat`, `Chay_Chrome.bat`, `Chay_CocCoc.bat`.
- **Cấu trúc:** `config.py` (đọc .env), `brain.py` (nhận diện ý định + lập kế hoạch lệnh + Ollama), `job_queue.py` (hàng đợi), `reports.py` (báo cáo), `telegram_bot.py`, `tools.py` (5 tool cho LLM), `modules/` (tự động hóa; `modules/common.py` là hàm dùng chung), `keywords.json` (từ khóa mở rộng, sửa tay được), `tests/`.

## 3. Tiến độ hiện tại (v0.3.0)
- **Bot Telegram (`telegram_bot.py`):** menu nút bấm; chỉ nhận chat riêng từ chủ; tin nhắn tự nhiên về đăng bài/tìm nhóm → tóm tắt + nút **Chạy/Hủy** trước khi chạy; `/ca2 /chrome /coccoc`, `/trangthai`, `/dung`, `/update`, `/reset`.
- **Hàng đợi (`job_queue.py`):** mỗi lúc một việc; dừng khẩn cấp theo cả cây tiến trình; timeout (`JOB_TIMEOUT_SEC`); log mỗi việc ở `logs/jobs/`. Nút "Đóng hết Chrome/Cốc Cốc" tách riêng, có xác nhận.
- **Dữ liệu từ xa:** `nd 1:/2:/12: ...` sửa `data/<trình duyệt>/noidung.txt` (giữ `.bak`); ảnh → `data/<trình duyệt>/pic/`; `.txt` phải có caption 1/2/12, lưu vào `data/<trình duyệt>/` (giữ `.bak`).
- **Báo cáo sau tác vụ:** so sánh số dòng `clean_*`, `joined_*`, `unjoined_*`, `groups_*`, `merged_groups.txt`, `data/*/da_dang.txt`, kèm mẫu dòng mới.
- **Tải video/nhạc:** link Facebook/TikTok/YouTube → chạy qua hàng đợi, gửi file về Telegram nếu ≤ 49 MB (file lớn giữ ở `downloads\`).
- **Đã sửa lỗi:** `--groups-file` (50/50), `ThreadPoolExecutor` thiếu import, mất nhóm khi lỗi tạm thời (nay thử lại, xóa sau 3 lần), tắt tự xoay vòng đăng lại (`ALLOW_RECYCLE`), trần `MAX_POSTS_PER_DAY`, `joined_groups.txt` không bị ghi đè, nhận diện "đã tham gia" đúng, tri thức/mã/HANDOFF tách thư mục trên Drive.
- **Drive:** mã → `gdrive:CrazyTop/code`, HANDOFF → `gdrive:CrazyTop`, tri thức → `gdrive:CrazyTop/knowledge`; mọi đồng bộ dùng `--update` (không ghi đè bản mới hơn).

## 4. Các quyết định quan trọng & Lý do (Không gợi ý lại hướng cũ)
- **Giữ nguyên cấu trúc thư mục gốc (`D:\JARVIS_AI`, `chrome`, `coccoc`):** không đổi tên thành `X`, `1`, `2` trên ổ đĩa để tránh hỏng `venv` và đường dẫn cứng. Dùng **bí danh `1` (Chrome), `2` (Cốc Cốc), `12` (Cả 2)** trong bot.
- **Ưu tiên `qwen2.5:3b`:** model lớn chạy CPU cao dễ trễ/timeout trên máy hiện tại.
- **Lệnh chắc chắn dùng nút/lệnh `/`, LLM chỉ để trò chuyện:** việc có hậu quả (đăng bài, xin tham gia nhóm) luôn qua nút xác nhận.
- **Không đưa token vào code/HANDOFF/`.txt`:** dùng `.env`. Khi cập nhật code vẫn có thể xuất file `.txt`, nhưng không kèm token.
- **Đăng bài:** theo yêu cầu chủ dự án, nghỉ **30s** giữa các bài (`DELAY_MIN=DELAY_MAX=30`), tối đa **50 bài/trình duyệt/ngày** (`MAX_POSTS_PER_DAY=50`), không tự đăng lặp lại cùng nhóm. Mức này mạnh tay hơn mặc định trong mã (90–240s, 15 bài) nên rủi ro bị hạn chế tài khoản cao hơn; ưu tiên tài khoản phụ. Bộ đếm ngày lưu ở `data/fb_state.json`.
- **AI không được sửa mã:** `tools.py` chặn ghi `.py/.bat/.ps1/.exe/.env` và chặn đọc `.env`, `profiles`, `venv`, `.git`.

## 5. Việc còn lại (đề xuất, theo thứ tự)
1. Thiếu `modules/sync_and_split_groups.py` (brain tham chiếu nhưng chưa có trong dự án): cần file gốc từ máy.
2. Chuyển tool calling của LLM sang `tools` gốc của Ollama; bộ nhớ dài hạn dùng SQLite.
3. Lịch chạy định kỳ + báo cáo sáng/tối.
4. Nhóm có ID số: link không cho biết chủ đề, chỉ `fb_poster` kiểm tra được khi mở trang. Có thể thêm bước ghi tên nhóm khi quét `joined`.
