import argparse
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dotenv import load_dotenv
from poster import FacebookGroupPoster


def build_poster(target: str, root: Path, shared_lock: threading.Lock) -> FacebookGroupPoster:
    data_dir = root / "data"
    profiles_dir = root / "profiles"
    logs_dir = root / "logs"

    delay_min = int(os.getenv("DELAY_MIN", "20"))
    delay_max = int(os.getenv("DELAY_MAX", "45"))
    max_images = int(os.getenv("MAX_IMAGES", "5"))

    if target == "chrome":
        return FacebookGroupPoster(
            name="CHROME",
            browser_exe=os.getenv(
                "CHROME_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe"
            ),
            profile_dir=str(profiles_dir / "chrome"),
            groups_file=str(data_dir / "chrome" / "groups.txt"),
            content_file=str(data_dir / "chrome" / "noidung.txt"),
            pic_dir=str(data_dir / "chrome" / "pic"),
            posted_file=str(data_dir / "chrome" / "da_dang.txt"),
            log_file=str(logs_dir / "chrome.log"),
            delay_min=delay_min,
            delay_max=delay_max,
            max_images=max_images,
            file_lock=shared_lock,
        )

    if target == "coccoc":
        return FacebookGroupPoster(
            name="COCCOC",
            browser_exe=os.getenv(
                "COCCOC_PATH", r"C:\Program Files\CocCoc\Browser\Application\browser.exe"
            ),
            profile_dir=str(profiles_dir / "coccoc"),
            groups_file=str(data_dir / "coccoc" / "groups.txt"),
            content_file=str(data_dir / "coccoc" / "noidung.txt"),
            pic_dir=str(data_dir / "coccoc" / "pic"),
            posted_file=str(data_dir / "coccoc" / "da_dang.txt"),
            log_file=str(logs_dir / "coccoc.log"),
            delay_min=delay_min,
            delay_max=delay_max,
            max_images=max_images,
            file_lock=shared_lock,
        )

    raise ValueError(f"Trình duyệt không hợp lệ: {target}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy tool đăng bài nhóm Facebook")
    parser.add_argument(
        "--browser",
        choices=["chrome", "coccoc", "both"],
        default="both",
        help="Chọn trình duyệt chạy: chrome | coccoc | both (mặc định: both)",
    )
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    load_dotenv(root / ".env")
    shared_lock = threading.Lock()

    targets = ["chrome", "coccoc"] if args.browser == "both" else [args.browser]
    posters = [build_poster(t, root, shared_lock) for t in targets]

    if len(posters) == 1:
        posters[0].run()
    else:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(p.run) for p in posters]
            for fut in futures:
                fut.result()


if __name__ == "__main__":
    main()
