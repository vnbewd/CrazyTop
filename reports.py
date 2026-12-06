"""Báo cáo sau tác vụ: so sánh số dòng của các file kết quả trước và sau khi chạy."""
from __future__ import annotations

from pathlib import Path

ROOT_PATTERNS = ["clean_*.txt", "joined_*.txt", "unjoined_*.txt", "groups_*.txt", "merged_groups.txt"]
DATA_PATTERNS = ["*/da_dang.txt", "*/groups.txt"]
MAX_FILE_BYTES = 5 * 1024 * 1024


def _read_lines(path: Path) -> list[str]:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return []
        return [ln.strip() for ln in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines() if ln.strip()]
    except OSError:
        return []


def snapshot(base: Path) -> dict[str, list[str]]:
    """Chụp nội dung các file kết quả. Khóa là đường dẫn tương đối (dạng posix)."""
    base = Path(base)
    found: dict[str, list[str]] = {}
    for pattern in ROOT_PATTERNS:
        for path in base.glob(pattern):
            if path.is_file():
                found[path.relative_to(base).as_posix()] = _read_lines(path)
    data_dir = base / "data"
    if data_dir.is_dir():
        for pattern in DATA_PATTERNS:
            for path in data_dir.glob(pattern):
                if path.is_file():
                    found[path.relative_to(base).as_posix()] = _read_lines(path)
    return found


def build_report(before: dict[str, list[str]], after: dict[str, list[str]], sample: int = 5) -> str:
    changes = []
    best_name, best_new = "", []
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name, []), after.get(name, [])
        if old == new:
            continue
        delta = len(new) - len(old)
        sign = f"+{delta}" if delta >= 0 else str(delta)
        changes.append(f"- {name}: {len(old)} -> {len(new)} dòng ({sign})")
        added = [ln for ln in new if ln not in set(old)]
        if len(added) > len(best_new):
            best_name, best_new = name, added

    if not changes:
        return "Không có file kết quả nào thay đổi."

    lines = ["Thay đổi file kết quả:"] + changes
    if best_new:
        lines.append(f"\nMẫu dòng mới trong {best_name} (copy nhanh):")
        lines.extend(best_new[:sample])
        if len(best_new) > sample:
            lines.append(f"... và {len(best_new) - sample} dòng nữa")
    return "\n".join(lines)
