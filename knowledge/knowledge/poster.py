

class FacebookGroupPoster:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs

    def run(self):
        main()
# === ADAPTER ===
from pathlib import Path
import random
import threading
import time
from playwright.sync_api import sync_playwright

class _AccountRestricted(Exception):
    pass

class FacebookGroupPoster:
    CHO_MARKERS = ["B\u00e1n g\u00ec \u0111\u00f3", "Xe c\u1ea7n b\u00e1n", "Lo\u1ea1i xe", "Nh\u1eadp gi\u00e1"]
    RESTRICT_MARKERS = [
        "b\u1ea1n t\u1ea1m th\u1eddi b\u1ecb h\u1ea1n ch\u1ebf",
        "t\u1ea1m th\u1eddi kh\u00f4ng th\u1ec3 s\u1eed d\u1ee5ng t\u00ednh n\u0103ng n\u00e0y",
        "temporarily restricted",
        "you're temporarily blocked",
        "action blocked",
    ]
    TRIGGERS = ["Write something...", "B\u1ea1n vi\u1ebft g\u00ec \u0111i...", "Create a public post", "T\u1ea1o b\u00e0i vi\u1ebft c\u00f4ng khai"]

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
        file_lock=None,
        **kwargs,
    ):
        self.name = name
        self.browser_exe = browser_exe
        self.profile_dir = Path(profile_dir) if profile_dir else Path(r"D:\JARVIS_AI\profiles\chrome")
        self.groups_file = Path(groups_file) if groups_file else Path(r"D:\JARVIS_AI\data\chrome\groups.txt")
        self.content_file = Path(content_file) if content_file else Path(r"D:\JARVIS_AI\data\noidung.txt")
        self.pic_dir = Path(pic_dir) if pic_dir else Path(r"D:\JARVIS_AI\data\pic")
        self.posted_file = Path(posted_file) if posted_file else Path(r"D:\JARVIS_AI\data\chrome\da_dang.txt")
        self.log_file = Path(log_file) if log_file else None
        self.delay_min = int(delay_min)
        self.delay_max = int(delay_max)
        self.max_images = int(max_images)
        self.file_lock = file_lock or threading.Lock()

    def _log(self, msg: str):
        line = f"[{self.name}] {msg}"
        print(line, flush=True)
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.file_lock:
                with self.log_file.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")

    def _remove_group(self, url: str):
        if not self.groups_file.exists():
            return
        with self.file_lock:
            lines = [ln.strip() for ln in self.groups_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
            remain = [ln for ln in lines if ln != url.strip()]
            self.groups_file.write_text(("\n".join(remain) + "\n") if remain else "", encoding="utf-8")

    def _mark_posted(self, url: str):
        self.posted_file.parent.mkdir(parents=True, exist_ok=True)
        with self.file_lock:
            existing = set(ln.strip() for ln in self.posted_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()) if self.posted_file.exists() else set()
            if url.strip() not in existing:
                with self.posted_file.open("a", encoding="utf-8") as f:
                    f.write(url.strip() + "\n")

    def _check_restricted(self, page):
        txt = page.locator("body").inner_text(timeout=2500).lower()
        for m in self.RESTRICT_MARKERS:
            if m.lower() in txt:
                raise _AccountRestricted(f"Thong bao han che: {m}")

    def _post_one(self, page, text: str, pics: list[Path]):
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

        post_btn = page.locator('[role="dialog"] [aria-label="\u0110\u0103ng"], [role="dialog"] [aria-label="Post"], [role="dialog"] div[role="button"]:has-text("\u0110\u0103ng"), [role="dialog"] div[role="button"]:has-text("Post")').last
        if post_btn.count() == 0:
            raise RuntimeError("Khong tim thay nut Dang")
        post_btn.click(force=True)
        time.sleep(3)
        self._check_restricted(page)

    def run(self):
        text = self.content_file.read_text(encoding="utf-8-sig").strip() if self.content_file.exists() else ""
        pics = sorted([p for p in self.pic_dir.iterdir() if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]) if self.pic_dir.exists() else []
        done_set = set(ln.strip() for ln in self.posted_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()) if self.posted_file.exists() else set()
        raw_urls = [ln.strip() for ln in self.groups_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()] if self.groups_file.exists() else []
        urls = [u for u in raw_urls if u not in done_set]
        if not urls and done_set:
            with self.file_lock:
                recycled = list(dict.fromkeys(
                    [ln.strip() for ln in self.posted_file.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
                ))
                self.groups_file.write_text(("\n".join(recycled) + "\n") if recycled else "", encoding="utf-8")
                self.posted_file.write_text("", encoding="utf-8")
            urls = recycled
            self._log(f"Da het nhom moi -> Tu dong xoay vong {len(urls)} nhom tu da_dang.txt ve groups.txt")

        self._log(f"So nhom can chay: {len(urls)} | Anh: {len(pics)} | Profile: {self.profile_dir}")
        if not urls:
            return

        pos_arg = "--window-position=960,0" if "COCCOC" in str(self.name).upper() else "--window-position=0,0"
        self.profile_dir.mkdir(parents=True, exist_ok=True)

        with sync_playwright() as p:
            launch_kwargs = {
                "user_data_dir": str(self.profile_dir),
                "headless": False,
                "no_viewport": True,
                "args": [pos_arg, "--no-sandbox", "--disable-blink-features=AutomationControlled"],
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
                            wait_s = random.randint(min(self.delay_min, self.delay_max), max(self.delay_min, self.delay_max))
                            self._log(f"Nghi {wait_s}s...")
                            time.sleep(wait_s)
                    except _AccountRestricted as ar:
                        self._log(f"DUNG KHAN CAP DO HAN CHE: {ar}")
                        break
                    except Exception as e:
                        self._log(f"Bo qua nhom (xoa link, doi 5s): {repr(e)}")
                        self._remove_group(url)
                        time.sleep(5)
            finally:
                ctx.close()
