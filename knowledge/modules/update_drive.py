# Lưu file này thành: D:\JARVIS_AI\modules\update_drive.py
import os
import subprocess
import sys
from datetime import datetime


BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REMOTE_TARGET = os.environ.get("CRAZYTOP_DRIVE_REMOTE", "gdrive:CrazyTop")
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
    """Thu thập toàn bộ file .py trong thư mục gốc và các thư mục con của dự án."""
    excluded_dirs = {"venv", ".venv", "__pycache__", ".git", "node_modules", "downloads", "pic", "profiles"}
    py_files = []

    for current_root, dirs, files in os.walk(root_dir):
        dirs[:] = [d for d in dirs if d not in excluded_dirs and not d.startswith(".")]
        for fname in sorted(files):
            if fname.lower().endswith(".py"):
                full_path = os.path.join(current_root, fname)
                py_files.append(full_path)

    return py_files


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
        cmd = [rclone_exe, "copyto", src_path, f"{remote_target}/{rel_path}", "--progress"]
        try:
            proc = subprocess.run(
                cmd,
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            if proc.returncode == 0:
                uploaded.append(rel_path)
                _log(f"OK -> {remote_target}/{rel_path}")
            else:
                err_txt = (proc.stderr or proc.stdout or "").strip()
                failed.append({"file": rel_path, "error": err_txt or f"exit code {proc.returncode}"})
                _log(f"FAIL -> {rel_path}: {err_txt}")
        except FileNotFoundError:
            msg = f"Không tìm thấy rclone ('{rclone_exe}'). Hãy kiểm tra cài đặt rclone hoặc biến RCLONE_EXE."
            _log(msg)
            return {"ok": False, "uploaded": uploaded, "failed": failed, "message": msg}
        except Exception as exc:
            failed.append({"file": rel_path, "error": str(exc)})
            _log(f"ERROR -> {rel_path}: {exc}")

    lines = [f"Đã đẩy {len(uploaded)}/{len(py_files)} file .py lên {remote_target}:"]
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


def pull_handoff_from_drive(remote_target: str = REMOTE_TARGET) -> dict:
    """Kéo tệp HANDOFF từ Google Drive về D:\JARVIS_AI\HANDOFF."""
    rclone_exe = _find_rclone()
    local_handoff = os.path.join(BASE_DIR, "HANDOFF")
    remote_handoff = f"{remote_target}/HANDOFF"

    cmd = [rclone_exe, "copyto", remote_handoff, local_handoff, "--progress"]
    try:
        proc = subprocess.run(
            cmd,
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if proc.returncode == 0 and os.path.exists(local_handoff):
            msg = f"HANDOFF: Đã kéo từ {remote_handoff} về {local_handoff}."
            _log(f"OK PULL -> {remote_handoff} => {local_handoff}")
            return {"ok": True, "path": local_handoff, "message": msg}

        err_txt = (proc.stderr or proc.stdout or "Không tìm thấy tệp HANDOFF trên Drive hoặc lỗi rclone").strip()
        msg = f"HANDOFF: Chưa kéo được từ {remote_handoff} ({err_txt})."
        _log(f"FAIL PULL -> {remote_handoff}: {err_txt}")
        return {"ok": False, "path": local_handoff, "message": msg}
    except FileNotFoundError:
        msg = f"HANDOFF: Không tìm thấy rclone ('{rclone_exe}')."
        _log(msg)
        return {"ok": False, "path": local_handoff, "message": msg}
    except Exception as exc:
        msg = f"HANDOFF: Lỗi khi kéo về {local_handoff}: {exc}"
        _log(f"ERROR PULL -> {local_handoff}: {exc}")
        return {"ok": False, "path": local_handoff, "message": msg}


def run_full_update(remote_target: str = REMOTE_TARGET) -> dict:
    """Chạy đồng thời: đẩy toàn bộ file .py lên Drive và kéo HANDOFF từ Drive về D:\JARVIS_AI."""
    push_res = push_py_files_to_drive(remote_target=remote_target)
    handoff_res = pull_handoff_from_drive(remote_target=remote_target)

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
