import argparse
import json
import os
import random
import sys
import threading
import time
import traceback
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from dotenv import load_dotenv
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:  # để chạy được cả bằng `python modules/fb_poster.py`
    sys.path.insert(0, str(ROOT_DIR))
from modules.common import expand_keyword  # noqa: E402

try:
    from modules.post_verifier import record_post_verification
except Exception:  # thiếu module hoặc SQLite lỗi thì bỏ qua thống kê, không làm hỏng việc đăng

    def record_post_verification(group_url: str, status: str, detail: str = "") -> None:
        return None


def _safe_record(url: str, status: str, detail: str = "") -> None:
    try:
        record_post_verification(url, status, detail)
    except Exception:
        pass
LOGS_DIR = ROOT_DIR / "logs"
ERROR_LOG = LOGS_DIR / "error.log"

def write_error_log(context: str, exc: Exception) -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with ERROR_LOG.open("a", encoding="utf-8") as f:
        f.write(f"[{ts}] [{context}] {exc}\n{traceback.format_exc()}\n")


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    no_marks = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return no_marks.replace("đ", "d").replace("Đ", "D").lower()


def build_filter_terms(keyword: str) -> list[str]:
    """Từ khóa người dùng + bản bỏ dấu + các từ mở rộng trong keywords.json (nếu là từ khóa gốc)."""
    kw = (keyword or "").strip().lower()
    if not kw:
        return []
    terms = [kw]
    kw_no_acc = strip_accents(kw)
    if kw_no_acc and kw_no_acc not in terms:
        terms.append(kw_no_acc)
    for extra in expand_keyword(kw):
        if extra not in terms:
            terms.append(extra)
    return terms


class _AccountRestricted(Exception):
    pass


class _SkipGroup(Exception):
    """Nhóm không phù hợp (chắc chắn, lâu dài): được phép xóa khỏi danh sách."""


MAX_FAILS_BEFORE_REMOVE = 3


class FacebookGroupPoster:
    CHO_MARKERS = ["Bán gì đó", "Xe cần bán", "Loại xe", "Nhập giá"]
    PENDING_REVIEW_MARKERS = [
        "bài viết của bạn đang chờ phê duyệt",
        "đang chờ quản trị viên phê duyệt",
        "bài viết đang chờ kiểm duyệt",
        "pending approval",
        "awaiting admin approval",
        "your post is pending",
    ]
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
        delay_min=90,
        delay_max=240,
        max_images=5,
        limit=None,
        content_override=None,
        file_lock=None,
        keyword="",
        explicit_groups=False,
        shard=None,
        max_posts_per_day=0,
        allow_recycle=False,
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
        self.keyword = (keyword or "").strip()
        self.filter_terms = build_filter_terms(self.keyword)
        # explicit_groups: người dùng chỉ định rõ file nhóm -> không được tự đổi sang merged_groups.txt
        self.explicit_groups = bool(explicit_groups)
        # shard=(i, n): chỉ xử lý các nhóm ở vị trí i, i+n, ... để hai trình duyệt không đăng trùng nhóm
        self.shard = shard
        self.max_posts_per_day = int(max_posts_per_day or 0)
        self.allow_recycle = bool(allow_recycle)
        self.state_file = ROOT_DIR / "data" / "fb_state.json"

    # ----- trạng thái bền: đếm bài theo ngày + đếm lỗi theo nhóm -----
    def _load_state(self) -> dict:
        try:
            return json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def _save_state(self, state: dict) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    def _posted_today(self) -> int:
        with self.file_lock:
            state = self._load_state()
        return int(state.get("daily", {}).get(datetime.now().strftime("%Y-%m-%d"), {}).get(str(self.name), 0))

    def _inc_posted_today(self) -> None:
        today = datetime.now().strftime("%Y-%m-%d")
        keep_from = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
        with self.file_lock:
            state = self._load_state()
            daily = {d: v for d, v in state.get("daily", {}).items() if d >= keep_from}
            day = daily.setdefault(today, {})
            day[str(self.name)] = int(day.get(str(self.name), 0)) + 1
            state["daily"] = daily
            self._save_state(state)

    def _bump_fail(self, url: str) -> int:
        with self.file_lock:
            state = self._load_state()
            fails = state.setdefault("fails", {})
            fails[url] = int(fails.get(url, 0)) + 1
            self._save_state(state)
            return fails[url]

    def _clear_fail(self, url: str) -> None:
        with self.file_lock:
            state = self._load_state()
            if state.get("fails", {}).pop(url, None) is not None:
                self._save_state(state)

    def _log(self, msg: str) -> None:
        line = f"[{self.name}] {msg}"
        print(line, flush=True)
        if self.log_file:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.file_lock:
                with self.log_file.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")

    def _resolve_groups_source(self) -> Path:
        if self.explicit_groups:
            return self.groups_file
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

    def _is_relevant_group(self, page, url: str) -> bool:
        if not self.filter_terms:
            return True
        raw_u = url.lower()
        norm_u = strip_accents(raw_u)
        if any(t in raw_u or strip_accents(t) in norm_u for t in self.filter_terms):
            return True
        try:
            header_txt = page.locator("h1, [role='main']").first.inner_text(timeout=2500)[:1200].lower()
        except Exception:
            header_txt = ""
        norm_h = strip_accents(header_txt)
        return any(t in header_txt or strip_accents(t) in norm_h for t in self.filter_terms)

    def _find_post_button(self, page):
        dialog = page.locator('[role="dialog"]').last
        scope = dialog if dialog.count() > 0 else page.locator("body")

        candidates = [
            scope.locator('[aria-label="Đăng"][aria-disabled="false"]'),
            scope.locator('[aria-label="Post"][aria-disabled="false"]'),
            scope.locator('[aria-label="Đăng"]'),
            scope.locator('[aria-label="Post"]'),
            scope.locator('div[role="button"]:has-text("Đăng")'),
            scope.locator('div[role="button"]:has-text("Post")'),
        ]

        for loc in candidates:
            cnt = loc.count()
            for i in range(cnt - 1, -1, -1):
                btn = loc.nth(i)
                try:
                    if not btn.is_visible():
                        continue
                    aria_disabled = (btn.get_attribute("aria-disabled") or "").lower()
                    disabled_attr = btn.get_attribute("disabled")
                    if aria_disabled == "true" or disabled_attr is not None:
                        continue
                    label_text = ((btn.get_attribute("aria-label") or "") + " " + (btn.inner_text(timeout=1000) or "")).strip().lower()
                    if any(bad in label_text for bad in ["đăng nhập", "log in", "đăng ký", "sign up", "đăng xuất", "log out"]):
                        continue
                    return btn
                except Exception:
                    continue
        return None

    def _post_one(self, page, text: str, pics: list[Path], url: str) -> str:
        self._check_restricted(page)
        if not self._is_relevant_group(page, url):
            raise _SkipGroup(f"Bo qua nhom khong khop tu khoa '{self.keyword}'")

        body_txt = page.locator("body").inner_text(timeout=2500)
        if any(m in body_txt for m in self.CHO_MARKERS):
            raise _SkipGroup("Bo qua nhom Cho / Ban gi do")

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
            raise _SkipGroup("Mo ra form Cho / Ban gi do")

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

        post_btn = None
        for _ in range(4):
            post_btn = self._find_post_button(page)
            if post_btn is not None:
                break
            time.sleep(1.0)

        if post_btn is None:
            raise RuntimeError("Khong tim thay nut Dang kha dung (co the nhom cho kiem duyet hoac nut dang bi khoa)")

        try:
            post_btn.scroll_into_view_if_needed(timeout=3000)
        except Exception:
            pass
        post_btn.click(force=True)
        time.sleep(3.5)
        self._check_restricted(page)

        post_body = page.locator("body").inner_text(timeout=2500).lower()
        if any(m in post_body for m in self.PENDING_REVIEW_MARKERS):
            return "CHO_DUYET"
        return "DANG_THANH_CONG"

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

            if not urls and done_set and not self.allow_recycle:
                self._log(
                    "Da het nhom moi. Tu dong xoay vong dang TAT (ALLOW_RECYCLE=0) "
                    "de tranh dang lap lai vao cung nhom. Hay them nhom moi."
                )
            if not urls and done_set and self.allow_recycle:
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

            if self.shard:
                idx_s, n_s = self.shard
                urls = urls[idx_s::n_s]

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
                        if self.max_posts_per_day and self._posted_today() >= self.max_posts_per_day:
                            self._log(
                                f"Da dat tran {self.max_posts_per_day} bai/ngay (MAX_POSTS_PER_DAY). "
                                "Dung de bao ve tai khoan, mai se tiep tuc."
                            )
                            break
                        self._log(f"[{idx}/{len(urls)}] {url}")
                        try:
                            page.goto(url, wait_until="domcontentloaded")
                            time.sleep(4)
                            status = self._post_one(page, text, pics, url)
                            self._mark_posted(url)
                            self._remove_group(url)
                            self._clear_fail(url)
                            self._inc_posted_today()
                            _safe_record(url, "pending" if status == "CHO_DUYET" else "success", status)
                            if status == "CHO_DUYET":
                                self._log("Da gui bai (nhom cho kiem duyet) va luu xong.")
                            else:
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
                        except _SkipGroup as sg:
                            self._log(f"Bo qua nhom va xoa khoi danh sach: {sg}")
                            self._remove_group(url)
                            time.sleep(5)
                        except Exception as e:
                            write_error_log(f"{self.name} - {url}", e)
                            _safe_record(url, "failed", repr(e))
                            fails = self._bump_fail(url)
                            if fails >= MAX_FAILS_BEFORE_REMOVE:
                                self._log(f"Loi lan {fails}/{MAX_FAILS_BEFORE_REMOVE}, xoa nhom khoi danh sach: {repr(e)}")
                                self._remove_group(url)
                                self._clear_fail(url)
                            else:
                                self._log(f"Loi tam thoi lan {fails}/{MAX_FAILS_BEFORE_REMOVE}, GIU nhom de thu lai: {repr(e)}")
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
    keyword: str = "",
    groups_file: str | None = None,
    shard: tuple[int, int] | None = None,
) -> FacebookGroupPoster:
    data_dir = root / "data"
    profiles_dir = root / "profiles"
    logs_dir = root / "logs"

    delay_min = int(os.getenv("DELAY_MIN", "90"))
    delay_max = int(os.getenv("DELAY_MAX", "240"))
    max_images = int(os.getenv("MAX_IMAGES", "5"))
    max_posts_per_day = int(os.getenv("MAX_POSTS_PER_DAY", "15"))
    allow_recycle = os.getenv("ALLOW_RECYCLE", "0").strip() == "1"
    extra = dict(
        explicit_groups=bool(groups_file),
        shard=shard,
        max_posts_per_day=max_posts_per_day,
        allow_recycle=allow_recycle,
    )

    if target == "chrome":
        return FacebookGroupPoster(
            name="CHROME",
            browser_exe=os.getenv(
                "CHROME_PATH", r"C:\Program Files\Google\Chrome\Application\chrome.exe"
            ),
            profile_dir=str(profiles_dir / "chrome"),
            groups_file=groups_file or str(data_dir / "chrome" / "groups.txt"),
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
            keyword=keyword,
            **extra,
        )

    if target == "coccoc":
        return FacebookGroupPoster(
            name="COCCOC",
            browser_exe=os.getenv(
                "COCCOC_PATH", r"C:\Program Files\CocCoc\Browser\Application\browser.exe"
            ),
            profile_dir=str(profiles_dir / "coccoc"),
            groups_file=groups_file or str(data_dir / "coccoc" / "groups.txt"),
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
            keyword=keyword,
            **extra,
        )

    raise ValueError(f"Trình duyệt không hợp lệ: {target}")


def has_shared_source(root: Path) -> bool:
    """True nếu có merged_groups.txt không rỗng (nguồn nhóm dùng chung cho cả hai trình duyệt)."""
    merged = Path(root) / "merged_groups.txt"
    try:
        return merged.exists() and any(
            ln.strip() for ln in merged.read_text(encoding="utf-8-sig").splitlines()
        )
    except OSError:
        return False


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
    parser.add_argument(
        "--keyword",
        type=str,
        default="",
        help="Từ khóa lọc nhóm trước khi đăng (vd: ăn vặt, bđs; để trống nếu không ép lọc)",
    )
    parser.add_argument(
        "--groups-file",
        type=str,
        default=None,
        help="File danh sách nhóm riêng (ưu tiên hơn merged_groups.txt và groups.txt)",
    )
    args = parser.parse_args()

    load_dotenv(ROOT_DIR / ".env")
    shared_lock = threading.Lock()

    targets = ["chrome", "coccoc"] if args.browser == "both" else [args.browser]
    # Chỉ chia chẵn/lẻ khi hai trình duyệt dùng CHUNG một nguồn (merged_groups.txt).
    # Nếu mỗi trình duyệt có danh sách tay riêng (data/<tên>/groups.txt) thì giữ nguyên, không chia.
    split = len(targets) > 1 and not args.groups_file and has_shared_source(ROOT_DIR)
    posters = [
        build_poster(
            t,
            ROOT_DIR,
            shared_lock,
            limit=args.limit,
            content_override=args.content,
            keyword=args.keyword,
            groups_file=args.groups_file,
            shard=(i, len(targets)) if split else None,
        )
        for i, t in enumerate(targets)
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
