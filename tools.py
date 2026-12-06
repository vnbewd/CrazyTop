import json
from datetime import datetime
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
MEMORY_FILE = BASE_DIR / "memory_notes.json"
MAX_CHARS = 3000
MAX_WRITE_CHARS = 8000

# Mô hình AI chỉ được đọc/ghi dữ liệu, không được đụng vào bí mật hay mã chạy.
BLOCKED_DIRS = {"venv", ".venv", ".git", "profiles", "__pycache__"}
BLOCKED_READ_SUFFIXES = {".env", ".pem", ".key", ".pyc", ".pfx"}
BLOCKED_READ_NAMES = {"rclone.conf"}
BLOCKED_WRITE_SUFFIXES = {
    ".py", ".pyw", ".bat", ".cmd", ".ps1", ".sh", ".exe", ".dll", ".js", ".vbs", ".env",
}


def _is_blocked(target: Path, for_write: bool) -> str | None:
    """Trả về lý do từ chối nếu đường dẫn thuộc nhóm nhạy cảm, ngược lại None."""
    try:
        rel_parts = target.relative_to(BASE_DIR).parts
    except ValueError:
        return "Đường dẫn nằm ngoài dự án."
    if any(part.lower() in BLOCKED_DIRS for part in rel_parts):
        return "Thư mục này bị khóa với trợ lý AI."
    name = target.name.lower()
    if name.startswith(".env") or name in BLOCKED_READ_NAMES or target.suffix.lower() in BLOCKED_READ_SUFFIXES:
        return "Tệp chứa bí mật, không được phép truy cập."
    if for_write and target.suffix.lower() in BLOCKED_WRITE_SUFFIXES:
        return "Không được ghi vào tệp mã/thực thi."
    return None


def _resolve_safe_path(rel_path: str, for_write: bool = False, check_blocked: bool = False) -> tuple[bool, Path | str]:
    """Đảm bảo đường dẫn luôn nằm trong BASE_DIR (và không phải tệp nhạy cảm khi check_blocked)."""
    clean_rel = (rel_path or ".").strip().lstrip("/\\")
    target = (BASE_DIR / clean_rel).resolve()
    if target != BASE_DIR and BASE_DIR not in target.parents:
        return False, f"Từ chối truy cập ngoài thư mục cho phép: {rel_path}"
    if check_blocked:
        reason = _is_blocked(target, for_write)
        if reason:
            return False, f"Từ chối: {reason} ({rel_path})"
    return True, target


def _result(ok: bool, data: Any = None, error: str | None = None, hint: str | None = None) -> str:
    return json.dumps(
        {"ok": ok, "data": data, "error": error, "hint": hint},
        ensure_ascii=False,
    )


def _preview_text(text: str, limit: int = 240) -> str:
    clean = text.replace("\r\n", "\n")
    if len(clean) <= limit:
        return clean
    return clean[:limit] + f"\n... (còn {len(clean) - limit} ký tự)"


def list_dir(path: str = ".") -> str:
    """Liệt kê tệp và thư mục con trong phạm vi dự án."""
    allowed, target = _resolve_safe_path(path)
    if not allowed:
        return _result(
            False,
            error=str(target),
            hint="Hãy dùng đường dẫn tương đối bên trong dự án, ví dụ '.' hoặc 'src'.",
        )

    assert isinstance(target, Path)
    if not target.exists():
        return _result(
            False,
            error=f"Không tìm thấy đường dẫn: {path}",
            hint="Gọi list_dir('.') để xem cấu trúc thư mục gốc.",
        )
    if not target.is_dir():
        return _result(
            False,
            error=f"Đây là tệp, không phải thư mục: {path}",
            hint="Hãy gọi read_file với đường dẫn này thay vì list_dir.",
        )

    entries = []
    for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        entries.append({
            "name": item.name,
            "type": "dir" if item.is_dir() else "file",
            "size": item.stat().st_size if item.is_file() else None,
        })

    return _result(True, data={"path": str(target.relative_to(BASE_DIR)) or ".", "entries": entries})


def read_file(path: str, max_lines: int = 120) -> str:
    """Đọc nội dung tệp văn bản trong phạm vi dự án."""
    allowed, target = _resolve_safe_path(path, check_blocked=True)
    if not allowed:
        return _result(False, error=str(target), hint="Chỉ đọc tệp nằm trong thư mục dự án.")

    assert isinstance(target, Path)
    if not target.exists() or not target.is_file():
        return _result(False, error=f"Không tìm thấy tệp: {path}", hint="Dùng list_dir để kiểm tra tên tệp chính xác.")

    max_lines = max(1, min(int(max_lines or 120), 400))
    try:
        raw_text = target.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        return _result(False, error=str(exc), hint="Tệp có thể không phải văn bản UTF-8.")

    lines = raw_text.splitlines()
    truncated_lines = len(lines) > max_lines
    content = "\n".join(lines[:max_lines])

    truncated_chars = False
    if len(content) > MAX_CHARS:
        content = content[:MAX_CHARS]
        truncated_chars = True

    return _result(
        True,
        data={
            "path": str(target.relative_to(BASE_DIR)),
            "total_lines": len(lines),
            "shown_lines": min(len(lines), max_lines),
            "truncated": truncated_lines or truncated_chars,
            "content": content,
        },
    )


def write_file(
    path: str,
    content: str,
    mode: str = "overwrite",
    confirm_callback=None,
) -> str:
    """
    Ghi hoặc nối nội dung vào tệp trong phạm vi dự án, có bước xác nhận từ người dùng.
    mode: 'overwrite' (ghi đè/tạo mới) hoặc 'append' (nối thêm vào cuối).
    """
    allowed, target = _resolve_safe_path(path, for_write=True, check_blocked=True)
    if not allowed:
        return _result(
            False,
            error=str(target),
            hint="Chỉ được ghi tệp dữ liệu (.txt, .md, .json...) bên trong thư mục dự án.",
        )

    assert isinstance(target, Path)
    mode = (mode or "overwrite").strip().lower()
    if mode not in {"overwrite", "append"}:
        return _result(
            False,
            error=f"Chế độ ghi không hợp lệ: {mode}",
            hint="Chỉ dùng mode='overwrite' hoặc mode='append'.",
        )

    if len(content) > MAX_WRITE_CHARS:
        return _result(
            False,
            error=f"Nội dung quá dài ({len(content)} ký tự > {MAX_WRITE_CHARS}).",
            hint="Hãy chia nhỏ nội dung thành các phần ngắn hơn rồi ghi từng phần.",
        )

    existed = target.exists()
    rel_name = str(target.relative_to(BASE_DIR))
    action_label = "NỐI THÊM VÀO" if mode == "append" else ("GHI ĐÈ" if existed else "TẠO MỚI")

    print("\n[XÁC NHẬN GHI TỆP]")
    print(f"- Thao tác : {action_label}")
    print(f"- Tệp đích : {rel_name}")
    print(f"- Độ dài   : {len(content)} ký tự")
    print(f"- Xem trước:\n{_preview_text(content)}")

    approved = False
    if callable(confirm_callback):
        approved = bool(confirm_callback(rel_name, mode, existed, content))
    else:
        ans = input("Đồng ý ghi tệp này? (y/n): ").strip().lower()
        approved = ans in {"y", "yes", "ok", "c", "co", "có"}

    if not approved:
        return _result(
            False,
            data={"path": rel_name, "cancelled": True},
            error="Người dùng từ chối xác nhận ghi tệp (hoặc hết thời gian chờ).",
            hint="Không ghi lại tệp này nữa; hãy báo cho người dùng biết thao tác đã bị hủy.",
        )

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "append":
            existing_text = target.read_text(encoding="utf-8", errors="replace") if existed else ""
            sep = "\n" if existing_text and not existing_text.endswith("\n") else ""
            target.write_text(existing_text + sep + content, encoding="utf-8")
        else:
            target.write_text(content, encoding="utf-8")
    except Exception as exc:
        return _result(
            False,
            error=f"Lỗi khi ghi tệp: {exc}",
            hint="Kiểm tra xem tệp có đang bị khóa bởi tiến trình khác không.",
        )

    return _result(
        True,
        data={
            "path": rel_name,
            "mode": mode,
            "bytes_written": len(content.encode("utf-8")),
        },
    )


def _load_memory_items() -> list[dict]:
    if not MEMORY_FILE.exists():
        return []
    try:
        raw = json.loads(MEMORY_FILE.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except Exception:
        return []


def save_note(note: str, tag: str = "general") -> str:
    """Lưu một ghi chú dài hạn ra memory_notes.json."""
    clean_note = (note or "").strip()
    if not clean_note:
        return _result(False, error="Nội dung ghi chú trống.", hint="Truyền chuỗi 'note' có ý nghĩa.")

    items = _load_memory_items()
    record = {
        "id": len(items) + 1,
        "tag": (tag or "general").strip()[:30],
        "note": clean_note[:500],
        "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    items.append(record)
    MEMORY_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    return _result(True, data={"saved": record, "total_notes": len(items)})


def read_notes(limit: int = 15, tag: str | None = None) -> str:
    """Đọc các ghi chú đã lưu từ memory_notes.json."""
    items = _load_memory_items()
    if tag:
        t = tag.strip().lower()
        items = [x for x in items if str(x.get("tag", "")).lower() == t]
    limit = max(1, min(int(limit or 15), 50))
    recent = items[-limit:]
    return _result(True, data={"count": len(recent), "notes": recent})


def format_memory_context(limit: int = 10) -> str:
    """Tạo đoạn ngữ cảnh ghi chú ngắn gọn để nạp đầu phiên."""
    items = _load_memory_items()[-limit:]
    if not items:
        return "Chưa có ghi chú dài hạn nào được lưu."
    lines = [f"- [{x.get('tag', 'general')}] {x.get('note', '')}" for x in items]
    return "\n".join(lines)


TOOLS = {
    "list_dir": list_dir,
    "read_file": read_file,
    "write_file": write_file,
    "save_note": save_note,
    "read_notes": read_notes,
}