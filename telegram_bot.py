# Lưu thành: D:\JARVIS_AI\telegram_bot.py
"""Bot Telegram điều khiển CrazyTop từ xa.

- Chỉ nhận lệnh từ ALLOWED_USER_ID trong chat riêng (thiếu cấu hình thì không chạy).
- Mọi tác vụ tự động hóa đi qua hàng đợi (job_queue.py): mỗi lúc chỉ một việc, dừng khẩn cấp được.
- Việc có thể gây hậu quả (đăng bài, xin tham gia nhóm, xóa file Drive...) luôn hỏi lại bằng nút trước khi chạy.
- Token và user id nằm trong file .env, không nằm trong mã nguồn.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import requests

import brain
import config
import reports
from job_queue import Job, JobManager, Step, close_all_browsers
from knowledge_loader import load_tools_index

try:
    from modules.long_term_memory import (
        init_fts_db,
        sync_knowledge_index,
        search_knowledge_fts,
    )
except ImportError:
    def init_fts_db() -> bool:
        return False

    def sync_knowledge_index(force: bool = False) -> dict:
        return {"ok": False}

    def search_knowledge_fts(query: str, limit: int = 4, category: str | None = None) -> list[dict]:
        return []

try:
    from modules.gdrive_agent import drive_search, drive_read, drive_trash
except ImportError:
    drive_search = None
    drive_read = None
    drive_trash = None

BASE_DIR = config.BASE_DIR
log = logging.getLogger("crazytop.bot")

BAT_JOBS = {
    "ca2": ("Chay_Ca_2.bat", "Ca 2"),
    "chrome": ("Chay_Chrome.bat", "Chrome"),
    "coccoc": ("Chay_CocCoc.bat", "Cốc Cốc"),
}
ALIASES = {"1": ["chrome"], "2": ["coccoc"], "12": ["chrome", "coccoc"]}
BROWSER_LABEL = {"chrome": "Chrome", "coccoc": "Cốc Cốc"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024  # giới hạn tải file của Bot API
MAX_TXT_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 8000
PENDING_TTL_SEC = 600

HELP_TEXT = (
    "CrazyTop sẵn sàng.\n\n"
    "Lệnh điều khiển:\n"
    "/ca2 /chrome /coccoc : chạy file .bat tương ứng\n"
    "/trangthai : xem việc đang chạy và hàng chờ\n"
    "/dung : dừng khẩn cấp (bỏ hàng chờ, tắt việc đang chạy)\n"
    "/update : đẩy file .py lên GitHub & đồng bộ HANDOFF/Drive\n"
    "/reset : xóa lịch sử trò chuyện tạm\n\n"
    "Lệnh Google Drive (tách riêng khỏi chat):\n"
    "/drive_tim <từ khóa> : tìm file trên Drive và lấy ID\n"
    "/drive_doc <file_id> : đọc nội dung file trên Drive\n"
    "/drive_xoa <file_id> : chuyển file vào Thùng rác (có nút xác nhận)\n\n"
    'Nhắn "chốt phiên" : cập nhật chỉ mục FTS5, đẩy tri thức lên Drive, đồng bộ HANDOFF & đẩy GitHub.\n'
    "Nhắn tự nhiên (đăng bài, tìm nhóm...): bot tóm tắt và hỏi xác nhận bằng nút rồi mới chạy.\n"
    'Dán 1 hoặc nhiều link Facebook/TikTok/YouTube (hoặc gửi file .txt chứa link): tải video. Thêm chữ "nhạc"/"mp3" để tách MP3.\n'
    "nd 1: ... | nd 2: ... | nd 12: ... : sửa nội dung bài đăng (1=Chrome, 2=Cốc Cốc, 12=cả hai).\n"
    "Gửi ảnh (caption 1/2/12, mặc định 12): lưu vào thư mục ảnh đăng bài.\n"
    "Gửi file .txt (caption 1/2/12): lưu vào data của trình duyệt, bản cũ giữ thành .bak."
)


# --------------------------------------------------------------------------- hàm thuần (dễ kiểm thử)
def parse_alias(caption: str | None) -> str | None:
    """Lấy bí danh 1/2/12 ở đầu caption. Không có thì trả về None."""
    m = re.match(r"\s*(12|1|2)(?!\d)", caption or "")
    return m.group(1) if m else None


def parse_nd(text: str) -> tuple[str, str] | None:
    """Nhận 'nd 1: nội dung', 'nd12: ...', 'sửa nội dung ...' -> (bí danh, nội dung)."""
    m = re.match(r"^\s*(?:nd|sửa nội dung)\s*(12|1|2)?\s*[:：]\s*(.+)$", text or "", flags=re.IGNORECASE | re.DOTALL)
    if m:
        return (m.group(1) or "12"), m.group(2).strip()
    m = re.match(r"^\s*sửa nội dung\s+(?![:：])(.+)$", text or "", flags=re.IGNORECASE | re.DOTALL)
    if m:
        return "12", m.group(1).strip()
    return None


def safe_txt_name(name: str) -> str | None:
    """Chuẩn hóa tên file .txt do người dùng gửi. Trả về None nếu không hợp lệ."""
    base = Path((name or "").replace("\\", "/")).name
    base = re.sub(r"[^\w.\- ]", "_", base, flags=re.UNICODE).strip(" .")
    if not base.lower().endswith(".txt") or len(base) <= 4:
        return None
    return base[:80]


def fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    m, s = divmod(seconds, 60)
    if m < 60:
        return f"{m}p{s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}g{m:02d}p"


def backup_then_write(path: Path, data: bytes) -> bool:
    """Ghi file; nếu đã có thì giữ bản cũ thành .bak. Trả về True nếu đã có bản cũ."""
    path.parent.mkdir(parents=True, exist_ok=True)
    existed = path.exists()
    if existed:
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    path.write_bytes(data)
    return existed


def is_chot_phien_command(text: str) -> bool:
    """Kiểm tra lệnh 'chốt phiên' (khớp chính xác hoặc mở đầu câu)."""
    cleaned = re.sub(r"[.!?,;:\s]+", " ", (text or "").strip().lower()).strip()
    return cleaned == "chốt phiên" or cleaned.startswith("chốt phiên ")


def push_repo_to_github(py_exe: str, commit_prefix: str = "chore: chot phien") -> str:
    """Stage toàn bộ thay đổi an toàn (theo .gitignore), commit nếu có đổi mới và push lên origin/main."""
    try:
        subprocess.run(["git", "add", "-A"], cwd=str(BASE_DIR), check=True, capture_output=True, text=True, timeout=60)
        st = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(BASE_DIR),
            check=True,
            capture_output=True,
            text=True,
            timeout=60,
        )
        if st.stdout.strip():
            msg = f"{commit_prefix} {datetime.now().strftime('%Y-%m-%d %H:%M')}"
            subprocess.run(["git", "commit", "-m", msg], cwd=str(BASE_DIR), check=True, capture_output=True, text=True, timeout=60)
            p_git = subprocess.run(
                ["git", "push", "origin", "main"],
                cwd=str(BASE_DIR),
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if p_git.returncode == 0:
                return "GitHub: đã commit & push lên nhánh main."
            err = config.redact((p_git.stderr or p_git.stdout or "").strip())
            return f"GitHub push lỗi: {err[:220]}"

        p_git = subprocess.run(
            ["git", "push", "origin", "main"],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if p_git.returncode == 0:
            return "GitHub: không có thay đổi mới, nhánh main đã đồng bộ."
        err = config.redact((p_git.stderr or p_git.stdout or "").strip())
        return f"GitHub push lỗi: {err[:220]}"
    except subprocess.CalledProcessError as exc:
        err = config.redact((exc.stderr or exc.stdout or str(exc)).strip())
        return f"GitHub lỗi: {err[:220]}"
    except Exception as exc:
        return f"GitHub lỗi: {config.redact(str(exc))[:220]}"


# --------------------------------------------------------------------------- Telegram API
class TelegramError(Exception):
    def __init__(self, message: str, retry_after: int | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class Telegram:
    def __init__(self, token: str):
        self.api = f"https://api.telegram.org/bot{token}"
        self.file_api = f"https://api.telegram.org/file/bot{token}"
        self.session = requests.Session()

    def call(self, method: str, http_timeout: int = 15, **payload):
        try:
            resp = self.session.post(f"{self.api}/{method}", json=payload, timeout=http_timeout)
            data = resp.json()
        except requests.RequestException as exc:
            raise TelegramError(config.redact(str(exc))) from None
        except ValueError:
            raise TelegramError(f"{method}: phản hồi không phải JSON (HTTP {resp.status_code})") from None
        if not data.get("ok"):
            raise TelegramError(
                f"{method}: {data.get('description')}",
                retry_after=(data.get("parameters") or {}).get("retry_after"),
            )
        return data.get("result")

    def send(self, chat_id: int, text: str, keyboard: list | None = None) -> None:
        text = (text or "").strip() or "(trống)"
        chunks, cur = [], ""
        for line in text.split("\n"):
            while len(line) > 3900:  # dòng quá dài thì cắt cứng
                if cur:
                    chunks.append(cur)
                    cur = ""
                chunks.append(line[:3900])
                line = line[3900:]
            if len(cur) + len(line) + 1 > 3900:
                chunks.append(cur)
                cur = line
            else:
                cur = f"{cur}\n{line}" if cur else line
        if cur:
            chunks.append(cur)
        for i, chunk in enumerate(chunks):
            payload = {"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True}
            if keyboard and i == len(chunks) - 1:
                payload["reply_markup"] = {
                    "inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in keyboard]
                }
            try:
                self.call("sendMessage", **payload)
            except TelegramError as exc:
                if exc.retry_after:
                    time.sleep(min(exc.retry_after, 30))
                    self.call("sendMessage", **payload)
                else:
                    raise

    def send_document(self, chat_id: int, path: Path, caption: str = "") -> None:
        try:
            with open(path, "rb") as fh:
                resp = self.session.post(
                    f"{self.api}/sendDocument",
                    data={"chat_id": chat_id, "caption": caption[:900]},
                    files={"document": fh},
                    timeout=300,
                )
            data = resp.json()
        except requests.RequestException as exc:
            raise TelegramError(config.redact(str(exc))) from None
        if not data.get("ok"):
            raise TelegramError(f"sendDocument: {data.get('description')}")

    def download_bytes(self, file_id: str, max_bytes: int) -> bytes:
        info = self.call("getFile", file_id=file_id)
        if int(info.get("file_size") or 0) > max_bytes:
            raise TelegramError(f"File lớn hơn giới hạn {max_bytes // (1024 * 1024)} MB.")
        try:
            resp = self.session.get(f"{self.file_api}/{info['file_path']}", timeout=60)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise TelegramError(config.redact(str(exc))) from None
        if len(resp.content) > max_bytes:
            raise TelegramError("File lớn hơn giới hạn cho phép.")
        return resp.content

    def answer_callback(self, callback_id: str, text: str = "") -> None:
        try:
            self.call("answerCallbackQuery", callback_query_id=callback_id, text=text[:150])
        except TelegramError:
            pass

    def clear_keyboard(self, chat_id: int, message_id: int) -> None:
        try:
            self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id, reply_markup={"inline_keyboard": []})
        except TelegramError:
            pass

    def send_returning_id(self, chat_id: int, text: str) -> int | None:
        """Gửi 1 tin và trả về message_id (để sau đó sửa dần nội dung khi model đang trả lời)."""
        result = self.call(
            "sendMessage",
            chat_id=chat_id,
            text=(text or "(trống)")[:4000],
            disable_web_page_preview=True,
        )
        return (result or {}).get("message_id")

    def edit(self, chat_id: int, message_id: int | None, text: str) -> bool:
        """Sửa nội dung tin đã gửi. Trả về False nếu không sửa được (để nơi gọi gửi tin mới)."""
        if not message_id:
            return False
        body = (text or "(trống)")
        if len(body) > 4000:
            body = body[:4000]
        try:
            self.call(
                "editMessageText",
                chat_id=chat_id,
                message_id=message_id,
                text=body,
                disable_web_page_preview=True,
            )
            return True
        except TelegramError as exc:
            # Telegram báo "message is not modified" khi nội dung chưa đổi — không phải lỗi thật
            if "not modified" in str(exc).lower():
                return True
            return False


MAIN_MENU = [
    [("Chạy Chrome", "m:chrome"), ("Chạy Cốc Cốc", "m:coccoc"), ("Chạy Ca 2", "m:ca2")],
    [("Trạng thái", "m:status"), ("DỪNG KHẨN CẤP", "m:stop")],
    [("Cập nhật Drive/Git", "m:update"), ("Chốt phiên", "m:chotphien"), ("Hướng dẫn", "m:help")],
]


# --------------------------------------------------------------------------- Bot
class CrazyTopBot:
    def __init__(self, tg: Telegram, jobs: JobManager):
        self.tg = tg
        self.jobs = jobs
        self.tools_map = {t["intent"]: t for t in (load_tools_index() or {}).get("tools", [])}
        self.offset = 0
        self.histories: dict[int, list] = {}
        self.pending: dict[str, dict] = {}
        self.pending_lock = threading.Lock()
        self.pending_confirms: dict[int, dict] = {}
        self.confirm_lock = threading.Lock()
        self.pending_drive_trash: dict[str, dict] = {}
        self.llm_lock = threading.Lock()
        self.update_lock = threading.Lock()
        self.media_alias: dict[str, tuple[str, float]] = {}

    # ----------------------------------------------------------- vòng lặp chính
    def run(self) -> None:
        self._flush_backlog()
        init_fts_db()
        threading.Thread(target=self._startup_sync_and_index, daemon=True).start()
        try:
            self.tg.call(
                "setMyCommands",
                commands=[
                    {"command": "menu", "description": "Mở bảng điều khiển"},
                    {"command": "ca2", "description": "Chạy Chay_Ca_2.bat"},
                    {"command": "chrome", "description": "Chạy Chay_Chrome.bat"},
                    {"command": "coccoc", "description": "Chạy Chay_CocCoc.bat"},
                    {"command": "drive_tim", "description": "Tìm file trên Google Drive"},
                    {"command": "drive_doc", "description": "Đọc file Drive theo ID"},
                    {"command": "drive_xoa", "description": "Xóa file Drive vào Thùng rác"},
                    {"command": "trangthai", "description": "Xem việc đang chạy"},
                    {"command": "dung", "description": "Dừng khẩn cấp"},
                    {"command": "update", "description": "Đẩy GitHub & đồng bộ Drive/HANDOFF"},
                    {"command": "help", "description": "Hướng dẫn"},
                ],
            )
            self.tg.send(config.ALLOWED_USER_ID, "CrazyTop đã khởi động. Các tin nhắn cũ trong lúc tắt máy đã bị bỏ qua để tránh chạy lại việc cũ.", MAIN_MENU)
        except TelegramError as exc:
            log.warning("Không gửi được thông báo khởi động: %s", exc)

        log.info("=== CRAZYTOP TELEGRAM BOT ĐANG CHẠY ===")
        backoff = 3
        while True:
            try:
                updates = self.tg.call(
                    "getUpdates",
                    http_timeout=45,
                    offset=self.offset,
                    timeout=30,
                    allowed_updates=["message", "callback_query"],
                )
                backoff = 3
                for update in updates or []:
                    self.offset = update["update_id"] + 1
                    try:
                        self.dispatch(update)
                    except Exception:
                        log.exception("Lỗi khi xử lý update %s", update.get("update_id"))
            except KeyboardInterrupt:
                log.info("Đang dừng bot...")
                self.jobs.stop()
                return
            except TelegramError as exc:
                log.warning("Lỗi Telegram: %s", exc)
                time.sleep(min(backoff, 60) if not exc.retry_after else exc.retry_after)
                backoff = min(backoff * 2, 60)

    def _startup_sync_and_index(self) -> None:
        brain.sync_knowledge_safe(timeout_sec=30)
        sync_knowledge_index(force=False)

    def _flush_backlog(self) -> None:
        """Bỏ qua mọi tin nhắn tồn đọng lúc bot tắt, để khởi động lại không vô tình chạy lại lệnh cũ."""
        try:
            res = self.tg.call("getUpdates", offset=-1, timeout=0)
            if res:
                self.offset = res[-1]["update_id"] + 1
        except TelegramError as exc:
            log.warning("Không xả được tin tồn đọng: %s", exc)

    def dispatch(self, update: dict) -> None:
        if "callback_query" in update:
            cb = update["callback_query"]
            if (cb.get("from") or {}).get("id") != config.ALLOWED_USER_ID:
                log.warning("Bỏ qua nút bấm từ user lạ %s", (cb.get("from") or {}).get("id"))
                return
            self.handle_callback(cb)
            return
        msg = update.get("message")
        if not msg:
            return
        user_id = (msg.get("from") or {}).get("id")
        if user_id != config.ALLOWED_USER_ID or (msg.get("chat") or {}).get("type") != "private":
            log.warning("Bỏ qua tin nhắn từ user %s (chat %s)", user_id, (msg.get("chat") or {}).get("type"))
            return
        self.handle_message(msg)

    # ----------------------------------------------------------- tin nhắn
    def handle_message(self, msg: dict) -> None:
        chat_id = msg["chat"]["id"]
        if msg.get("photo"):
            return self.handle_photo(chat_id, msg)
        if msg.get("document"):
            return self.handle_document(chat_id, msg)

        text = (msg.get("text") or "").strip()
        if not text:
            return

        if text.startswith("/"):
            return self.handle_command(chat_id, text)

        if is_chot_phien_command(text):
            return self.start_chot_phien(chat_id)

        nd = parse_nd(text)
        if nd:
            return self.handle_nd(chat_id, *nd)

        urls = brain.extract_video_urls(text)
        if len(urls) > 1:
            return self.enqueue_video_batch(chat_id, urls, audio_only=brain.wants_audio_only(text))
        if len(urls) == 1:
            return self.enqueue_video(chat_id, urls[0], brain.wants_audio_only(text))

        intent = brain.detect_intent(text)
        plan = brain.plan_intent(intent, text, self.tools_map)
        if plan:
            return self.propose_plan(chat_id, intent, plan)

        threading.Thread(target=self._chat_worker, args=(chat_id, text), daemon=True).start()

    def handle_command(self, chat_id: int, text: str) -> None:
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower().split("@")[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in {"/start", "/menu"}:
            self.tg.send(chat_id, "Bảng điều khiển CrazyTop:", MAIN_MENU)
        elif cmd == "/help":
            self.tg.send(chat_id, HELP_TEXT, MAIN_MENU)
        elif cmd in {"/ca2", "/chrome", "/coccoc"}:
            self.enqueue_bat(chat_id, cmd[1:])
        elif cmd in {"/trangthai", "/status"}:
            self.send_status(chat_id)
        elif cmd in {"/dung", "/stop"}:
            self.emergency_stop(chat_id)
        elif cmd == "/update":
            self.start_update(chat_id)
        elif cmd == "/reset":
            self.histories[chat_id] = []
            self.tg.send(chat_id, "Đã xóa lịch sử hội thoại tạm.")
        elif cmd == "/dongy":
            if not self.resolve_confirm(chat_id, True):
                self.tg.send(chat_id, "Hiện không có yêu cầu ghi tệp nào đang chờ.")
        elif cmd == "/huy":
            if not self.resolve_confirm(chat_id, False):
                self.tg.send(chat_id, "Hiện không có yêu cầu ghi tệp nào đang chờ.")
        elif cmd == "/drive_tim":
            self.handle_drive_search(chat_id, arg)
        elif cmd == "/drive_doc":
            self.handle_drive_read(chat_id, arg)
        elif cmd == "/drive_xoa":
            self.handle_drive_trash_ask(chat_id, arg)
        else:
            self.tg.send(chat_id, "Lệnh không có trong danh sách. Gõ /help để xem.")

    # ----------------------------------------------------------- lệnh Google Drive
    def handle_drive_search(self, chat_id: int, query: str) -> None:
        if not drive_search:
            self.tg.send(chat_id, "Chưa có modules/gdrive_agent.py hoặc chưa cài thư viện Google Drive API.")
            return
        if not query:
            self.tg.send(chat_id, "Cú pháp: /drive_tim <từ khóa>\nVí dụ: /drive_tim HANDOFF")
            return

        def _work() -> None:
            try:
                raw = drive_search(query, limit=10)
                data = json.loads(raw)
                if not data.get("ok"):
                    self.tg.send(chat_id, f"Lỗi tìm Drive: {data.get('error')}")
                    return
                files = data.get("files") or []
                if not files:
                    self.tg.send(chat_id, f"Không tìm thấy file nào khớp '{query}' trên Google Drive.")
                    return
                lines = [f"Tìm thấy {len(files)} file cho '{query}':\n"]
                for i, f in enumerate(files, 1):
                    lines.append(f"{i}. {f.get('name')}\n   ID: {f.get('id')}")
                lines.append("\nDùng /drive_doc <ID> để đọc hoặc /drive_xoa <ID> để xóa vào Thùng rác.")
                self.tg.send(chat_id, "\n".join(lines))
            except Exception as exc:
                self.tg.send(chat_id, f"Lỗi /drive_tim: {config.redact(str(exc))}")

        threading.Thread(target=_work, daemon=True).start()

    def handle_drive_read(self, chat_id: int, file_id: str) -> None:
        if not drive_read:
            self.tg.send(chat_id, "Chưa có modules/gdrive_agent.py hoặc chưa cài thư viện Google Drive API.")
            return
        if not file_id:
            self.tg.send(chat_id, "Cú pháp: /drive_doc <file_id>\n(Dùng /drive_tim <từ khóa> để lấy file_id)")
            return

        def _work() -> None:
            try:
                raw = drive_read(file_id, max_chars=7000)
                data = json.loads(raw)
                if not data.get("ok"):
                    self.tg.send(chat_id, f"Không đọc được file: {data.get('error')}")
                    return
                name = data.get("name", file_id)
                content = data.get("content", "")
                note = "\n\n(Nội dung đã cắt bớt do quá dài)" if data.get("truncated") else ""
                self.tg.send(chat_id, f"📄 {name}\n\n{content}{note}")
            except Exception as exc:
                self.tg.send(chat_id, f"Lỗi /drive_doc: {config.redact(str(exc))}")

        threading.Thread(target=_work, daemon=True).start()

    def handle_drive_trash_ask(self, chat_id: int, file_id: str) -> None:
        if not drive_trash:
            self.tg.send(chat_id, "Chưa có modules/gdrive_agent.py hoặc chưa cài thư viện Google Drive API.")
            return
        if not file_id:
            self.tg.send(chat_id, "Cú pháp: /drive_xoa <file_id>\n(Dùng /drive_tim <từ khóa> để lấy file_id)")
            return

        token = secrets.token_hex(6)
        with self.pending_lock:
            self._purge_pending()
            self.pending_drive_trash[token] = {"file_id": file_id, "expires": time.time() + PENDING_TTL_SEC}
        self.tg.send(
            chat_id,
            f"⚠️ Xác nhận chuyển file Drive có ID:\n{file_id}\nvào Thùng rác?",
            [[("Chuyển vào Thùng rác", f"dt_y:{token}"), ("Hủy", f"dt_n:{token}")]],
        )

    # ----------------------------------------------------------- nút bấm
    def handle_callback(self, cb: dict) -> None:
        data = cb.get("data") or ""
        message = cb.get("message") or {}
        chat_id = (message.get("chat") or {}).get("id")
        message_id = message.get("message_id")
        self.tg.answer_callback(cb["id"])
        if chat_id is None:
            return

        if data.startswith(("run:", "no:")):
            action, _, token = data.partition(":")
            with self.pending_lock:
                self._purge_pending()
                item = self.pending.pop(token, None)
            if message_id:
                self.tg.clear_keyboard(chat_id, message_id)
            if not item:
                self.tg.send(chat_id, "Yêu cầu này đã hết hạn hoặc đã xử lý. Hãy gửi lại lệnh.")
            elif action == "no":
                self.tg.send(chat_id, "Đã hủy, không chạy gì cả.")
            else:
                self.enqueue(chat_id, item["title"], item["steps"])
        elif data.startswith(("dt_y:", "dt_n:")):
            action, _, token = data.partition(":")
            with self.pending_lock:
                self._purge_pending()
                item = self.pending_drive_trash.pop(token, None)
            if message_id:
                self.tg.clear_keyboard(chat_id, message_id)
            if not item:
                self.tg.send(chat_id, "Yêu cầu xóa file Drive đã hết hạn hoặc đã xử lý.")
            elif action == "dt_n":
                self.tg.send(chat_id, "Đã hủy xóa file Drive.")
            else:
                file_id = item["file_id"]

                def _trash_work() -> None:
                    try:
                        res = json.loads(drive_trash(file_id))
                        if res.get("ok"):
                            self.tg.send(chat_id, res.get("message", "Đã chuyển file vào Thùng rác."))
                        else:
                            self.tg.send(chat_id, f"Lỗi xóa file: {res.get('error')}")
                    except Exception as exc:
                        self.tg.send(chat_id, f"Lỗi xóa file Drive: {config.redact(str(exc))}")

                threading.Thread(target=_trash_work, daemon=True).start()
        elif data.startswith("m:"):
            key = data[2:]
            if key in BAT_JOBS:
                self.enqueue_bat(chat_id, key)
            elif key == "status":
                self.send_status(chat_id)
            elif key == "stop":
                self.emergency_stop(chat_id)
            elif key == "update":
                self.start_update(chat_id)
            elif key == "chotphien":
                self.start_chot_phien(chat_id)
            elif key == "help":
                self.tg.send(chat_id, HELP_TEXT, MAIN_MENU)
        elif data == "cb:ask":
            self.tg.send(
                chat_id,
                "Đóng TẤT CẢ Chrome và Cốc Cốc trên máy, kể cả cửa sổ bạn đang dùng. Chắc chắn không?",
                [[("Đóng hết", "cb:yes"), ("Không", "cb:no")]],
            )
        elif data == "cb:yes":
            if message_id:
                self.tg.clear_keyboard(chat_id, message_id)
            self.tg.send(chat_id, "Kết quả đóng trình duyệt:\n" + close_all_browsers())
        elif data == "cb:no":
            if message_id:
                self.tg.clear_keyboard(chat_id, message_id)
            self.tg.send(chat_id, "Đã giữ nguyên trình duyệt.")
        elif data in {"cf:y", "cf:n"}:
            if message_id:
                self.tg.clear_keyboard(chat_id, message_id)
            if not self.resolve_confirm(chat_id, data == "cf:y"):
                self.tg.send(chat_id, "Yêu cầu ghi tệp này đã hết hạn.")

    def _purge_pending(self) -> None:
        now = time.time()
        for token in [t for t, it in self.pending.items() if it["expires"] < now]:
            self.pending.pop(token, None)
        for token in [t for t, it in self.pending_drive_trash.items() if it["expires"] < now]:
            self.pending_drive_trash.pop(token, None)

    # ----------------------------------------------------------- tác vụ
    def _python(self) -> str:
        return brain.PYTHON_EXE if Path(brain.PYTHON_EXE).exists() else sys.executable

    def enqueue(self, chat_id: int, title: str, steps: list[Step], snapshot: bool = True) -> None:
        job = Job(title=title, steps=steps)
        if snapshot:
            job.on_start = lambda j: j.context.__setitem__("before", reports.snapshot(BASE_DIR))
        job.on_done = lambda j: self._announce(chat_id, j)
        ahead = self.jobs.submit(job)
        where = "đang chạy ngay." if ahead == 0 else f"xếp hàng, còn {ahead} việc phía trước."
        self.tg.send(chat_id, f"Tác vụ #{job.id}: {title} -> {where}\n(/trangthai để xem, /dung để dừng)")

    def enqueue_bat(self, chat_id: int, key: str) -> None:
        filename, label = BAT_JOBS[key]
        path = BASE_DIR / filename
        if not path.is_file():
            self.tg.send(chat_id, f"Không tìm thấy {filename} trong {BASE_DIR}.")
            return
        step = Step(f"Chạy {filename}", ["cmd.exe", "/c", str(path)], cwd=BASE_DIR)
        self.enqueue(chat_id, f"File .bat {label}", [step])

    def enqueue_video(self, chat_id: int, url: str, audio_only: bool) -> None:
        script = BASE_DIR / "modules" / "video_downloader.py"
        if not script.is_file():
            self.tg.send(chat_id, "Chưa có modules/video_downloader.py.")
            return
        cmd = [self._python(), str(script), "--url", url, "--out", str(config.DOWNLOADS_DIR)]
        if audio_only:
            cmd.append("--audio")
        label = "Tách nhạc MP3" if audio_only else "Tải video MP4"
        self.enqueue(chat_id, label, [Step(label, cmd, cwd=BASE_DIR)], snapshot=False)

    def enqueue_video_batch(self, chat_id: int, source: str | list[str], audio_only: bool = True) -> None:
        agent_script = BASE_DIR / "modules" / "video_batch_agent.py"
        if not agent_script.is_file():
            self.tg.send(chat_id, "Chưa có modules/video_batch_agent.py.")
            return

        if isinstance(source, list):
            batch_dir = config.DOWNLOADS_DIR / "batch_inputs"
            batch_dir.mkdir(parents=True, exist_ok=True)
            input_file = batch_dir / f"urls_{time.strftime('%Y%m%d_%H%M%S')}.txt"
            input_file.write_text("\n".join(source), encoding="utf-8")
            src_arg = str(input_file)
            count_label = f"{len(source)} link"
        else:
            src_arg = str(source)
            count_label = Path(src_arg).name

        py_code = (
            "from modules.video_batch_agent import run_video_batch; "
            f"res = run_video_batch({src_arg!r}, extract_mp3={bool(audio_only)}); "
            "print(res.get('report', ''))"
        )
        cmd = [self._python(), "-c", py_code]
        label = f"Tải video hàng loạt ({count_label})"
        self.enqueue(chat_id, label, [Step(label, cmd, cwd=BASE_DIR)], snapshot=False)

    def propose_plan(self, chat_id: int, intent: str, plan: list[dict]) -> None:
        steps, problems = [], []
        for p in plan:
            script = (BASE_DIR / p["script"]).resolve() if p.get("script") else None
            if not script or not script.is_file() or BASE_DIR not in script.parents:
                problems.append(f"Không tìm thấy script: {p.get('script') or '(chưa khai báo)'}")
                continue
            steps.append(
                Step(
                    p["title"],
                    [self._python(), str(script), *map(str, p["args"])],
                    cwd=BASE_DIR,
                    requires=[BASE_DIR / r for r in p.get("requires", [])],
                )
            )
        if problems or not steps:
            self.tg.send(chat_id, "Không chạy được:\n" + "\n".join(problems or ["Kế hoạch trống."]))
            return

        lines = [f"Mình hiểu là: {intent}. Sẽ chạy tuần tự:"]
        for i, p in enumerate(plan, 1):
            args = " ".join(map(str, p["args"]))
            lines.append(f"{i}. {p['title']}\n {p['script']} {args}"[:500])
        all_args = " ".join(" ".join(map(str, p["args"])) for p in plan)
        if intent == "POST_FB":
            lines.append("\nCẢNH BÁO: sẽ ĐĂNG BÀI THẬT vào các nhóm Facebook (có trần số bài mỗi ngày trong .env).")
        if "--auto-join" in all_args or intent == "SYNC_SPLIT_50_50":
            lines.append("\nCẢNH BÁO: sẽ TỰ BẤM xin tham gia nhóm trên Facebook.")
        lines.append("\nBấm Chạy để xác nhận, hoặc Hủy nếu mình hiểu sai.")

        token = secrets.token_hex(6)
        with self.pending_lock:
            self._purge_pending()
            self.pending[token] = {"title": f"{intent} ({len(steps)} bước)", "steps": steps, "expires": time.time() + PENDING_TTL_SEC}
        self.tg.send(chat_id, "\n".join(lines), [[("Chạy", f"run:{token}"), ("Hủy", f"no:{token}")]])

    def _announce(self, chat_id: int, job: Job) -> None:
        names = {"done": "Hoàn tất", "failed": "LỖI", "stopped": "Đã dừng", "timeout": "Quá thời gian"}
        parts = [f"{names.get(job.status, job.status)}: {job.title} (#{job.id}, {fmt_duration(job.finished_at - job.started_at)})"]
        parts.extend(job.notes)
        if job.status in {"failed", "timeout"} and job.tail:
            parts.append("Đoạn log cuối:\n" + "\n".join(list(job.tail)[-8:]))
        before = job.context.get("before")
        if before is not None:
            parts.append(reports.build_report(before, reports.snapshot(BASE_DIR)))
        try:
            self.tg.send(chat_id, "\n\n".join(parts), MAIN_MENU if job.status != "done" else None)
            for marker in job.markers:
                self._send_result_file(chat_id, marker)
        except TelegramError as exc:
            log.warning("Không gửi được báo cáo tác vụ #%s: %s", job.id, exc)

    def _send_result_file(self, chat_id: int, raw_path: str) -> None:
        path = Path(raw_path).resolve()
        downloads = config.DOWNLOADS_DIR.resolve()
        if downloads not in path.parents or not path.is_file():
            self.tg.send(chat_id, f"Bỏ qua file ngoài thư mục downloads: {path.name}")
            return
        size_mb = path.stat().st_size / (1024 * 1024)
        if size_mb > config.TELEGRAM_MAX_UPLOAD_MB:
            self.tg.send(chat_id, f"File {size_mb:.0f} MB quá lớn để gửi qua Telegram. Đã lưu tại:\n{path}")
            return
        self.tg.send_document(chat_id, path, caption=path.name)

    def send_status(self, chat_id: int) -> None:
        st = self.jobs.status()
        cur = st["current"]
        if not cur and not st["queued"]:
            self.tg.send(chat_id, "Không có tác vụ nào đang chạy hoặc đang chờ.", MAIN_MENU)
            return
        lines = []
        if cur:
            lines.append(f"Đang chạy #{cur['id']}: {cur['title']} (bước {cur['step']}, {fmt_duration(cur['running_for'])})")
            if cur["tail"]:
                lines.append("Log gần nhất:\n" + "\n".join(cur["tail"]))
        if st["queued"]:
            lines.append("Đang chờ:\n" + "\n".join(f"- {t}" for t in st["queued"]))
        self.tg.send(chat_id, "\n\n".join(lines), [[("DỪNG KHẨN CẤP", "m:stop")]])

    def emergency_stop(self, chat_id: int) -> None:
        res = self.jobs.stop()
        with self.pending_lock:
            self.pending.clear()
            self.pending_drive_trash.clear()
        if not res["running"] and not res["dropped"]:
            self.tg.send(chat_id, "Không có tác vụ nào để dừng.")
            return
        msg = ["Đã dừng khẩn cấp."]
        if res["running"]:
            msg.append(f"- Tắt việc đang chạy: {res['running']} (kèm trình duyệt do việc đó mở).")
        if res["dropped"]:
            msg.append(f"- Bỏ {len(res['dropped'])} việc đang chờ: " + ", ".join(res["dropped"]))
        msg.append("Nếu vẫn còn cửa sổ trình duyệt treo, bấm nút dưới để đóng hết.")
        self.tg.send(chat_id, "\n".join(msg), [[("Đóng hết Chrome/Cốc Cốc", "cb:ask")]])

    def start_update(self, chat_id: int) -> None:
        """Lệnh /update: đẩy file .py / đồng bộ HANDOFF với Drive và đẩy toàn bộ repo lên GitHub."""
        def _work() -> None:
            if not self.update_lock.acquire(blocking=False):
                self.tg.send(chat_id, "Đang có một lệnh đồng bộ/cập nhật khác chạy, đợi nó xong nhé.")
                return
            try:
                summary: list[str] = []
                self.tg.send(chat_id, "Đang đồng bộ Drive/HANDOFF và đẩy toàn bộ lên GitHub...")

                try:
                    from modules.update_drive import run_full_update

                    res = run_full_update()
                    summary.append(f"- Drive/HANDOFF: {res.get('message', 'đã hoàn tất lệnh /update')}.")
                except Exception as exc:
                    log.exception("Lỗi phần Drive trong /update")
                    summary.append(f"- Drive/HANDOFF lỗi: {config.redact(str(exc))}.")

                summary.append(f"- {push_repo_to_github(self._python(), commit_prefix='chore: /update')}")
                self.tg.send(chat_id, "Kết quả /update:\n" + "\n".join(summary))
            except Exception as exc:
                log.exception("Lỗi /update")
                self.tg.send(chat_id, f"/update lỗi: {config.redact(str(exc))}")
            finally:
                self.update_lock.release()

        threading.Thread(target=_work, daemon=True).start()

    def start_chot_phien(self, chat_id: int) -> None:
        """Lệnh 'chốt phiên': cập nhật FTS5 knowledge, đẩy knowledge lên Drive, đồng bộ HANDOFF & đẩy GitHub."""
        def _work() -> None:
            if not self.update_lock.acquire(blocking=False):
                self.tg.send(chat_id, "Đang có một tác vụ đồng bộ đang chạy, đợi nó xong nhé.")
                return
            try:
                self.tg.send(chat_id, "Đang chốt phiên: cập nhật chỉ mục FTS5, đồng bộ Drive + HANDOFF & đẩy GitHub...")
                summary: list[str] = []

                fts_res = sync_knowledge_index(force=False)
                if fts_res.get("ok"):
                    summary.append(
                        f"- FTS5: cập nhật {fts_res.get('indexed_files', 0)} file, gỡ {fts_res.get('removed_files', 0)} file."
                    )
                else:
                    summary.append(f"- FTS5: {fts_res.get('error') or 'bỏ qua'}.")

                sync_script = BASE_DIR / "modules" / "sync_drive.py"
                if sync_script.is_file():
                    proc = subprocess.run(
                        [self._python(), str(sync_script), "push"],
                        cwd=str(BASE_DIR),
                        capture_output=True,
                        text=True,
                        timeout=120,
                        check=False,
                    )
                    if proc.returncode == 0:
                        summary.append("- Tri thức (knowledge/): đẩy lên Drive thành công.")
                    else:
                        err = config.redact((proc.stderr or proc.stdout or "").strip())
                        summary.append(f"- Tri thức (knowledge/): lỗi ({err[:250]}).")
                else:
                    summary.append("- Tri thức (knowledge/): không tìm thấy modules/sync_drive.py.")

                try:
                    from modules.update_drive import sync_handoff_with_drive

                    h_res = sync_handoff_with_drive()
                    summary.append(f"- HANDOFF: {h_res.get('message', 'đã xử lý')}.")
                except Exception as exc:
                    summary.append(f"- HANDOFF: lỗi ({config.redact(str(exc))}).")

                summary.append(f"- {push_repo_to_github(self._python(), commit_prefix='chore: chot phien')}")
                self.tg.send(chat_id, "Kết quả chốt phiên:\n" + "\n".join(summary))
            except Exception as exc:
                log.exception("Lỗi chốt phiên")
                self.tg.send(chat_id, f"Chốt phiên lỗi: {config.redact(str(exc))}")
            finally:
                self.update_lock.release()

        threading.Thread(target=_work, daemon=True).start()

    # ----------------------------------------------------------- dữ liệu từ xa
    def handle_nd(self, chat_id: int, alias: str, content: str) -> None:
        if not content:
            self.tg.send(chat_id, "Nội dung trống. Cú pháp: nd 1: nội dung bài đăng")
            return
        if len(content) > MAX_CONTENT_CHARS:
            self.tg.send(chat_id, f"Nội dung dài {len(content)} ký tự, tối đa {MAX_CONTENT_CHARS}.")
            return
        done = []
        for br in ALIASES[alias]:
            existed = backup_then_write(config.DATA_DIR / br / "noidung.txt", content.encode("utf-8"))
            done.append(f"{BROWSER_LABEL[br]}{' (bản cũ lưu .bak)' if existed else ''}")
        preview = content if len(content) <= 200 else content[:200] + "..."
        self.tg.send(chat_id, f"Đã cập nhật nội dung bài đăng cho: {', '.join(done)}\nDài {len(content)} ký tự.\nXem trước:\n{preview}")

    def handle_photo(self, chat_id: int, msg: dict) -> None:
        photo = msg["photo"][-1]
        self._save_image(chat_id, msg, photo["file_id"], photo.get("file_unique_id", "x"), ".jpg")

    def _save_image(self, chat_id: int, msg: dict, file_id: str, uid: str, ext: str) -> None:
        alias = parse_alias(msg.get("caption"))
        gid = msg.get("media_group_id")
        now = time.time()
        for k in [k for k, (_, ts) in self.media_alias.items() if now - ts > 120]:
            self.media_alias.pop(k, None)
        if gid:
            if alias:
                self.media_alias[gid] = (alias, now)
            else:
                alias = (self.media_alias.get(gid) or (None, 0))[0]
        alias = alias or "12"
        try:
            data = self.tg.download_bytes(file_id, MAX_IMAGE_BYTES)
        except TelegramError as exc:
            self.tg.send(chat_id, f"Không tải được ảnh: {exc}")
            return
        name = f"tg_{time.strftime('%Y%m%d_%H%M%S')}_{re.sub(r'[^A-Za-z0-9_-]', '', uid)[:20]}{ext}"
        saved = []
        for br in ALIASES[alias]:
            dest = config.DATA_DIR / br / "pic" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            saved.append(BROWSER_LABEL[br])
        self.tg.send(chat_id, f"Đã lưu ảnh cho {', '.join(saved)}: {name}")

    def handle_document(self, chat_id: int, msg: dict) -> None:
        doc = msg["document"]
        name = doc.get("file_name") or ""
        ext = Path(name).suffix.lower()
        if ext in IMAGE_EXTS:
            return self._save_image(chat_id, msg, doc["file_id"], doc.get("file_unique_id", "x"), ext)
        if ext != ".txt":
            self.tg.send(chat_id, "Chỉ nhận ảnh (.jpg/.png/.webp) và file .txt.")
            return
        safe = safe_txt_name(name)
        if not safe:
            self.tg.send(chat_id, "Tên file không hợp lệ.")
            return
        try:
            data = self.tg.download_bytes(doc["file_id"], MAX_TXT_BYTES)
            text_content = data.decode("utf-8-sig")  # kiểm tra đúng là văn bản UTF-8
        except UnicodeDecodeError:
            self.tg.send(chat_id, "File không phải văn bản UTF-8, không lưu.")
            return
        except TelegramError as exc:
            self.tg.send(chat_id, f"Không tải được file: {exc}")
            return

        caption = msg.get("caption") or ""
        alias = parse_alias(caption)
        if not alias:
            urls = brain.extract_video_urls(text_content)
            if urls:
                batch_dir = config.DOWNLOADS_DIR / "batch_inputs"
                batch_dir.mkdir(parents=True, exist_ok=True)
                dest = batch_dir / f"{time.strftime('%Y%m%d_%H%M%S')}_{safe}"
                dest.write_bytes(data)
                audio_only = brain.wants_audio_only(caption) or ("mp3" in caption.lower())
                return self.enqueue_video_batch(chat_id, str(dest), audio_only=audio_only)
            self.tg.send(chat_id, "Hãy gửi lại file .txt kèm caption 1 (Chrome), 2 (Cốc Cốc) hoặc 12 (cả hai) — hoặc gửi file .txt chứa danh sách link video.")
            return

        lines = len([ln for ln in text_content.splitlines() if ln.strip()])
        out = []
        for br in ALIASES[alias]:
            existed = backup_then_write(config.DATA_DIR / br / safe, data)
            out.append(f"data/{br}/{safe}{' (bản cũ -> .bak)' if existed else ''}")
        self.tg.send(chat_id, f"Đã lưu {lines} dòng:\n" + "\n".join(out))

    # ----------------------------------------------------------- trò chuyện với Ollama
    def _chat_worker(self, chat_id: int, text: str) -> None:
        """Trả lời chat: gửi tin đệm ngay, rồi sửa dần nội dung khi model nhả chữ (stream)."""
        history = self.histories.setdefault(chat_id, [])
        cb = self._make_confirm_callback(chat_id)

        # Tin đệm gửi trong ~200ms -> người dùng không bao giờ phải nhìn màn hình trống
        msg_id = None
        try:
            msg_id = self.tg.send_returning_id(chat_id, "⏳ Đang xử lý...")
        except TelegramError as exc:
            log.warning("Không gửi được tin đệm: %s", exc)

        buffer = {"text": "", "last_edit": 0.0}

        def on_delta(piece: str) -> None:
            buffer["text"] += piece
            now = time.time()
            # Sửa tin mỗi ~1s: sửa quá dày sẽ bị Telegram giới hạn tốc độ (429) và còn chậm hơn
            if msg_id and now - buffer["last_edit"] >= 1.0:
                buffer["last_edit"] = now
                shown = buffer["text"]
                if len(shown) > 3800:
                    shown = "..." + shown[-3790:]
                self.tg.edit(chat_id, msg_id, shown + " ▌")

        with self.llm_lock:
            try:
                reply = brain.chat_with_ollama(text, history, confirm_callback=cb, on_delta=on_delta)
            except Exception as exc:
                log.exception("Lỗi trò chuyện với Ollama")
                reply = f"Lỗi khi xử lý: {config.redact(str(exc))}"
            history.append({"role": "user", "content": text})
            history.append({"role": "assistant", "content": reply})
            del history[:-20]

        reply = (reply or "").strip() or "(Không có phản hồi)"

        if msg_id:
            if len(reply) <= 3900:
                if self.tg.edit(chat_id, msg_id, reply):
                    return
            else:
                self.tg.edit(chat_id, msg_id, reply[:3900])
                try:
                    self.tg.send(chat_id, reply[3900:])
                except TelegramError as exc:
                    log.warning("Không gửi được phần cuối câu trả lời: %s", exc)
                return

        try:
            self.tg.send(chat_id, reply)
        except TelegramError as exc:
            log.warning("Không gửi được câu trả lời: %s", exc)

    def _make_confirm_callback(self, chat_id: int, timeout_sec: int = 60):
        def _callback(rel_name: str, mode: str, existed: bool, content: str) -> bool:
            action = "NỐI THÊM VÀO" if mode == "append" else ("GHI ĐÈ" if existed else "TẠO MỚI")
            preview = content[:300] + ("..." if len(content) > 300 else "")
            event = threading.Event()
            with self.confirm_lock:
                self.pending_confirms[chat_id] = {"event": event, "approved": False}
            self.tg.send(
                chat_id,
                f"[XÁC NHẬN GHI TỆP]\n- Thao tác: {action}\n- Tệp: {rel_name}\n- Độ dài: {len(content)} ký tự\n"
                f"- Xem trước:\n{preview}\n\n(hết hạn sau {timeout_sec}s)",
                [[("Đồng ý", "cf:y"), ("Hủy", "cf:n")]],
            )
            signaled = event.wait(timeout=timeout_sec)
            with self.confirm_lock:
                record = self.pending_confirms.pop(chat_id, None)
            approved = bool(record and record["approved"]) if signaled else False
            if not signaled:
                self.tg.send(chat_id, f"Hết {timeout_sec}s chưa thấy phản hồi, đã hủy ghi tệp '{rel_name}'.")
            return approved

        return _callback

    def resolve_confirm(self, chat_id: int, approved: bool) -> bool:
        with self.confirm_lock:
            record = self.pending_confirms.get(chat_id)
            if not record:
                return False
            record["approved"] = approved
            record["event"].set()
        self.tg.send(chat_id, "Đã nhận: " + ("đồng ý." if approved else "hủy."))
        return True


# --------------------------------------------------------------------------- khởi động
class _RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = config.redact(str(record.msg))
        if record.args:
            record.args = tuple(config.redact(a) if isinstance(a, str) else a for a in record.args)
        return True


def setup_logging() -> None:
    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    handlers = [
        logging.handlers.RotatingFileHandler(config.LOGS_DIR / "bot.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"),
        logging.StreamHandler(),
    ]
    for h in handlers:
        h.setFormatter(fmt)
        h.addFilter(_RedactFilter())
    logging.getLogger().addHandler(h)
    logging.getLogger().setLevel(logging.INFO)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def main() -> None:
    # Console Windows hay dùng bảng mã cũ: ép UTF-8 để log tiếng Việt không gây lỗi in ra màn hình
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    config.require_telegram_settings()
    setup_logging()
    jobs = JobManager(config.LOGS_DIR, timeout_sec=config.JOB_TIMEOUT_SEC)
    CrazyTopBot(Telegram(config.BOT_TOKEN), jobs).run()


if __name__ == "__main__":
    main()
