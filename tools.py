from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

try:
    import config as _config
except ImportError:
    _config = None

try:
    from modules.gdrive_agent import (
        drive_search as _api_drive_search,
        drive_read as _api_drive_read,
        drive_trash as _api_drive_trash,
    )
except ImportError:
    _api_drive_search = None
    _api_drive_read = None
    _api_drive_trash = None

try:
    from modules.github_agent import (
        github_list_files as _api_github_list_files,
        github_read_file as _api_github_read_file,
        github_recent_commits as _api_github_recent_commits,
    )
except ImportError:
    _api_github_list_files = None
    _api_github_read_file = None
    _api_github_recent_commits = None

BASE_DIR = (
    Path(_config.BASE_DIR).resolve()
    if _config is not None and getattr(_config, "BASE_DIR", None)
    else Path(os.environ.get("CRAZYTOP_BASE_DIR", r"D:\JARVIS_AI")).resolve()
)
DATA_DIR = BASE_DIR / "data"
NOTES_FILE = DATA_DIR / "notes.jsonl"

MAX_READ_LINES = 400
MAX_READ_CHARS = 16000
MAX_WRITE_CHARS = 50000
MAX_DIR_ENTRIES = 200

BLOCKED_PARTS = {
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    "env",
    "node_modules",
}

BLOCKED_FILENAMES = {
    ".env",
    "credentials.json",
    "token.json",
    "token_drive.json",
}

BLOCKED_EXTS = {
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".pkl",
    ".pickle",
    ".onnx",
    ".pt",
    ".pth",
    ".sqlite",
    ".sqlite3",
    ".db",
    ".zip",
    ".rar",
    ".7z",
    ".tar",
    ".gz",
}


def _ok(data: Any) -> str:
    return json.dumps({"ok": True, "data": data, "error": None}, ensure_ascii=False, indent=2)


def _err(error: str, hint: str = "") -> str:
    payload: dict[str, Any] = {"ok": False, "data": None, "error": error}
    if hint:
        payload["hint"] = hint
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _resolve_safe_path(rel_or_abs: str, for_write: bool = False) -> tuple[Path | None, str | None]:
    if not isinstance(rel_or_abs, str) or not rel_or_abs.strip():
        return None, "Đường dẫn trống."

    raw = rel_or_abs.strip().strip('"').strip("'")
    if "\x00" in raw:
        return None, "Đường dẫn chứa ký tự null không hợp lệ."

    p = Path(raw)
    if not p.is_absolute():
        p = BASE_DIR / p

    try:
        resolved = p.resolve()
    except OSError as exc:
        return None, f"Không thể chuẩn hóa đường dẫn: {exc}"

    if resolved != BASE_DIR and BASE_DIR not in resolved.parents:
        return None, f"Truy cập bị từ chối: đường dẫn nằm ngoài thư mục dự án ({BASE_DIR})."

    rel_parts = resolved.relative_to(BASE_DIR).parts
    for part in rel_parts:
        low = part.lower()
        if low in BLOCKED_PARTS:
            return None, f"Truy cập bị từ chối: thư mục/mục '{part}' nằm trong danh sách chặn."

    if resolved.name.lower() in BLOCKED_FILENAMES:
        return None, f"Truy cập bị từ chối: tệp nhạy cảm '{resolved.name}'."

    if for_write and resolved.suffix.lower() in BLOCKED_EXTS:
        return None, f"Không cho phép ghi tệp có phần mở rộng '{resolved.suffix}'."

    return resolved, None


def list_dir(path: str = ".") -> str:
    """Liệt kê tệp và thư mục bên trong thư mục dự án."""
    target, err = _resolve_safe_path(path, for_write=False)
    if err or target is None:
        return _err(err or "Đường dẫn không hợp lệ.")

    if not target.exists():
        return _err(f"Thư mục không tồn tại: {target.relative_to(BASE_DIR) if target != BASE_DIR else '.'}")

    if not target.is_dir():
        return _err(f"Đường dẫn không phải thư mục: {target.name}", hint="Hãy dùng read_file để đọc tệp.")

    try:
        entries = sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
    except OSError as exc:
        return _err(f"Lỗi khi đọc thư mục: {exc}")

    items: list[dict[str, Any]] = []
    skipped = 0
    for item in entries:
        low_name = item.name.lower()
        if item.is_dir() and low_name in BLOCKED_PARTS:
            skipped += 1
            continue
        if low_name in BLOCKED_FILENAMES:
            skipped += 1
            continue
        if len(items) >= MAX_DIR_ENTRIES:
            skipped += 1
            continue
        entry_info: dict[str, Any] = {
            "name": item.name,
            "type": "dir" if item.is_dir() else "file",
        }
        if item.is_file():
            try:
                entry_info["size_bytes"] = item.stat().st_size
            except OSError:
                entry_info["size_bytes"] = None
        items.append(entry_info)

    rel_display = "." if target == BASE_DIR else str(target.relative_to(BASE_DIR))
    return _ok(
        {
            "path": rel_display,
            "count": len(items),
            "skipped_or_hidden": skipped,
            "entries": items,
        }
    )


def read_file(path: str, max_lines: int = 200) -> str:
    """Đọc nội dung tệp văn bản trong dự án (giới hạn số dòng và ký tự)."""
    target, err = _resolve_safe_path(path, for_write=False)
    if err or target is None:
        return _err(err or "Đường dẫn không hợp lệ.")

    if not target.exists():
        return _err(f"Tệp không tồn tại: {path}")

    if target.is_dir():
        return _err(f"'{path}' là thư mục, không phải tệp.", hint="Hãy dùng list_dir để xem nội dung thư mục.")

    if target.suffix.lower() in BLOCKED_EXTS:
        return _err(f"Không hỗ trợ đọc tệp nhị phân/cơ sở dữ liệu có đuôi '{target.suffix}'.")

    try:
        line_cap = max(1, min(int(max_lines), MAX_READ_LINES))
    except (ValueError, TypeError):
        line_cap = 200

    try:
        raw_bytes = target.read_bytes()
    except OSError as exc:
        return _err(f"Không thể đọc tệp: {exc}")

    if b"\x00" in raw_bytes[:4096]:
        return _err("Tệp có vẻ là dữ liệu nhị phân, không phải văn bản.")

    text = raw_bytes.decode("utf-8", errors="replace")
    all_lines = text.splitlines()
    total_lines = len(all_lines)
    selected_lines = all_lines[:line_cap]
    truncated_by_lines = total_lines > line_cap

    content = "\n".join(selected_lines)
    truncated_by_chars = False
    if len(content) > MAX_READ_CHARS:
        content = content[:MAX_READ_CHARS]
        truncated_by_chars = True

    rel_display = str(target.relative_to(BASE_DIR))
    return _ok(
        {
            "path": rel_display,
            "total_lines": total_lines,
            "returned_lines": len(selected_lines),
            "truncated": truncated_by_lines or truncated_by_chars,
            "content": content,
        }
    )


def write_file(
    path: str,
    content: str,
    mode: str = "overwrite",
    confirm_callback: Callable[[str, str, bool, str], bool] | None = None,
) -> str:
    """Ghi đè hoặc nối thêm nội dung văn bản vào tệp trong dự án (có hỏi xác nhận)."""
    if mode not in ("overwrite", "append"):
        return _err(f"Chế độ ghi không hợp lệ: '{mode}'.", hint="Chỉ hỗ trợ 'overwrite' hoặc 'append'.")

    if not isinstance(content, str):
        return _err("Nội dung ghi phải là chuỗi ký tự (str).")

    if len(content) > MAX_WRITE_CHARS:
        return _err(f"Nội dung quá dài ({len(content)} ký tự), vượt mức tối đa {MAX_WRITE_CHARS} ký tự.")

    target, err = _resolve_safe_path(path, for_write=True)
    if err or target is None:
        return _err(err or "Đường dẫn không hợp lệ.")

    if target.exists() and target.is_dir():
        return _err(f"Không thể ghi tệp vì '{path}' là một thư mục.")

    existed = target.exists()
    rel_display = str(target.relative_to(BASE_DIR))

    if confirm_callback is not None:
        approved = bool(confirm_callback(rel_display, mode, existed, content))
        if not approved:
            return _err("Người dùng đã từ chối hoặc hủy thao tác ghi tệp.", hint="Không có tệp nào bị thay đổi.")

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if mode == "append":
            existing_text = target.read_text(encoding="utf-8", errors="replace") if existed else ""
            if existing_text and not existing_text.endswith("\n") and not content.startswith("\n"):
                final_text = existing_text + "\n" + content
            else:
                final_text = existing_text + content
            target.write_text(final_text, encoding="utf-8")
        else:
            target.write_text(content, encoding="utf-8")
    except OSError as exc:
        return _err(f"Lỗi khi ghi tệp: {exc}")

    return _ok(
        {
            "path": rel_display,
            "mode": mode,
            "existed_before": existed,
            "written_chars": len(content),
        }
    )


def _normalize_tag(tag: str | None) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\-\u00C0-\u1EF9]+", "_", (tag or "general").strip().lower())
    cleaned = cleaned.strip("_")
    return cleaned[:40] or "general"


def save_note(note: str, tag: str = "general") -> str:
    """Lưu một ghi chú dài hạn vào data/notes.jsonl."""
    if not isinstance(note, str) or not note.strip():
        return _err("Nội dung ghi chú trống.")

    clean_note = note.strip()
    if len(clean_note) > 4000:
        return _err("Ghi chú quá dài (tối đa 4000 ký tự).")

    norm_tag = _normalize_tag(tag)
    record = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "tag": norm_tag,
        "note": clean_note,
    }

    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        with NOTES_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as exc:
        return _err(f"Không thể lưu ghi chú: {exc}")

    return _ok({"saved": record})


def _load_all_notes() -> list[dict[str, str]]:
    if not NOTES_FILE.exists() or not NOTES_FILE.is_file():
        return []

    notes: list[dict[str, str]] = []
    try:
        with NOTES_FILE.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict) and "note" in obj:
                        notes.append(
                            {
                                "timestamp": str(obj.get("timestamp", "")),
                                "tag": _normalize_tag(str(obj.get("tag", "general"))),
                                "note": str(obj.get("note", "")),
                            }
                        )
                except json.JSONDecodeError:
                    continue
    except OSError:
        return []
    return notes


def read_notes(limit: int = 20, tag: str | None = None) -> str:
    """Đọc lại các ghi chú đã lưu trong data/notes.jsonl, có thể lọc theo tag."""
    try:
        cap = max(1, min(int(limit), 100))
    except (ValueError, TypeError):
        cap = 20

    notes = _load_all_notes()
    if tag is not None and str(tag).strip():
        target_tag = _normalize_tag(str(tag))
        notes = [n for n in notes if n["tag"] == target_tag]

    selected = notes[-cap:]
    return _ok(
        {
            "total_matched": len(notes),
            "returned": len(selected),
            "tag_filter": _normalize_tag(tag) if (tag and str(tag).strip()) else None,
            "notes": selected,
        }
    )


def format_memory_context(limit: int = 10) -> str:
    """Trả về chuỗi tóm tắt các ghi chú gần nhất để nhét vào system prompt."""
    notes = _load_all_notes()
    if not notes:
        return ""
    recent = notes[-max(1, min(limit, 30)) :]
    lines = [f"- [{n['timestamp']}] (#{n['tag']}) {n['note']}" for n in recent]
    return "\n".join(lines)


def drive_search_tool(query: str = "", limit: int = 10) -> str:
    """Tìm kiếm file trên Google Drive qua gdrive_agent."""
    if _api_drive_search is None:
        return _err("Chưa có module modules.gdrive_agent hoặc thiếu thư viện Google Drive API.")
    try:
        lim = max(1, min(int(limit), 25))
    except (ValueError, TypeError):
        lim = 10
    raw = _api_drive_search(query=str(query or ""), limit=lim)
    try:
        parsed = json.loads(raw)
        if parsed.get("ok"):
            return _ok(parsed)
        return _err(parsed.get("error") or "Lỗi tìm kiếm Google Drive.")
    except json.JSONDecodeError:
        return _ok({"raw": raw})


def drive_read_tool(file_id: str, max_chars: int = 8000) -> str:
    """Đọc nội dung file trên Google Drive theo file_id."""
    if not isinstance(file_id, str) or not file_id.strip():
        return _err("Thiếu file_id của file trên Google Drive.")
    if _api_drive_read is None:
        return _err("Chưa có module modules.gdrive_agent hoặc thiếu thư viện Google Drive API.")
    try:
        cap = max(500, min(int(max_chars), 16000))
    except (ValueError, TypeError):
        cap = 8000
    raw = _api_drive_read(file_id=file_id.strip(), max_chars=cap)
    try:
        parsed = json.loads(raw)
        if parsed.get("ok"):
            return _ok(parsed)
        return _err(parsed.get("error") or "Không đọc được file trên Google Drive.")
    except json.JSONDecodeError:
        return _ok({"raw": raw})


def drive_trash_tool(
    file_id: str,
    confirm_callback: Callable[[str, str, bool, str], bool] | None = None,
) -> str:
    """Chuyển file trên Google Drive vào Thùng rác (có hỏi xác nhận qua confirm_callback nếu có)."""
    if not isinstance(file_id, str) or not file_id.strip():
        return _err("Thiếu file_id của file trên Google Drive.")
    if _api_drive_trash is None:
        return _err("Chưa có module modules.gdrive_agent hoặc thiếu thư viện Google Drive API.")
    raw = _api_drive_trash(file_id=file_id.strip(), confirm_callback=confirm_callback)
    try:
        parsed = json.loads(raw)
        if parsed.get("ok"):
            return _ok(parsed)
        return _err(parsed.get("error") or "Không chuyển được file vào Thùng rác.")
    except json.JSONDecodeError:
        return _ok({"raw": raw})


def github_list_files_tool(path: str = "", ref: str = "main", limit: int = 100) -> str:
    """Liệt kê file và thư mục trên repository GitHub qua github_agent."""
    if _api_github_list_files is None:
        return _err("Chưa có module modules.github_agent.")
    try:
        lim = max(1, min(int(limit), 200))
    except (ValueError, TypeError):
        lim = 100
    raw = _api_github_list_files(path=str(path or ""), ref=str(ref or "main"), limit=lim)
    try:
        parsed = json.loads(raw)
        if parsed.get("ok"):
            return _ok(parsed)
        return _err(parsed.get("error") or "Lỗi liệt kê file GitHub.")
    except json.JSONDecodeError:
        return _ok({"raw": raw})


def github_read_file_tool(path: str, ref: str = "main", max_chars: int = 12000) -> str:
    """Đọc nội dung file trên repository GitHub qua github_agent."""
    if not isinstance(path, str) or not path.strip():
        return _err("Thiếu đường dẫn file (path) trên GitHub.")
    if _api_github_read_file is None:
        return _err("Chưa có module modules.github_agent.")
    try:
        cap = max(500, min(int(max_chars), 100000))
    except (ValueError, TypeError):
        cap = 12000
    raw = _api_github_read_file(path=path.strip(), ref=str(ref or "main"), max_chars=cap)
    try:
        parsed = json.loads(raw)
        if parsed.get("ok"):
            return _ok(parsed)
        return _err(parsed.get("error") or "Không đọc được file trên GitHub.")
    except json.JSONDecodeError:
        return _ok({"raw": raw})


def github_recent_commits_tool(limit: int = 5, ref: str = "main") -> str:
    """Xem danh sách commit gần nhất trên repository GitHub qua github_agent."""
    if _api_github_recent_commits is None:
        return _err("Chưa có module modules.github_agent.")
    try:
        lim = max(1, min(int(limit), 30))
    except (ValueError, TypeError):
        lim = 5
    raw = _api_github_recent_commits(limit=lim, ref=str(ref or "main"))
    try:
        parsed = json.loads(raw)
        if parsed.get("ok"):
            return _ok(parsed)
        return _err(parsed.get("error") or "Lỗi đọc lịch sử commit GitHub.")
    except json.JSONDecodeError:
        return _ok({"raw": raw})


TOOLS: dict[str, Callable[..., str]] = {
    "list_dir": list_dir,
    "read_file": read_file,
    "write_file": write_file,
    "save_note": save_note,
    "read_notes": read_notes,
    "drive_search": drive_search_tool,
    "drive_read": drive_read_tool,
    "drive_trash": drive_trash_tool,
    "github_list_files": github_list_files_tool,
    "github_read_file": github_read_file_tool,
    "github_recent_commits": github_recent_commits_tool,
}

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "name": "list_dir",
        "description": "Liệt kê tệp và thư mục bên trong thư mục dự án (an toàn, chặn thư mục nhạy cảm).",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Đường dẫn tương đối so với gốc dự án, mặc định là '.'",
                    "default": ".",
                }
            },
            "required": [],
        },
    },
    {
        "name": "read_file",
        "description": "Đọc nội dung một tệp văn bản trong dự án.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Đường dẫn tệp cần đọc (tương đối so với gốc dự án).",
                },
                "max_lines": {
                    "type": "integer",
                    "description": "Số dòng tối đa cần đọc (1..400, mặc định 200).",
                    "default": 200,
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "Ghi đè hoặc nối thêm nội dung vào tệp trong dự án (cần xác nhận người dùng khi chạy qua bot).",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Đường dẫn tệp cần ghi.",
                },
                "content": {
                    "type": "string",
                    "description": "Nội dung văn bản cần ghi.",
                },
                "mode": {
                    "type": "string",
                    "enum": ["overwrite", "append"],
                    "description": "Chế độ ghi: 'overwrite' (ghi đè) hoặc 'append' (nối thêm).",
                    "default": "overwrite",
                },
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "save_note",
        "description": "Lưu ghi chú dài hạn vào data/notes.jsonl.",
        "parameters": {
            "type": "object",
            "properties": {
                "note": {
                    "type": "string",
                    "description": "Nội dung ghi chú cần lưu.",
                },
                "tag": {
                    "type": "string",
                    "description": "Nhãn phân loại ghi chú, ví dụ: 'general', 'novel', 'coding'.",
                    "default": "general",
                },
            },
            "required": ["note"],
        },
    },
    {
        "name": "read_notes",
        "description": "Đọc lại các ghi chú đã lưu trong data/notes.jsonl.",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Số ghi chú gần nhất cần lấy (1..100, mặc định 20).",
                    "default": 20,
                },
                "tag": {
                    "type": "string",
                    "description": "Lọc theo nhãn (tùy chọn).",
                },
            },
            "required": [],
        },
    },
    {
        "name": "drive_search",
        "description": "Tìm kiếm file trên Google Drive theo từ khóa tên hoặc nội dung và lấy file_id.",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Từ khóa tìm kiếm trên Google Drive (để trống nếu muốn liệt kê file mới nhất).",
                    "default": "",
                },
                "limit": {
                    "type": "integer",
                    "description": "Số file tối đa trả về (1..25, mặc định 10).",
                    "default": 10,
                },
            },
            "required": [],
        },
    },
    {
        "name": "drive_read",
        "description": "Đọc nội dung một file trên Google Drive theo file_id (hỗ trợ Google Docs, Sheets, Slides, PDF, TXT, MD, JSON...).",
        "parameters": {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "ID của file trên Google Drive (lấy từ drive_search).",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Số ký tự tối đa cần đọc (500..16000, mặc định 8000).",
                    "default": 8000,
                },
            },
            "required": ["file_id"],
        },
    },
    {
        "name": "drive_trash",
        "description": "Chuyển một file trên Google Drive vào Thùng rác (an toàn, có hỏi xác nhận).",
        "parameters": {
            "type": "object",
            "properties": {
                "file_id": {
                    "type": "string",
                    "description": "ID của file trên Google Drive cần đưa vào Thùng rác.",
                },
            },
            "required": ["file_id"],
        },
    },
    {
        "name": "github_list_files",
        "description": "Liệt kê file và thư mục trên repository GitHub của dự án.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Đường dẫn thư mục hoặc file trên repo GitHub (mặc định là gốc '').",
                    "default": "",
                },
                "ref": {
                    "type": "string",
                    "description": "Tên nhánh hoặc commit/tag (mặc định 'main').",
                    "default": "main",
                },
                "limit": {
                    "type": "integer",
                    "description": "Số mục tối đa trả về (1..200, mặc định 100).",
                    "default": 100,
                },
            },
            "required": [],
        },
    },
    {
        "name": "github_read_file",
        "description": "Đọc nội dung một file từ repository GitHub (giữ nguyên thụt dòng gốc).",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Đường dẫn file trên repo GitHub, ví dụ: 'HANDOFF.md' hoặc 'modules/github_agent.py'.",
                },
                "ref": {
                    "type": "string",
                    "description": "Tên nhánh hoặc commit/tag (mặc định 'main').",
                    "default": "main",
                },
                "max_chars": {
                    "type": "integer",
                    "description": "Số ký tự tối đa cần đọc (500..100000, mặc định 12000).",
                    "default": 12000,
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "github_recent_commits",
        "description": "Xem danh sách các commit gần nhất trên repository GitHub.",
        "parameters": {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "description": "Số commit gần nhất cần lấy (1..30, mặc định 5).",
                    "default": 5,
                },
                "ref": {
                    "type": "string",
                    "description": "Tên nhánh hoặc commit/tag (mặc định 'main').",
                    "default": "main",
                },
            },
            "required": [],
        },
    },
]