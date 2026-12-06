# Lưu thành: D:\JARVIS_AI\modules\video_batch_agent.py
from __future__ import annotations

import os
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from modules.video_downloader import download_video

BASE_DIR = Path(r"D:\JARVIS_AI")
DOWNLOADS_DIR = BASE_DIR / "downloads"


def parse_video_inputs(source: str | list[str]) -> tuple[list[str], list[str]]:
    """
    Bước 1 & 3: Phân tích yêu cầu & Kiểm tra file/danh sách đầu vào.
    Trả về: (danh_sach_url_hop_le, danh_sach_loi_dau_vao)
    """
    urls: list[str] = []
    errors: list[str] = []

    if isinstance(source, str):
        p = Path(source.strip().strip('"'))
        if p.exists() and p.is_file():
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        else:
            lines = re.findall(r"https?://\S+", source)
            if not lines:
                errors.append(f"Không tìm thấy file hoặc URL hợp lệ: {source}")
                return [], errors
    else:
        lines = source

    url_pattern = re.compile(r"^https?://\S+$", re.IGNORECASE)
    seen = set()
    for raw in lines:
        u = raw.strip()
        if not u or u.startswith("#"):
            continue
        if not url_pattern.match(u):
            errors.append(f"URL không hợp lệ: {u}")
            continue
        if u not in seen:
            seen.add(u)
            urls.append(u)

    return urls, errors


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]', "_", name).strip()
    return cleaned[:100] or "video"


def _extract_mp3_ffmpeg(mp4_path: Path, mp3_path: Path) -> bool:
    """Tách MP3 từ file MP4 bằng ffmpeg."""
    cmd = [
        "ffmpeg", "-y", "-i", str(mp4_path),
        "-vn", "-acodec", "libmp3lame", "-q:a", "2",
        str(mp3_path),
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    return proc.returncode == 0


def _verify_file_exists(path: Path) -> bool:
    """Bước 7 (Verification): Kiểm tra file thực sự tồn tại và dung lượng > 0."""
    return path.exists() and path.is_file() and path.stat().st_size > 0


def run_video_batch(
    source: str | list[str],
    folder_name: str | None = None,
    extract_mp3: bool = True,
    max_retries: int = 2,
    progress_cb: Callable[[str], None] | None = None,
) -> dict:
    """
    Thực thi trọn vẹn 8 bước CrazyTop V2 cho danh sách video:
    1-3: Kiểm tra đầu vào -> 4: Chọn công cụ tải -> 5-6: Theo dõi & Retry -> 7: Verify file -> 8: Báo cáo.
    """
    urls, input_errors = parse_video_inputs(source)
    if not urls:
        return {
            "ok": False,
            "total": 0,
            "success": [],
            "failed": input_errors or ["Danh sách video trống."],
            "output_dir": "",
            "report": "❌ Không có URL hợp lệ để xử lý.\n" + "\n".join(input_errors),
        }

    today_str = datetime.now().strftime("%Y-%m-%d")
    target_dir = DOWNLOADS_DIR / (folder_name or f"batch_{today_str}")
    target_dir.mkdir(parents=True, exist_ok=True)

    success_items: list[dict] = []
    failed_items: list[dict] = []

    total = len(urls)
    for idx, url in enumerate(urls, start=1):
        if progress_cb:
            progress_cb(f"⏳ [{idx}/{total}] Đang xử lý: {url}")

        last_err = ""
        done = False

        # Bước 5 & 6: Theo dõi tiến độ & Thử lại khi lỗi
        for attempt in range(1, max_retries + 2):
            try:
                res = download_video(url, output_dir=str(target_dir), audio_only=False)
                if not res.get("ok") or not res.get("file_path"):
                    last_err = res.get("message", "Lỗi tải video không xác định")
                    time.sleep(2)
                    continue

                raw_mp4 = Path(res["file_path"])
                dated_stem = f"{today_str}_{idx:02d}_{_safe_filename(raw_mp4.stem)}"
                final_mp4 = target_dir / f"{dated_stem}.mp4"
                if raw_mp4 != final_mp4:
                    if final_mp4.exists():
                        final_mp4.unlink()
                    raw_mp4.rename(final_mp4)

                # Bước 7a: Verify file MP4
                if not _verify_file_exists(final_mp4):
                    last_err = "File MP4 không tồn tại hoặc dung lượng 0 byte sau khi tải."
                    continue

                final_mp3 = None
                if extract_mp3:
                    final_mp3 = target_dir / f"{dated_stem}.mp3"
                    if not _extract_mp3_ffmpeg(final_mp4, final_mp3) or not _verify_file_exists(final_mp3):
                        last_err = "Tách MP3 thất bại hoặc file MP3 không tồn tại."
                        continue

                success_items.append({
                    "url": url,
                    "mp4": str(final_mp4),
                    "mp3": str(final_mp3) if final_mp3 else None,
                    "attempts": attempt,
                })
                done = True
                break
            except Exception as exc:
                last_err = str(exc)
                time.sleep(2)

        if not done:
            failed_items.append({"url": url, "error": last_err})

    # Bước 8: Báo cáo kết quả và những video thất bại
    lines = [
        f"📊 **BÁO CÁO XỬ LÝ VIDEO ({today_str})**",
        f"- Thư mục lưu: `{target_dir}`",
        f"- Tổng số: {total} | ✅ Thành công: {len(success_items)} | ❌ Thất bại: {len(failed_items)}",
    ]
    if input_errors:
        lines.append(f"- Lỗi đầu vào bỏ qua: {len(input_errors)} dòng")
    if failed_items:
        lines.append("\n**Danh sách video thất bại:**")
        for f in failed_items:
            lines.append(f"• {f['url']} — Lỗi: {f['error']}")

    return {
        "ok": len(success_items) > 0,
        "total": total,
        "success": success_items,
        "failed": failed_items,
        "output_dir": str(target_dir),
        "report": "\n".join(lines),
    }