"""Đồng bộ thư mục tri thức (knowledge/) với Google Drive qua rclone.

Tri thức nằm riêng ở  <remote>/knowledge  để không lẫn với mã nguồn và HANDOFF
(do update_drive.py quản lý ở <remote>/code và <remote>).
"""
import os
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWLEDGE_DIR = os.path.join(BASE_DIR, "knowledge")

# Tên remote rclone bạn đã cấu hình (ví dụ: gdrive) và thư mục gốc trên Drive
DRIVE_ROOT = os.environ.get("CRAZYTOP_DRIVE_REMOTE", "gdrive:CrazyTop").rstrip("/")
KNOWLEDGE_REMOTE = os.environ.get("CRAZYTOP_KNOWLEDGE_REMOTE", f"{DRIVE_ROOT}/knowledge")


def _run_rclone(cmd: list[str]) -> bool:
    try:
        subprocess.run(cmd, check=True)
        return True
    except FileNotFoundError:
        print("[sync_drive] Lỗi: Chưa cài rclone hoặc chưa thêm rclone vào PATH.")
        print("Hướng dẫn nhanh: Tải rclone tại https://rclone.org/downloads/ và chạy 'rclone config' để nối Google Drive với tên 'gdrive'.")
    except subprocess.CalledProcessError as exc:
        print(f"[sync_drive] Lỗi khi chạy rclone: {exc}")
    return False


def sync_from_drive() -> bool:
    os.makedirs(KNOWLEDGE_DIR, exist_ok=True)
    # --update: không ghi đè tệp ở máy nếu tệp ở máy MỚI hơn bản trên Drive
    cmd = ["rclone", "copy", KNOWLEDGE_REMOTE, KNOWLEDGE_DIR, "--update", "--progress"]
    print(f"[sync_drive] Đang tải tri thức từ {KNOWLEDGE_REMOTE} -> {KNOWLEDGE_DIR}")
    ok = _run_rclone(cmd)
    if ok:
        print("[sync_drive] Đồng bộ từ Drive về máy thành công.")
    return ok


def sync_to_drive() -> bool:
    if not os.path.exists(KNOWLEDGE_DIR):
        print(f"[sync_drive] Không tìm thấy thư mục {KNOWLEDGE_DIR}")
        return False
    cmd = ["rclone", "copy", KNOWLEDGE_DIR, KNOWLEDGE_REMOTE, "--update", "--progress"]
    print(f"[sync_drive] Đang đẩy tri thức từ {KNOWLEDGE_DIR} -> {KNOWLEDGE_REMOTE}")
    ok = _run_rclone(cmd)
    if ok:
        print("[sync_drive] Đẩy tri thức lên Drive thành công.")
    return ok


if __name__ == "__main__":
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "pull"
    success = sync_to_drive() if mode == "push" else sync_from_drive()
    sys.exit(0 if success else 1)
