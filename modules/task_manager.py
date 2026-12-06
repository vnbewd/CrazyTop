from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from datetime import datetime
from typing import Any

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "data", "crazytop.db")
LOG_PATH = os.path.join(BASE_DIR, "logs", "task_manager.log")

os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)

log = logging.getLogger("crazytop.task_manager")
if not log.handlers:
    log.setLevel(logging.INFO)
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(fh)

_LOCK = threading.RLock()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db() -> None:
    with _LOCK:
        try:
            with _conn() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS task_runs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        job_key TEXT DEFAULT '',
                        title TEXT NOT NULL,
                        intent TEXT DEFAULT 'RUN',
                        status TEXT NOT NULL DEFAULT 'queued',
                        detail TEXT DEFAULT '',
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    """
                )
                conn.commit()
        except Exception as exc:
            log.exception("Lỗi init_db SQLite: %s", exc)


def record_task(title: str, intent: str = "RUN", status: str = "queued", detail: str = "", job_key: str = "") -> int:
    init_db()
    now = _now()
    with _LOCK:
        try:
            with _conn() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO task_runs (job_key, title, intent, status, detail, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (job_key, title, intent, status, detail[:1000], now, now),
                )
                conn.commit()
                return int(cur.lastrowid)
        except Exception as exc:
            log.exception("Lỗi record_task: %s", exc)
            return -1


def update_task_status(run_id: int | None, status: str, detail: str = "") -> None:
    if not run_id or run_id < 0:
        return
    with _LOCK:
        try:
            with _conn() as conn:
                conn.execute(
                    "UPDATE task_runs SET status = ?, detail = ?, updated_at = ? WHERE id = ?;",
                    (status, detail[:1000], _now(), run_id),
                )
                conn.commit()
        except Exception as exc:
            log.exception("Lỗi update_task_status #%s: %s", run_id, exc)


def pause_active_tasks(reason: str = "Dừng khẩn cấp /dung") -> int:
    with _LOCK:
        try:
            with _conn() as conn:
                cur = conn.execute(
                    """
                    UPDATE task_runs
                    SET status = 'paused', detail = ?, updated_at = ?
                    WHERE status IN ('queued', 'running');
                    """,
                    (reason[:1000], _now()),
                )
                conn.commit()
                return int(cur.rowcount or 0)
        except Exception as exc:
            log.exception("Lỗi pause_active_tasks: %s", exc)
            return 0


def list_recent_tasks(limit: int = 10) -> list[dict[str, Any]]:
    init_db()
    with _LOCK:
        try:
            with _conn() as conn:
                rows = conn.execute("SELECT * FROM task_runs ORDER BY id DESC LIMIT ?;", (limit,)).fetchall()
                return [dict(r) for r in rows]
        except Exception as exc:
            log.exception("Lỗi list_recent_tasks: %s", exc)
            return []


def format_recent_tasks(limit: int = 8) -> str:
    rows = list_recent_tasks(limit=limit)
    if not rows:
        return "SQLite: chưa có lịch sử tác vụ."
    icon = {"queued": "⏳", "running": "▶️", "paused": "⏸️", "done": "✅", "failed": "❌", "stopped": "🛑"}
    lines = ["Lịch sử tác vụ gần nhất (SQLite):"]
    for r in rows:
        st = r.get("status", "")
        line = f"{icon.get(st, '•')} #{r['id']} [{st}] {r['title']} ({r['updated_at']})"
        if r.get("detail"):
            line += f"\n   - {r['detail'][:120]}"
        lines.append(line)
    return "\n".join(lines)