from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "data", "crazytop.db")


def _get_conn() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def init_verify_db() -> None:
    """Tạo bảng lưu kết quả hậu kiểm đăng bài theo từng nhóm."""
    with _get_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS group_post_stats (
                group_url TEXT PRIMARY KEY,
                success_count INTEGER DEFAULT 0,
                pending_count INTEGER DEFAULT 0,
                fail_count INTEGER DEFAULT 0,
                last_status TEXT DEFAULT '',
                last_detail TEXT DEFAULT '',
                updated_at TEXT DEFAULT ''
            )
            """
        )
        conn.commit()


def verify_fb_post_result(page, content_snippet: str = "", wait_sec: float = 4.0) -> tuple[str, str]:
    """
    Hậu kiểm thực tế trên Playwright sau khi bấm nút Đăng.
    Trả về: (status, detail) với status thuộc {'success', 'pending', 'failed'}.
    """
    time.sleep(wait_sec)
    try:
        body_text = (page.inner_text("body") or "").lower()
    except Exception as exc:
        return "failed", f"Không đọc được nội dung trang sau khi đăng: {exc}"

    pending_signals = [
        "đang chờ phê duyệt",
        "chờ quản trị viên phê duyệt",
        "bài viết của bạn đang chờ",
        "pending approval",
        "submitted for approval",
        "quản trị viên sẽ xem xét",
    ]
    if any(sig in body_text for sig in pending_signals):
        return "pending", "Bài viết chuyển sang trạng thái chờ duyệt."

    fail_signals = [
        "không thể đăng",
        "bạn tạm thời bị chặn",
        "couldn't post",
        "something went wrong",
        "đã xảy ra lỗi",
    ]
    if any(sig in body_text for sig in fail_signals):
        return "failed", "Facebook báo lỗi hoặc hạn chế đăng bài."

    snippet = (content_snippet or "").strip().lower()
    if snippet:
        probe = snippet[:35]
        if probe and probe in body_text:
            return "success", "Đã thấy nội dung bài viết xuất hiện trên feed nhóm."

    # Nếu không thấy thông báo chờ duyệt hay lỗi, kiểm tra xem hộp thoại soạn bài đã đóng chưa
    try:
        dialog_visible = page.locator("div[role='dialog']").first.is_visible(timeout=1000)
        if dialog_visible:
            return "failed", "Hộp thoại đăng bài vẫn mở, có thể chưa bấm Đăng thành công."
    except Exception:
        pass

    return "success", "Hộp thoại đăng bài đã đóng, không có cảnh báo lỗi/chờ duyệt."


def record_post_verification(group_url: str, status: str, detail: str = "") -> None:
    """Lưu kết quả hậu kiểm vào SQLite để thống kê và ưu tiên nhóm."""
    if not group_url:
        return
    init_verify_db()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    s_inc = 1 if status == "success" else 0
    p_inc = 1 if status == "pending" else 0
    f_inc = 1 if status == "failed" else 0

    with _get_conn() as conn:
        conn.execute(
            """
            INSERT INTO group_post_stats (
                group_url, success_count, pending_count, fail_count, last_status, last_detail, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(group_url) DO UPDATE SET
                success_count = success_count + excluded.success_count,
                pending_count = pending_count + excluded.pending_count,
                fail_count = fail_count + excluded.fail_count,
                last_status = excluded.last_status,
                last_detail = excluded.last_detail,
                updated_at = excluded.updated_at
            """,
            (group_url, s_inc, p_inc, f_inc, status, detail[:300], now),
        )
        conn.commit()


def get_prioritized_groups(group_urls: list[str]) -> list[str]:
    """Sắp xếp danh sách nhóm: ưu tiên nhóm đăng thành công nhiều, đẩy nhóm hay lỗi xuống cuối."""
    if not group_urls:
        return []
    init_verify_db()
    with _get_conn() as conn:
        rows = conn.execute(
            "SELECT group_url, success_count, pending_count, fail_count FROM group_post_stats"
        ).fetchall()

    score_map: dict[str, int] = {}
    for r in rows:
        # Thành công +3 điểm, chờ duyệt +0, lỗi -2 điểm
        score_map[r["group_url"]] = int(r["success_count"]) * 3 - int(r["fail_count"]) * 2

    return sorted(group_urls, key=lambda url: score_map.get(url, 0), reverse=True)