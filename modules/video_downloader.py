import os
import yt_dlp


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


if __name__ == "__main__":
    mode = input("Chọn chế độ (1 = Video MP4, 2 = Tách nhạc MP3): ").strip()
    link = input("Dán link Facebook, TikTok hoặc YouTube vào đây: ").strip()
    res = download_video(link, audio_only=(mode == "2"))
    print(res["message"])