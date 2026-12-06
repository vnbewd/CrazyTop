"""Lịch chạy định kỳ và báo cáo sáng/tối cho CrazyTop.

Lịch lưu ở data/schedule.json. Giờ theo giờ của máy (Windows). Phần này chỉ chứa hàm thuần và
đọc/ghi file để dễ kiểm thử; vòng lặp kiểm tra giờ nằm trong telegram_bot.py.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

ACTIONS = {"ca2": "Ca 2 (cả hai trình duyệt)", "chrome": "Chrome", "coccoc": "Cốc Cốc"}
DAY_NAMES = {0: "T2", 1: "T3", 2: "T4", 3: "T5", 4: "T6", 5: "T7", 6: "CN"}
DAY_TOKENS = {"t2": 0, "t3": 1, "t4": 2, "t5": 3, "t6": 4, "t7": 5, "cn": 6}
DEFAULT_REPORT_TIMES = ["08:00", "20:00"]
GRACE_MINUTES = 10  # bot bật trễ quá mức này so với giờ hẹn thì bỏ qua lượt đó, không chạy bù


def schedule_path(base: Path) -> Path:
    return Path(base) / "data" / "schedule.json"


def load_schedule(base: Path) -> dict:
    try:
        data = json.loads(schedule_path(base).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data.setdefault("items", [])
    data.setdefault("report_times", list(DEFAULT_REPORT_TIMES))
    data.setdefault("reports_sent", {})
    return data


def save_schedule(base: Path, data: dict) -> None:
    path = schedule_path(base)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def valid_time(text: str) -> str | None:
    m = re.fullmatch(r"\s*(\d{1,2})[:h](\d{2})\s*", text or "")
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    return f"{h:02d}:{mi:02d}" if h < 24 and mi < 60 else None


def parse_days(token: str) -> list[int] | None:
    """'t2,t4,t6' -> [0,2,4]; 'hangngay' hoặc rỗng -> [] (mọi ngày). Sai cú pháp -> None."""
    t = (token or "").strip().lower()
    if t in {"", "hangngay", "hàng", "moingay", "*"}:
        return []
    days = []
    for part in re.split(r"[,\s]+", t):
        if part not in DAY_TOKENS:
            return None
        days.append(DAY_TOKENS[part])
    return sorted(set(days))


def add_item(data: dict, hhmm: str, action: str, days: list[int]) -> dict:
    next_id = max([i["id"] for i in data["items"]] or [0]) + 1
    item = {"id": next_id, "time": hhmm, "action": action, "days": days, "enabled": True, "last_run": ""}
    data["items"].append(item)
    return item


def find_item(data: dict, item_id: int) -> dict | None:
    return next((i for i in data["items"] if i["id"] == item_id), None)


def describe_item(item: dict) -> str:
    days = "hằng ngày" if not item["days"] else ",".join(DAY_NAMES[d] for d in item["days"])
    state = "" if item.get("enabled", True) else " [TẮT]"
    return f"#{item['id']} {item['time']} {days}: {ACTIONS.get(item['action'], item['action'])}{state}"


def _at(now: datetime, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return now.replace(hour=h, minute=m, second=0, microsecond=0)


def due_items(data: dict, now: datetime) -> list[dict]:
    """Các mục đến giờ (trong khoảng GRACE_MINUTES sau giờ hẹn), hôm nay chưa chạy."""
    today = now.strftime("%Y-%m-%d")
    out = []
    for item in data["items"]:
        if not item.get("enabled", True) or item.get("last_run") == today:
            continue
        if item["days"] and now.weekday() not in item["days"]:
            continue
        start = _at(now, item["time"])
        if start <= now <= start + timedelta(minutes=GRACE_MINUTES):
            out.append(item)
    return out


def due_reports(data: dict, now: datetime) -> list[str]:
    today = now.strftime("%Y-%m-%d")
    sent = data["reports_sent"]
    out = []
    for hhmm in data["report_times"]:
        start = _at(now, hhmm)
        if start <= now <= start + timedelta(minutes=GRACE_MINUTES) and sent.get(hhmm) != today:
            out.append(hhmm)
    return out


# ------------------------------------------------------------------ báo cáo
def _count_lines(path: Path) -> int:
    try:
        return sum(1 for ln in path.read_text(encoding="utf-8-sig").splitlines() if ln.strip())
    except OSError:
        return 0


def build_daily_report(base: Path, now: datetime, max_per_day: int = 0, recent_tasks: str = "") -> str:
    base = Path(base)
    try:
        state = json.loads((base / "data" / "fb_state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    daily = state.get("daily", {})
    today = now.strftime("%Y-%m-%d")
    yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    cap = f"/{max_per_day}" if max_per_day else ""
    lines = [f"BÁO CÁO CRAZYTOP {now.strftime('%H:%M %d/%m/%Y')}"]
    for key, label in (("CHROME", "Chrome"), ("COCCOC", "Cốc Cốc")):
        folder = "chrome" if key == "CHROME" else "coccoc"
        t = int(daily.get(today, {}).get(key, 0))
        y = int(daily.get(yesterday, {}).get(key, 0))
        left = _count_lines(base / "data" / folder / "groups.txt")
        done = _count_lines(base / "data" / folder / "da_dang.txt")
        lines.append(f"- {label}: hôm nay {t}{cap} bài, hôm qua {y}; còn {left} nhóm chờ, đã đăng tổng {done} nhóm.")

    try:
        from modules.post_verifier import DB_PATH

        with sqlite3.connect(str(DB_PATH), timeout=5) as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(success_count),0), COALESCE(SUM(pending_count),0), COALESCE(SUM(fail_count),0) "
                "FROM group_post_stats"
            ).fetchone()
        lines.append(f"- Tổng từ trước tới nay: {row[0]} thành công, {row[1]} chờ duyệt, {row[2]} lỗi.")
    except Exception:
        pass
    if recent_tasks:
        lines.append("\n" + recent_tasks)
    return "\n".join(lines)
