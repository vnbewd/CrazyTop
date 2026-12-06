# Lưu file này thành: D:\JARVIS_AI\modules\update_drive.py
import os
import subprocess
import sys
from datetime import datetime


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REMOTE_TARGET = os.environ.get("CRAZYTOP_DRIVE_REMOTE", "gdrive:CrazyTop").rstrip("/")
# Mã nguồn nằm ở <remote>/code, HANDOFF ở <remote>, tri thức ở <remote>/knowledge (sync_drive.py)
CODE_SUBDIR = "code"
LOGS_DIR = os.path.join(BASE_DIR, "logs")
SYNC_LOG = os.path.join(LOGS_DIR, "update_drive.log")


def _log(msg: str):
    os.makedirs(LOGS_DIR, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(SYNC_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{ts}] {msg}\n")


def _find_rclone() -> str:
    return os.environ.get("RCLONE_EXE", "rclone")


def collect_py_files(root_dir: str = BASE_DIR) -> list[str]:
    """Thu thập file .py trong dự án, bỏ qua thư mục backup và các thư mục môi trường/tạm."""
    excluded_dirs = {
        "venv",
        ".venv",
        "__pycache__",
        ".git",
        "node_modules",
        "downloads",
        "pic",
        "profiles",
        "knowledge",
        "logs",
        "data",
        "tests",
        "backup_20261204",
        "old_backup",
    }
    py_files = []

    for current_root, dirs, files in os.walk(root_dir):
        dirs[:] = [
            d
            for d in dirs
            if d not in excluded_dirs
            and not d.startswith(".")
            and not d.lower().startswith("backup")
        ]
        for fname in sorted(files):
            if fname.lower().endswith(".py"):
                full_path = os.path.join(current_root, fname)
                py_files.append(full_path)

    return py_files


def _rclone_copyto(
    rclone_exe: str, src_path: str, remote_dest: str, timeout: int = 120, update: bool = False
) -> tuple[bool, str]:
    cmd = [rclone_exe, "copyto", src_path, remote_dest]
    if update:
        # Bỏ qua nếu bản ở đích MỚI hơn bản nguồn -> không ghi đè nhầm
        cmd.append("--update")
    proc = subprocess.run(
        cmd,
        cwd=BASE_DIR,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode == 0:
        return True, ""
    err_txt = (proc.stderr or proc.stdout or "").strip()
    return False, err_txt or f"exit code {proc.returncode}"


def push_py_files_to_drive(remote_target: str = REMOTE_TARGET) -> dict:
    """Đẩy toàn bộ file .py hiện tại lên Google Drive qua rclone."""
    rclone_exe = _find_rclone()
    py_files = collect_py_files(BASE_DIR)

    if not py_files:
        msg = "Không tìm thấy file .py nào để cập nhật lên Drive."
        _log(msg)
        return {"ok": False, "uploaded": [], "failed": [], "message": msg}

    uploaded = []
    failed = []

    for src_path in py_files:
        rel_path = os.path.relpath(src_path, BASE_DIR).replace("\\", "/")
        ok, err_txt = _rclone_copyto(rclone_exe, src_path, f"{remote_target}/{CODE_SUBDIR}/{rel_path}")
        if ok:
            uploaded.append(rel_path)
            _log(f"OK PUSH PY -> {remote_target}/{CODE_SUBDIR}/{rel_path}")
        else:
            failed.append({"file": rel_path, "error": err_txt})
            _log(f"FAIL PUSH PY -> {rel_path}: {err_txt}")

    lines = [f"Đã đẩy {len(uploaded)}/{len(py_files)} file .py lên {remote_target}/{CODE_SUBDIR}:"]
    if uploaded:
        lines.append("- Thành công: " + ", ".join(uploaded))
    if failed:
        fail_summary = "; ".join(f"{item['file']} ({item['error']})" for item in failed)
        lines.append(f"- Lỗi ({len(failed)}): {fail_summary}")

    return {
        "ok": len(failed) == 0,
        "uploaded": uploaded,
        "failed": failed,
        "message": "\n".join(lines),
    }


def sync_handoff_with_drive(remote_target: str = REMOTE_TARGET) -> dict:
    r"""
    Đồng bộ HANDOFF hai chiều giữa máy (D:\JARVIS_AI) và Google Drive, bản MỚI hơn thắng:
    1. Kéo từ Drive về máy với --update (không ghi đè nếu bản ở máy mới hơn).
    2. Đẩy từ máy lên Drive với --update (không ghi đè nếu bản trên Drive mới hơn).
    Xử lý cả HANDOFF.md lẫn HANDOFF.
    """
    rclone_exe = _find_rclone()
    candidates = ["HANDOFF.md", "HANDOFF"]
    synced_items = []
    errors = []

    for fname in candidates:
        local_path = os.path.join(BASE_DIR, fname)
        remote_path = f"{remote_target}/{fname}"
        try:
            existed_before = os.path.isfile(local_path)
            mtime_before = os.path.getmtime(local_path) if existed_before else None

            ok_pull, err_pull = _rclone_copyto(rclone_exe, remote_path, local_path, update=True)
            if ok_pull and os.path.isfile(local_path):
                changed = (not existed_before) or os.path.getmtime(local_path) != mtime_before
                if changed:
                    synced_items.append(f"{fname} (kéo từ Drive về máy)")
                    _log(f"OK PULL HANDOFF -> {remote_path} => {local_path}")
            elif not ok_pull:
                _log(f"SKIP PULL HANDOFF {fname}: {err_pull}")

            if os.path.isfile(local_path):
                ok_push, err_push = _rclone_copyto(rclone_exe, local_path, remote_path, update=True)
                if ok_push:
                    synced_items.append(f"{fname} (đẩy lên Drive)")
                    _log(f"OK PUSH HANDOFF -> {local_path} => {remote_path}")
                else:
                    errors.append(f"{fname} đẩy lỗi: {err_push}")
                    _log(f"FAIL PUSH HANDOFF -> {local_path}: {err_push}")
        except FileNotFoundError:
            msg = f"HANDOFF: Không tìm thấy rclone ('{rclone_exe}')."
            _log(msg)
            return {"ok": False, "synced": synced_items, "errors": [msg], "message": msg}
        except Exception as exc:
            errors.append(f"{fname} lỗi: {exc}")
            _log(f"ERROR HANDOFF {fname}: {exc}")

    if synced_items and not errors:
        msg = "HANDOFF: Đã cập nhật " + ", ".join(synced_items) + "."
        return {"ok": True, "synced": synced_items, "errors": [], "message": msg}
    if synced_items and errors:
        msg = "HANDOFF: Đã xử lý " + ", ".join(synced_items) + " | Lỗi: " + "; ".join(errors)
        return {"ok": False, "synced": synced_items, "errors": errors, "message": msg}
    if errors:
        msg = "HANDOFF: Lỗi đồng bộ — " + "; ".join(errors)
        return {"ok": False, "synced": [], "errors": errors, "message": msg}

    msg = "HANDOFF: Chưa thấy tệp HANDOFF.md hoặc HANDOFF ở máy lẫn trên Drive."
    return {"ok": True, "synced": [], "errors": [], "message": msg}


def run_full_update(remote_target: str = REMOTE_TARGET) -> dict:
    """Chạy đồng thời: đẩy toàn bộ file .py lên Drive và cập nhật HANDOFF với Drive."""
    push_res = push_py_files_to_drive(remote_target=remote_target)
    handoff_res = sync_handoff_with_drive(remote_target=remote_target)

    combined_msg = push_res["message"] + "\n" + handoff_res["message"]
    return {
        "ok": bool(push_res["ok"] and handoff_res["ok"]),
        "push": push_res,
        "handoff": handoff_res,
        "message": combined_msg,
    }


if __name__ == "__main__":
    result = run_full_update()
    print(result["message"])
    sys.exit(0 if result["ok"] else 1)
