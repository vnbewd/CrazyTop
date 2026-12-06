import argparse
import os
import sys

try:
    import yt_dlp
except ImportError:  # cho phép import module để kiểm thử khi chưa cài yt-dlp
    yt_dlp = None


def download_video(url: str, output_dir: str = r"D:\JARVIS_AI\downloads", audio_only: bool = False) -> dict:
    os.makedirs(output_dir, exist_ok=True)

    if audio_only:
        ydl_opts = {
            'format': 'bestaudio/best',
            'outtmpl': os.path.join(output_dir, '%(title).50s [%(id)s].%(ext)s'),
            'noplaylist': True,
            'quiet': False,
            'postprocessors': [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': '192',
            }],
        }
        ext = ".mp3"
    else:
        ydl_opts = {
            'format': 'bestvideo*+bestaudio/best',
            'merge_output_format': 'mp4',
            'outtmpl': os.path.join(output_dir, '%(title).50s [%(id)s].%(ext)s'),
            'noplaylist': True,
            'quiet': False,
            'ignoreerrors': False,
        }
        ext = ".mp4"

    if yt_dlp is None:
        return {"ok": False, "file_path": None, "message": "Chưa cài yt-dlp. Chạy: pip install yt-dlp"}

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            filename = ydl.prepare_filename(info)
            base, _ = os.path.splitext(filename)
            final_path = f"{base}{ext}"
            label = "nhạc MP3" if audio_only else "video"
            return {
                "ok": True,
                "file_path": final_path,
                "message": f"Đã tải xong {label}: {final_path}"
            }
    except Exception as e:
        return {
            "ok": False,
            "file_path": None,
            "message": f"Lỗi khi tải: {str(e)}"
        }


def _cli() -> int:
    parser = argparse.ArgumentParser(description="Tải video MP4 hoặc tách nhạc MP3")
    parser.add_argument("--url", default="", help="Link video (bỏ trống để nhập tay)")
    parser.add_argument("--audio", action="store_true", help="Chỉ lấy nhạc MP3")
    parser.add_argument("--out", default=r"D:\JARVIS_AI\downloads", help="Thư mục lưu")
    args = parser.parse_args()

    if args.url:
        url, audio = args.url.strip(), args.audio
    else:
        mode = input("Chọn chế độ (1 = Video MP4, 2 = Tách nhạc MP3): ").strip()
        url = input("Dán link Facebook, TikTok hoặc YouTube vào đây: ").strip()
        audio = mode == "2"

    res = download_video(url, output_dir=args.out, audio_only=audio)
    print(res["message"])
    if res["ok"] and res["file_path"]:
        # Dòng đánh dấu để bot Telegram biết file nào cần gửi về
        print(f"RESULT_FILE={res['file_path']}")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(_cli())