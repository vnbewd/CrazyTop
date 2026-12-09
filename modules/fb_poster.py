import argparse
import ctypes
import glob
import os
import random
import time
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(BASE_DIR, "data")
PIC_DIR = os.path.join(BASE_DIR, "pic")

# Cau hinh an toàn tai khoan (co the doi truc tiep o day hoac truyen qua tham so CLI)
DEFAULT_MIN_DELAY = 35        # Giay nghi toi thieu giua 2 bai
DEFAULT_MAX_DELAY = 75        # Giay nghi toi da giua 2 bai
DEFAULT_BATCH_SIZE = 10       # So bai dang truoc khi nghi dai
DEFAULT_BATCH_REST = 900      # Giay nghi dai (900s = 15 phut)


def log(msg):
    print(msg, flush=True)


def get_work_area():
    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    try:
        user32 = ctypes.windll.user32
        user32.SetProcessDPIAware()
        rect = RECT()
        if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            w = int(rect.right - rect.left)
            h = int(rect.bottom - rect.top)
            if w >= 640 and h >= 480:
                return int(rect.left), int(rect.top), w, h
    except Exception:
        pass

    try:
        user32 = ctypes.windll.user32
        w = int(user32.GetSystemMetrics(0))
        h = int(user32.GetSystemMetrics(1))
        if w >= 640 and h >= 480:
            return 0, 0, w, max(600, h - 40)
    except Exception:
        pass

    return 0, 0, 1920, 1040


def compute_window_rect(browser_type: str, split_mode: str):
    wx, wy, ww, wh = get_work_area()
    half_w = ww // 2

    if split_mode == "half-left":
        return wx, wy, half_w, wh
    elif split_mode == "half-right":
        return wx + half_w, wy, ww - half_w, wh
    elif split_mode == "auto":
        if browser_type == "chrome":
            return wx, wy, half_w, wh
        else:
            return wx + half_w, wy, ww - half_w, wh
    return None


def build_split_args(browser_type: str, split_mode: str):
    rect = compute_window_rect(browser_type, split_mode)
    if not rect:
        return []
    x, y, w, h = rect
    return [f"--window-position={x},{y}", f"--window-size={w},{h}"]


def apply_window_bounds(context, page, browser_type: str, split_mode: str):
    rect = compute_window_rect(browser_type, split_mode)
    if not rect:
        return
    x, y, w, h = rect
    try:
        cdp = context.new_cdp_session(page)
        info = cdp.send("Browser.getWindowForTarget")
        window_id = info.get("windowId")
        if window_id is not None:
            cdp.send(
                "Browser.setWindowBounds",
                {
                    "windowId": window_id,
                    "bounds": {
                        "left": x,
                        "top": y,
                        "width": w,
                        "height": h,
                        "windowState": "normal",
                    },
                },
            )
    except Exception:
        pass


def load_lines(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def save_lines(path, lines):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        for item in lines:
            clean = (item or "").strip()
            if clean:
                f.write(clean + "\n")
    os.replace(tmp_path, path)


def append_line_unique(path, text):
    clean = (text or "").strip()
    if not clean:
        return
    existing = load_lines(path)
    if clean in existing:
        return
    existing.append(clean)
    save_lines(path, existing)


def remove_group_from_file(groups_file, target_url):
    clean_target = (target_url or "").strip()
    if not clean_target or not os.path.exists(groups_file):
        return False
    lines = load_lines(groups_file)
    new_lines = [ln for ln in lines if ln != clean_target]
    if len(new_lines) == len(lines):
        return False
    save_lines(groups_file, new_lines)
    return True


def find_existing_file(candidates):
    for p in candidates:
        if os.path.exists(p) and os.path.isfile(p):
            return p
    for base in candidates:
        matches = glob.glob(base + ".*")
        for m in matches:
            if os.path.isfile(m):
                return m
    return None


def collect_imgs_in_dir(d):
    exts = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
    if not d or not os.path.exists(d) or not os.path.isdir(d):
        return []
    return [
        os.path.abspath(os.path.join(d, fn))
        for fn in sorted(os.listdir(d))
        if os.path.isfile(os.path.join(d, fn)) and fn.lower().endswith(exts)
    ]


def get_images(browser_type: str, max_count=3):
    img_dirs = [
        os.path.join(PIC_DIR, browser_type),
        os.path.join(DATA_DIR, browser_type, "pic"),
        PIC_DIR,
        os.path.join(DATA_DIR, "pic"),
    ]
    for d in img_dirs:
        imgs = collect_imgs_in_dir(d)
        if imgs:
            return imgs[:max_count], d
    return [], PIC_DIR


def resolve_groups_file(browser_type: str) -> str:
    candidates = [
        os.path.join(DATA_DIR, browser_type, "groups.txt"),
        os.path.join(DATA_DIR, browser_type, "groups"),
        os.path.join(DATA_DIR, f"groups_{browser_type}.txt"),
        os.path.join(DATA_DIR, browser_type, "clean_groups.txt"),
        os.path.join(DATA_DIR, browser_type, "clean_groups"),
        os.path.join(DATA_DIR, f"clean_{browser_type}.txt"),
        os.path.join(DATA_DIR, "shared", "clean_groups.txt"),
        os.path.join(DATA_DIR, "shared", "groups.txt"),
        os.path.join(DATA_DIR, "groups.txt"),
        os.path.join(DATA_DIR, "groups"),
    ]
    for p in candidates:
        found = find_existing_file([p])
        if found and load_lines(found):
            return found
    return os.path.join(DATA_DIR, browser_type, "groups.txt")


def resolve_da_dang_file(browser_type: str) -> str:
    browser_dd = find_existing_file([
        os.path.join(DATA_DIR, browser_type, "da_dang.txt"),
        os.path.join(DATA_DIR, browser_type, "da_dang"),
    ])
    if browser_dd:
        return browser_dd
    root_dd = find_existing_file([
        os.path.join(DATA_DIR, "da_dang.txt"),
        os.path.join(DATA_DIR, "da_dang"),
    ])
    if root_dd and os.path.getsize(root_dd) > 0:
        return root_dd
    return os.path.join(DATA_DIR, browser_type, "da_dang.txt")


def resolve_noidung_file(browser_type: str) -> str:
    candidates = [
        os.path.join(DATA_DIR, browser_type, "noidung.txt"),
        os.path.join(DATA_DIR, browser_type, "noidung"),
        os.path.join(DATA_DIR, "noidung.txt"),
        os.path.join(DATA_DIR, "noidung"),
    ]
    for p in candidates:
        found = find_existing_file([p])
        if found:
            with open(found, "r", encoding="utf-8") as f:
                if f.read().strip():
                    return found
    return os.path.join(DATA_DIR, browser_type, "noidung.txt")


def resolve_profile_dir(browser_type: str) -> str:
    candidates = [
        os.path.join(BASE_DIR, "profiles", browser_type),
        os.path.join(BASE_DIR, "profiles", f"profile_{browser_type}"),
        os.path.join(BASE_DIR, f"browser_profile_{browser_type}"),
        os.path.join(BASE_DIR, f"{browser_type}_profile"),
    ]
    for p in candidates:
        if os.path.exists(p) and os.path.isdir(p):
            log(f"[{browser_type}] Su dung profile: {p}")
            return p
    default_dir = os.path.join(BASE_DIR, "profiles", browser_type)
    os.makedirs(default_dir, exist_ok=True)
    log(f"[{browser_type}] Tao moi profile tai: {default_dir}")
    return default_dir


def resolve_coccoc_exe() -> str:
    candidates = [
        r"C:\Program Files\CocCoc\Browser\Application\browser.exe",
        r"C:\Program Files (x86)\CocCoc\Browser\Application\browser.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\CocCoc\Browser\Application\browser.exe"),
    ]
    for exe in candidates:
        if exe and os.path.exists(exe):
            return exe
    return ""


def open_browser(p, browser_type: str, profile_dir: str, login_mode: bool = False, split_mode: str = "auto"):
    coccoc_exe = resolve_coccoc_exe()
    launch_args = [] if login_mode else build_split_args(browser_type, split_mode)

    if browser_type == "coccoc" and coccoc_exe:
        log(f"[{browser_type}] Khoi chay Coc Coc exe: {coccoc_exe} | args={launch_args}")
        return p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            executable_path=coccoc_exe,
            headless=False,
            no_viewport=True,
            args=launch_args,
        )
    else:
        if browser_type == "coccoc" and not coccoc_exe:
            log(f"[{browser_type}] Khong thay browser.exe cua Coc Coc, fallback sang Chrome.")
        else:
            log(f"[{browser_type}] Khoi chay Chrome... | args={launch_args}")
        return p.chromium.launch_persistent_context(
            user_data_dir=profile_dir,
            channel="chrome",
            headless=False,
            no_viewport=True,
            args=launch_args,
        )


def fill_post_text(page, dialog, content, browser_type):
    if not content:
        return False

    locators = [
        dialog.locator("div[role='textbox']").first,
        dialog.locator("div[contenteditable='true']").first,
        page.locator("div[role='dialog'] div[role='textbox']").first,
        page.locator("div[role='textbox'][contenteditable='true']").last,
    ]

    for idx, tb in enumerate(locators):
        try:
            if tb.count() == 0:
                continue
            tb.scroll_into_view_if_needed(timeout=2500)
            tb.click(timeout=3500)
            page.wait_for_timeout(400)
            page.keyboard.insert_text(content)
            page.wait_for_timeout(800)

            cur_txt = ""
            try:
                cur_txt = (tb.inner_text() or "").strip()
            except Exception:
                pass

            if not cur_txt:
                page.keyboard.type(content, delay=10)
                page.wait_for_timeout(600)

            log(f"[{browser_type}] Da nhap noi dung ({len(content)} ky tu) qua locator[{idx}].")
            return True
        except Exception as e:
            log(f"[{browser_type}] Locator[{idx}] nhap chu chua duoc ({e})")

    log(f"[{browser_type}] CANH BAO: Khong nhap duoc noi dung bai viet!")
    return False


def attach_images_safe(page, dialog, images, browser_type):
    if not images:
        return
    log(f"[{browser_type}] Dang dinh kem {len(images)} anh: {[os.path.basename(x) for x in images]}")

    for scope_name, loc in (("dialog", dialog.locator("input[type='file']")), ("page", page.locator("input[type='file']"))):
        cnt = loc.count()
        if cnt > 0:
            for idx in range(cnt):
                inp = loc.nth(idx)
                try:
                    inp.set_input_files(images, timeout=10000)
                    page.wait_for_timeout(3500)
                    log(f"[{browser_type}] Da nap {len(images)} anh qua {scope_name} input[{idx}].")
                    return
                except Exception:
                    pass
            ok_one = False
            for img in images:
                try:
                    loc.first.set_input_files(img, timeout=8000)
                    page.wait_for_timeout(1200)
                    ok_one = True
                except Exception:
                    pass
            if ok_one:
                page.wait_for_timeout(2500)
                log(f"[{browser_type}] Da nap tung anh qua {scope_name} input.")
                return

    log(f"[{browser_type}] Khong thay input[type='file'], bo qua dinh kem anh o nhom nay.")


def _try_click_element(page, el, browser_type, label_info=""):
    try:
        if el.count() == 0 or not el.is_visible():
            return False
        aria = (el.get_attribute("aria-label") or "").strip().lower()
        txt = (el.inner_text() or "").strip()
        if "đăng ẩn danh" in aria or "ẩn danh" in txt.lower():
            return False
        aria_disabled = (el.get_attribute("aria-disabled") or "").strip().lower()
        disabled_attr = el.get_attribute("disabled")
        if aria_disabled == "true" or disabled_attr is not None:
            return False

        el.scroll_into_view_if_needed(timeout=2000)
        page.wait_for_timeout(200)
        el.click(timeout=4000)
        log(f"[{browser_type}] Da bam nut Dang bai ({label_info}).")
        return True
    except Exception:
        try:
            box = el.bounding_box()
            if box and box["width"] > 10 and box["height"] > 10:
                cx = box["x"] + box["width"] / 2
                cy = box["y"] + box["height"] / 2
                page.mouse.click(cx, cy)
                log(f"[{browser_type}] Da bam nut Dang bai qua toa do ({label_info}).")
                return True
        except Exception:
            pass
    return False


def click_submit_button(page, dialog, browser_type):
    for attempt in range(24):
        scopes = [
            ("dialog aria-label='Đăng'", dialog.locator("div[role='button'][aria-label='Đăng'], button[aria-label='Đăng']")),
            ("dialog aria-label='Post'", dialog.locator("div[role='button'][aria-label='Post'], button[aria-label='Post']")),
            ("dialog exact text Đăng/Post", dialog.locator("div[role='button'], button")),
            ("page aria-label='Đăng'", page.locator("div[role='button'][aria-label='Đăng'], button[aria-label='Đăng']")),
            ("page aria-label='Post'", page.locator("div[role='button'][aria-label='Post'], button[aria-label='Post']")),
        ]

        for sc_name, loc in scopes:
            try:
                cnt = loc.count()
                if cnt == 0:
                    continue
                for i in range(cnt - 1, -1, -1):
                    el = loc.nth(i)
                    if "exact text" in sc_name:
                        txt = (el.inner_text() or "").strip()
                        if txt not in ("Đăng", "Post"):
                            continue
                    if _try_click_element(page, el, browser_type, f"{sc_name}[{i}]"):
                        return True
            except Exception:
                pass

        try:
            all_btns = dialog.locator("div[role='button'], button").all()
            for b in reversed(all_btns):
                txt = (b.inner_text() or "").strip()
                if txt in ("Đăng", "Post") and _try_click_element(page, b, browser_type, "dialog-reversed"):
                    return True
        except Exception:
            pass

        page.wait_for_timeout(500)

    log(f"[{browser_type}] Nut Dang chua sang hoac khong bam duoc sau 12s (kiem tra trang thai nut/nhom).")
    return False


def navigate_group_resilient(page, url, browser_type):
    last_err = None
    for wait_mode in ("domcontentloaded", "commit"):
        try:
            page.goto(url, wait_until=wait_mode, timeout=60000)
            return True, None
        except Exception as e:
            last_err = e
            log(f"[{browser_type}] Thu lai mo trang ({wait_mode}) sau canh bao: {url}")
            page.wait_for_timeout(1500)

    if "/groups/" in (page.url or ""):
        return True, None
    return False, last_err


def run_login(browser_type: str):
    profile_dir = resolve_profile_dir(browser_type)
    with sync_playwright() as p:
        context = open_browser(p, browser_type, profile_dir, login_mode=True)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=60000)
        log("\n=======================================================")
        log(f"[{browser_type}] Trinh duyet da mo Facebook.")
        log("Hay dang nhap tai khoan Facebook cua ban tren trinh duyet.")
        log("Trang se DUNG YEN, khong tu dong chuyen trang.")
        log("=======================================================")
        input(">>> Sau khi dang nhap xong, nhan ENTER tai day de luu & dong: ")
        context.close()


def run_poster(
    browser_type: str,
    split_mode: str = "auto",
    min_delay: int = DEFAULT_MIN_DELAY,
    max_delay: int = DEFAULT_MAX_DELAY,
    batch_size: int = DEFAULT_BATCH_SIZE,
    batch_rest: int = DEFAULT_BATCH_REST,
):
    min_delay = max(5, int(min_delay))
    max_delay = max(min_delay, int(max_delay))
    batch_size = max(1, int(batch_size))
    batch_rest = max(10, int(batch_rest))

    groups_file = resolve_groups_file(browser_type)
    da_dang_file = resolve_da_dang_file(browser_type)
    noidung_file = resolve_noidung_file(browser_type)

    groups = load_lines(groups_file)
    da_dang = set(load_lines(da_dang_file))

    content = ""
    if os.path.exists(noidung_file):
        with open(noidung_file, "r", encoding="utf-8") as f:
            content = f.read().strip()

    images, pic_used = get_images(browser_type, 3)

    log(f"[{browser_type}] File nhom: {groups_file} ({len(groups)} link)")
    log(f"[{browser_type}] File noi dung: {noidung_file} ({len(content)} ky tu)")
    log(f"[{browser_type}] File da dang: {da_dang_file} ({len(da_dang)} link)")
    log(f"[{browser_type}] Thu muc anh: {pic_used} -> {len(images)} anh")
    log(
        f"[{browser_type}] Cau hinh an toan: nghi {min_delay}-{max_delay}s/bai | nghi {batch_rest}s sau moi {batch_size} bai"
    )

    if not groups or not content:
        log(f"[{browser_type}] Thieu danh sach nhom ({groups_file}) hoac noi dung ({noidung_file}).")
        return

    profile_dir = resolve_profile_dir(browser_type)

    with sync_playwright() as p:
        context = open_browser(p, browser_type, profile_dir, login_mode=False, split_mode=split_mode)
        page = context.pages[0] if context.pages else context.new_page()
        apply_window_bounds(context, page, browser_type, split_mode)

        try:
            page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            log(f"[{browser_type}] Canh bao khi mo trang chu FB: {e}")

        page.wait_for_timeout(3000)
        if "login" in (page.url or "").lower() or page.locator("input[name='email']").count() > 0:
            log(f"\n[{browser_type}] PHAT HIEN CHUA DANG NHAP FACEBOOK!")
            input(">>> Hay dang nhap xong tren trinh duyet roi nhan ENTER de bat dau dang bai: ")

        posted_count = 0
        for url in list(groups):
            da_dang = set(load_lines(da_dang_file))
            if url in da_dang:
                log(f"[{browser_type}] Bo qua (da ghi trong da_dang.txt): {url}")
                continue

            log(f"[{browser_type}] Dang mo: {url}")
            try:
                ok, nav_err = navigate_group_resilient(page, url, browser_type)
                if not ok:
                    log(f"[{browser_type}] Loi tai {url}: {nav_err}")
                    continue

                post_btn = None
                for _ in range(10):
                    b1 = page.locator("div[role='button']:has-text('Bạn viết gì đi')").first
                    b2 = page.locator("div[role='button']:has-text('Write something')").first
                    if b1.count() > 0:
                        post_btn = b1
                        break
                    if b2.count() > 0:
                        post_btn = b2
                        break
                    page.wait_for_timeout(1000)

                apply_window_bounds(context, page, browser_type, split_mode)

                if post_btn is None or post_btn.count() == 0:
                    removed = remove_group_from_file(groups_file, url)
                    if removed:
                        log(f"[{browser_type}] Bo qua & DA XOA nhom cho/khong co nut dang khoi {groups_file}: {url}")
                    else:
                        log(f"[{browser_type}] Bo qua (khong co nut dang / nhom cho): {url}")
                    continue

                post_btn.click()
                page.wait_for_timeout(1800)

                dialog = page.locator("div[role='dialog']").first
                fill_post_text(page, dialog, content, browser_type)
                attach_images_safe(page, dialog, images, browser_type)

                if click_submit_button(page, dialog, browser_type):
                    page.wait_for_timeout(4500)
                    append_line_unique(da_dang_file, url)
                    da_dang.add(url)
                    posted_count += 1
                    log(f"[{browser_type}] Da dang thanh cong ({posted_count}): {url}")

                    if posted_count % batch_size == 0:
                        log(f"[{browser_type}] Nghi {batch_rest}s sau {batch_size} bai...")
                        time.sleep(batch_rest)
                    else:
                        wait_s = random.randint(min_delay, max_delay)
                        log(f"[{browser_type}] Cho {wait_s}s truoc khi sang nhom tiep theo...")
                        time.sleep(wait_s)
            except Exception as e:
                log(f"[{browser_type}] Loi tai {url}: {e}")

        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", choices=["chrome", "coccoc"], default="chrome")
    parser.add_argument("--login", action="store_true", help="Mo Facebook va dung yen de dang nhap lan dau")
    parser.add_argument("--split", choices=["auto", "half-left", "half-right", "none"], default="auto")
    parser.add_argument("--min-delay", type=int, default=DEFAULT_MIN_DELAY, help="Giay nghi toi thieu giua 2 bai")
    parser.add_argument("--max-delay", type=int, default=DEFAULT_MAX_DELAY, help="Giay nghi toi da giua 2 bai")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="So bai truoc khi nghi dai")
    parser.add_argument("--batch-rest", type=int, default=DEFAULT_BATCH_REST, help="So giay nghi dai")
    args = parser.parse_args()
    if args.login:
        run_login(args.browser)
    else:
        run_poster(
            args.browser,
            args.split,
            min_delay=args.min_delay,
            max_delay=args.max_delay,
            batch_size=args.batch_size,
            batch_rest=args.batch_rest,
        )
