import argparse
import os
import random
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
LOGS_DIR = ROOT_DIR / "logs"
ERROR_LOG = LOGS_DIR / "error.log"


def write_error_log(context: str, exc: Exception) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with ERROR_LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{ts}] [{context}] {exc}\n{traceback.format_exc()}\n")


class _AccountRestricted(Exception):
    pass


class FacebookGroupPoster:
    CHO_MARKERS = ["Bán gì đó", "Xe cần bán", "Loại xe", "Nhập giá"]
    RESTRICT_MARKERS = [
        "bạn tạm thời bị hạn chế",
        "tạm thời không thể sử dụng tính năng này",
        "temporarily restricted",
        "you're temporarily blocked",
        "action blocked",
    ]
    TRIGGERS = [
        "Write something...",
        "Bạn viết gì đi...",
        "Create a public post",
        "Tạo bài viết công khai",
    ]

    def __init__(
        self,
        name="BROWSER",
        browser_exe=None,
        profile_dir=None,
        groups_file=None,
        content_file=None,
        pic_dir=None,
        posted_file=None,
        log_file=None,
        delay_min=30,
        delay_max=60,
        max_images=5,
        limit=None,
        content_override=None,
        file_lock=None,
        **kwargs,
    ):
        self.name = name
        self.browser_exe = browser_exe
        self.profile_dir = Path(profile_dir) if profile_dir else (ROOT_DIR / "profiles" / "chrome")
        self.groups_file = Path(groups_file) if groups_file else (ROOT_DIR / "data" / "chrome" / "groups.txt")
        self.content_file = Path(content_file) if content_file else (ROOT_DIR / "data" / "noidung.txt")
        self.pic_dir = Path(pic_dir) if pic_dir else (ROOT_DIR / "data" / "pic")
        self.posted_file = Path(posted_file) if posted_file else (ROOT_DIR / "data" / "chrome" / "da_dang.txt")
        self.log_file = Path(log_file) if log_file else (LOGS_DIR / f"{str(name).lower()}.log")
        self.delay_min = int(delay_min)
        self.delay_max = int(delay_max)
        self.max_images = int(max_images)
        self.limit = int(limit) if limit is not None and int(limit) > 0 else None
        self.content_override = content_override
        self.file_lock = file_lock or threading.Lock()

    def _log(self, msg: str) -> None:
        line = f"[{self.name}] {msg}"
        print(line, flush=True)
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.file_lock:
                with self.log_file.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")

    def _resolve_groups_source(self) -> Path:
        merged_path = ROOT_DIR / "merged_groups.txt"
        if merged_path.exists():
            lines = [ln.strip() for ln in merged_path.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
            if lines:
                return merged_path
        return self.groups_file

    def _remove_group(self, url: str) -> None:
        source_file = self._resolve_groups_source()
        if not source_file.exists():
            return
        with self.file_lock:
            lines = [ln.strip() for ln in source_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
            remain = [ln for ln in lines if ln != url.strip()]
            source_file.write_text(("\n".join(remain) + "\n") if remain else "", encoding="utf-8")

    def _mark_posted(self, url: str) -> None:
        self.posted_file.parent.mkdir(parents=True, exist_ok=True)
        with self.file_lock:
            existing = (
                set(ln.strip() for ln in self.posted_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip())
                if self.posted_file.exists()
                else set()
            )
            if url.strip() not in existing:
                with self.posted_file.open("a", encoding="utf-8") as f:
                    f.write(url.strip() + "\n")

    def _check_restricted(self, page) -> None:
        txt = page.locator("body").inner_text(timeout=2500).lower()
        for m in self.RESTRICT_MARKERS:
            if m.lower() in txt:
                raise _AccountRestricted(f"Thong bao han che: {m}")

    def _post_one(self, page, text: str, pics: list[Path]) -> None:
        self._check_restricted(page)
        body_txt = page.locator("body").inner_text(timeout=2500)
        if any(m in body_txt for m in self.CHO_MARKERS):
            raise RuntimeError("Bo qua nhom Cho / Ban gi do")

        clicked = False
        for t in self.TRIGGERS:
            loc = page.get_by_text(t, exact=False).first
            if loc.count() > 0 and loc.is_visible():
                loc.click(force=True)
                clicked = True
                break
        if not clicked:
            page.locator('[role="dialog"] [contenteditable="true"], [contenteditable="true"]').first.click(force=True)

        time.sleep(2.5)
        self._check_restricted(page)
        body_after = page.locator("body").inner_text(timeout=2500)
        if any(m in body_after for m in self.CHO_MARKERS):
            raise RuntimeError("Mo ra form Cho / Ban gi do")

        editor = page.locator('[role="dialog"] [contenteditable="true"]').last
        if editor.count() == 0:
            raise RuntimeError("Khong tim thay o nhap trong [role=dialog]")

        if text:
            editor.click()
            page.keyboard.insert_text(text)
            time.sleep(1.5)

        if pics:
            file_inputs = page.locator('[role="dialog"] input[type="file"]')
            if file_inputs.count() > 0:
                file_inputs.first.set_input_files([str(p) for p in pics[: self.max_images]])
                time.sleep(3)

        post_btn = page.locator(
            '[role="dialog"] [aria-label="Đăng"], '
            '[role="dialog"] [aria-label="Post"], '
            '[role="dialog"] div[role="button"]:has-text("Đăng"), '
            '[role="dialog"] div[role="button"]:has-text("Post")'
        ).last
        if post_btn.count() == 0:
            raise RuntimeError("Khong tim thay nut Dang (co the nhom cho kiem duyet hoac an nut)")
        post_btn.click(force=True)
        time.sleep(3)
        self._check_restricted(page)

    def run(self) -> None:
        try:
            if self.content_override is not None and str(self.content_override).strip():
                text = str(self.content_override).strip()
            elif self.content_file.exists():
                text = self.content_file.read_text(encoding="utf-8-sig").strip()
            else:
                text = ""

            pics = (
                sorted(
                    [
                        p
                        for p in self.pic_dir.iterdir()
                        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
                    ]
                )
                if self.pic_dir.exists()
                else []
            )

            source_file = self._resolve_groups_source()
            done_set = (
                set(ln.strip() for ln in self.posted_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip())
                if self.posted_file.exists()
                else set()
            )
            raw_urls = (
                [ln.strip() for ln in source_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
                if source_file.exists()
                else []
            )
            urls = [u for u in raw_urls if u not in done_set]

            if not urls and done_set:
                with self.file_lock:
                    recycled = list(
                        dict.fromkeys(
                            [ln.strip() for ln in self.posted_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
                        )
                    )
                    source_file.write_text(("\n".join(recycled) + "\n") if recycled else "", encoding="utf-8")
                    self.posted_file.write_text("", encoding="utf-8")
                urls = recycled
                self._log(f"Da het nhom moi -> Tu dong xoay vong {len(urls)} nhom tu da_dang.txt ve {source_file.name}")

            if self.limit is not None:
                urls = urls[: self.limit]

            self._log(
                f"ROOT_DIR={ROOT_DIR} | Nguon nhom={source_file} | "
                f"So nhom can chay={len(urls)} | Anh={len(pics)} | Profile={self.profile_dir}"
            )
            if not urls:
                return

            pos_arg = "--window-position=960,0" if "COCCOC" in str(self.name).upper() else "--window-position=0,0"
            size_arg = "--window-size=960,1040"
            self.profile_dir.mkdir(parents=True, exist_ok=True)

            with sync_playwright() as p:
                launch_kwargs = {
                    "user_data_dir": str(self.profile_dir),
                    "headless": False,
                    "no_viewport": True,
                    "args": [pos_arg, size_arg, "--no-sandbox", "--disable-blink-features=AutomationControlled"],
                }
                if self.browser_exe and Path(self.browser_exe).exists():
                    launch_kwargs["executable_path"] = str(self.browser_exe)
                elif "CHROME" in str(self.name).upper():
                    launch_kwargs["channel"] = "chrome"

                ctx = p.chromium.launch_persistent_context(**launch_kwargs)
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.set_default_timeout(45000)

                try:
                    for idx, url in enumerate(urls, 1):
                        self._log(f"[{idx}/{len(urls)}] {url}")
                        try:
                            page.goto(url, wait_until="domcontentloaded")
                            time.sleep(4)
                            self._post_one(page, text, pics)
                            self._mark_posted(url)
                            self._remove_group(url)
                            self._log("Da dang va luu xong.")
                            if idx < len(urls):
                                wait_s = random.randint(
                                    min(self.delay_min, self.delay_max),
                                    max(self.delay_min, self.delay_max),
                                )
                                self._log(f"Nghi {wait_s}s...")
                                time.sleep(wait_s)
                        except _AccountRestricted as ar:
                            self._log(f"DUNG KHAN CAP DO HAN CHE: {ar}")
                            break
                        except Exception as e:
                            write_error_log(f"{self.name} - {url}", e)
                            self._log(f"Bo qua nhom (xoa link, doi 5s): {repr(e)}")
                            self._remove_group(url)
                            time.sleep(5)
                finally:
                    ctx.close()
        except Exception as e:
            write_error_log(f"{self.name}.run", e)
            self._log(f"Loi nghiem trong trong run(), da ghi vao logs/error.log: {e}")


def build_poster(
    target: str,
    root: Path,
    shared_lock: threading.Lock,
    limit: int | None = None,
    content_override: str | None = None,
) -> FacebookGroupPoster:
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
            limit=limit,
            content_override=content_override,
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
            limit=limit,
            content_override=content_override,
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
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Giới hạn số nhóm cần đăng trong lượt này",
    )
    parser.add_argument(
        "--content",
        type=str,
        default=None,
        help="Nội dung bài đăng truyền trực tiếp (nếu không truyền sẽ đọc từ file noidung.txt)",
    )
    args = parser.parse_args()

    load_dotenv(ROOT_DIR / ".env")
    shared_lock = threading.Lock()

    targets = ["chrome", "coccoc"] if args.browser == "both" else [args.browser]
    posters = [
        build_poster(t, ROOT_DIR, shared_lock, limit=args.limit, content_override=args.content)
        for t in targets
    ]

    if len(posters) == 1:
        posters[0].run()
    else:
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(p.run) for p in posters]
            for fut in futures:
                fut.result()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        write_error_log("fb_poster_main", e)
        print(f"[fb_poster] Đã ghi lỗi vào {ERROR_LOG}: {e}")
