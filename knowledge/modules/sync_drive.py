import os
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KNOWLEDGE_DIR = os.path.join(BASE_DIR, "knowledge")

# Tên remote rclone bạn đã cấu hình (ví dụ: gdrive) và thư mục trên Drive
RCLONE_REMOTE = os.environ.get("CRAZYTOP_DRIVE_REMOTE", "gdrive:CrazyTop")


def sync_from_drive():
    os.makedirs(KNOWLEDGE_DIR, exist_ok=True)
    cmd = ["rclone", "copy", RCLONE_REMOTE, KNOWLEDGE_DIR, "--progress"]
    print(f"[sync_drive] Đang tải tri thức từ {RCLONE_REMOTE} -> {KNOWLEDGE_DIR}")
    try:
        subprocess.run(cmd, check=True)
        print("[sync_drive] Đồng bộ từ Drive về máy thành công.")
    except FileNotFoundError:
        print("[sync_drive] Lỗi: Chưa cài rclone hoặc chưa thêm rclone vào PATH.")
        print("Hướng dẫn nhanh: Tải rclone tại https://rclone.org/downloads/ và chạy 'rclone config' để nối Google Drive với tên 'gdrive'.")
    except subprocess.CalledProcessError as exc:
        print(f"[sync_drive] Lỗi khi chạy rclone: {exc}")


def sync_to_drive():
    if not os.path.exists(KNOWLEDGE_DIR):
        print(f"[sync_drive] Không tìm thấy thư mục {KNOWLEDGE_DIR}")
        return
    cmd = ["rclone", "copy", KNOWLEDGE_DIR, RCLONE_REMOTE, "--progress"]
    print(f"[sync_drive] Đang đẩy tri thức từ {KNOWLEDGE_DIR} -> {RCLONE_REMOTE}")
    try:
        subprocess.run(cmd, check=True)
        print("[sync_drive] Đẩy tri thức lên Drive thành công.")
    except FileNotFoundError:
        print("[sync_drive] Lỗi: Chưa cài rclone hoặc chưa thêm rclone vào PATH.")
    except subprocess.CalledProcessError as exc:
        print(f"[sync_drive] Lỗi khi chạy rclone: {exc}")


if __name__ == "__main__":
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else "pull"
    if mode == "push":
        sync_to_drive()
    else:
        sync_from_drive()
