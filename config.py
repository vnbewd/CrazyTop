"""Cấu hình trung tâm của CrazyTop: đọc bí mật và tuỳ chọn từ file .env.

Không để token trong mã nguồn. Tạo file .env (xem .env.example) cạnh file này.
"""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"


def _load_env_file(path: Path) -> None:
    """Nạp .env. Dùng python-dotenv nếu có, nếu không thì tự đọc dạng KEY=VALUE."""
    if not path.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(path)
        return
    except ImportError:
        pass
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env_file(ENV_FILE)


def env_str(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def env_int(name: str, default: int) -> int:
    try:
        return int(env_str(name, str(default)))
    except ValueError:
        return default


# --- Telegram ---------------------------------------------------------------
BOT_TOKEN = env_str("TELEGRAM_BOT_TOKEN")
ALLOWED_USER_ID = env_int("TELEGRAM_ALLOWED_USER_ID", 0)

# --- Thư mục dữ liệu --------------------------------------------------------
DATA_DIR = BASE_DIR / "data"
LOGS_DIR = BASE_DIR / "logs"
DOWNLOADS_DIR = BASE_DIR / "downloads"

# --- Hàng đợi tác vụ --------------------------------------------------------
JOB_TIMEOUT_SEC = env_int("JOB_TIMEOUT_SEC", 4 * 3600)
# Telegram bot thường chỉ gửi được file tới ~50 MB.
TELEGRAM_MAX_UPLOAD_MB = env_int("TELEGRAM_MAX_UPLOAD_MB", 49)


def require_telegram_settings() -> None:
    """Dừng sớm nếu thiếu cấu hình. Thiếu ALLOWED_USER_ID thì KHÔNG chạy (fail-closed)."""
    problems = []
    if not BOT_TOKEN:
        problems.append("TELEGRAM_BOT_TOKEN")
    if ALLOWED_USER_ID <= 0:
        problems.append("TELEGRAM_ALLOWED_USER_ID")
    if problems:
        raise SystemExit(
            "Thiếu cấu hình trong file .env: "
            + ", ".join(problems)
            + f"\nHãy sao chép .env.example thành .env (tại {ENV_FILE}) rồi điền giá trị."
        )


def redact(text: str) -> str:
    """Che token trong thông báo lỗi (requests hay chèn nguyên URL có token vào lỗi)."""
    if BOT_TOKEN and text:
        return text.replace(BOT_TOKEN, "***TOKEN***")
    return text
