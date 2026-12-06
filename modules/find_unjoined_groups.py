import argparse
import os
import random
import re
import time
import unicodedata
from urllib.parse import quote_plus
from playwright.sync_api import sync_playwright

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UNJOINED_FILE = os.path.join(ROOT_DIR, "unjoined_groups.txt")
# Nghỉ giữa hai lần xin tham gia nhóm (giây). Chỉnh trong .env: JOIN_DELAY_MIN / JOIN_DELAY_MAX
JOIN_DELAY_MIN = float(os.getenv("JOIN_DELAY_MIN", "20"))
JOIN_DELAY_MAX = float(os.getenv("JOIN_DELAY_MAX", "60"))
JOINED_FILE = os.path.join(ROOT_DIR, "joined_groups.txt")


def browser_slug(browser_name: str) -> str:
    b = (browser_name or "chrome").strip().lower()
    if b in {"coccoc", "cốc cốc", "coc coc"}:
        return "coccoc"
    return "chrome"


def default_output_for_browser(browser_name: str) -> str:
    return os.path.join(ROOT_DIR, f"unjoined_{browser_slug(browser_name)}.txt")


def default_joined_for_browser(browser_name: str) -> str:
    return os.path.join(ROOT_DIR, f"joined_{browser_slug(browser_name)}.txt")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u0111", "d").replace("\u0110", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^a-z0-9\s]+", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def clean_group_url(href: str) -> str | None:
    if not href or "/groups/" not in href:
        return None
    full_url = href if href.startswith("http") else f"https://www.facebook.com{href}"
    full_url = full_url.split("?")[0].split("#")[0]
    m = re.match(r"^(https?://(?:www\.|m\.)?facebook\.com/groups/[^/]+)", full_url)
    if not m:
        return None
    base = m.group(1).replace("://m.facebook.com/", "://www.facebook.com/").lower()
    slug = base.rstrip("/").split("/")[-1]
    if slug in {"joins", "discover", "feed", "create", "category", "categories", "search"}:
        return None
    if not base.endswith("/"):
        base += "/"
    return base


def load_urls_from_file(file_path: str) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    if not file_path or not os.path.exists(file_path):
        return urls
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            u = clean_group_url(line.strip())
            if u and u not in seen:
                seen.add(u)
                urls.append(u)
    return urls


def load_joined_urls(browser_name: str, joined_path: str | None = None) -> set[str]:
    known: set[str] = set()
    for p in [joined_path, default_joined_for_browser(browser_name), JOINED_FILE]:
        if p:
            known.update(load_urls_from_file(p))
    return known


def get_profile_dir(browser_name: str) -> str:
    b = browser_slug(browser_name)
    profiles_root = os.path.join(ROOT_DIR, "profiles")
    if b == "coccoc":
        for candidate in ["coccoc", "coccoc_profile"]:
            p = os.path.join(profiles_root, candidate)
            if os.path.isdir(p):
                return p
        return os.path.join(profiles_root, "coccoc")
    for candidate in ["chrome", "chrome_profile"]:
        p = os.path.join(profiles_root, candidate)
        if os.path.isdir(p):
            return p
    return os.path.join(profiles_root, "chrome")


def get_executable_path(browser_name: str) -> str | None:
    b = browser_slug(browser_name)
    if b == "coccoc":
        candidates = [
            r"C:\Program Files\CocCoc\Browser\Application\browser.exe",
            r"C:\Program Files (x86)\CocCoc\Browser\Application\browser.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\CocCoc\Browser\Application\browser.exe"),
        ]
    else:
        candidates = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


JS_COLLECT_CANDIDATE_GROUPS = r"""() => {
    const out = [];
    const seen = new Set();
    const links = Array.from(document.querySelectorAll('a[href*="/groups/"]'));
    for (const a of links) {
        const href = a.getAttribute('href') || '';
        if (seen.has(href)) continue;
        seen.add(href);

        let container = a.closest('[role="listitem"]') || a.closest('[role="article"]') || a.parentElement;
        let blockText = '';
        for (let i = 0; i < 6 && container && container.parentElement; i++) {
            const txt = (container.innerText || '').trim();
            if (txt && txt.length > 5 && txt.length < 1200) {
                blockText = txt;
                break;
            }
            container = container.parentElement;
        }
        out.push({ href, blockText });
    }
    return out;
}"""


def is_already_joined_in_block(block_text: str) -> bool:
    t = normalize_text(block_text)
    if not t:
        return False
    has_join_cta = bool(re.search(r"\b(tham gia|join group|join)\b", t))
    # Không dùng "thành viên"/"member": chữ này có ở MỌI kết quả (vd "12K thành viên")
    has_joined_label = bool(re.search(r"\b(da tham gia|joined|da gui yeu cau|requested|dang cho duyet|pending)\b", t))
    return has_joined_label and not has_join_cta


def is_already_joined_on_group_page(page) -> bool:
    joined_patterns = [
        r"^đã tham gia$",
        r"^joined$",
        r"^đã yêu cầu$",
        r"^đã gửi yêu cầu$",
        r"^requested$",
        r"^cancel request$",
        r"^hủy yêu cầu$",
    ]
    for pat in joined_patterns:
        try:
            el = page.get_by_role("button", name=re.compile(pat, re.IGNORECASE)).first
            if el and el.is_visible(timeout=700):
                return True
        except Exception:
            continue
    try:
        body_norm = normalize_text(page.inner_text("body")[:2500])
        if ("da tham gia" in body_norm or "da gui yeu cau" in body_norm or "joined" in body_norm) and "tham gia nhom" not in body_norm:
            return True
    except Exception:
        pass
    return False


def try_click_join_on_page(page) -> bool:
    if is_already_joined_on_group_page(page):
        return False
    join_patterns = [
        r"^tham gia nhóm$",
        r"^tham gia$",
        r"^join group$",
        r"^join$",
    ]
    for pat in join_patterns:
        try:
            btn = page.get_by_role("button", name=re.compile(pat, re.IGNORECASE)).first
            if btn and btn.is_visible(timeout=1200):
                btn.scroll_into_view_if_needed(timeout=1500)
                btn.click(timeout=3000)
                page.wait_for_timeout(1200)
                confirm_btn = page.get_by_role("button", name=re.compile(r"^(gửi|submit|tham gia|join)$", re.IGNORECASE)).first
                if confirm_btn and confirm_btn.is_visible(timeout=800):
                    confirm_btn.click(timeout=2000)
                    page.wait_for_timeout(1000)
                return True
        except Exception:
            continue
    return False


def run_finder(
    browser_name: str,
    limit: int,
    keyword: str,
    output_path: str | None,
    auto_join: bool,
    from_file: bool,
    peer_output_path: str | None = None,
    skip_joined: bool = True,
    joined_file_override: str | None = None,
):
    b_slug = browser_slug(browser_name)
    out_file = output_path or default_output_for_browser(b_slug)
    peer_slug = "coccoc" if b_slug == "chrome" else "chrome"
    peer_file = peer_output_path or default_output_for_browser(peer_slug)

    profile_dir = get_profile_dir(b_slug)
    os.makedirs(profile_dir, exist_ok=True)
    exec_path = get_executable_path(b_slug)
    joined_urls = load_joined_urls(b_slug, joined_file_override) if skip_joined else set()
    peer_urls = set(load_urls_from_file(peer_file))

    candidate_urls: list[str] = []
    seen_candidates: set[str] = set()
    skipped_joined_count = 0
    joined_now: list[str] = []

    if from_file:
        raw_list = load_urls_from_file(out_file)
        if not raw_list and os.path.exists(UNJOINED_FILE):
            raw_list = load_urls_from_file(UNJOINED_FILE)
            if raw_list:
                print(f"[find_unjoined_groups] Đọc danh sách chung từ {UNJOINED_FILE} cho {b_slug}.")
        for u in raw_list:
            if skip_joined and u in joined_urls:
                skipped_joined_count += 1
                continue
            if u not in seen_candidates:
                seen_candidates.add(u)
                candidate_urls.append(u)
                if limit and len(candidate_urls) >= limit:
                    break
        print(
            f"[find_unjoined_groups] Đọc {len(candidate_urls)} nhóm cần tham gia "
            f"(bỏ qua {skipped_joined_count} nhóm đã tham gia)"
        )
        if not candidate_urls:
            print("[find_unjoined_groups] Không có nhóm mới nào cần tham gia (tất cả đã tham gia hoặc hết danh sách).")
            return
        auto_join = True

    search_kw = (keyword or "").strip() or "nhóm"
    search_url = f"https://www.facebook.com/groups/search/groups/?q={quote_plus(search_kw)}"

    with sync_playwright() as p:
        launch_kwargs = {
            "user_data_dir": profile_dir,
            "headless": False,
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if exec_path:
            launch_kwargs["executable_path"] = exec_path

        context = p.chromium.launch_persistent_context(**launch_kwargs)

        if not from_file:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(search_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(3500)

            idle_rounds = 0
            for _ in range(30):
                before_count = len(candidate_urls)
                raw_items = page.evaluate(JS_COLLECT_CANDIDATE_GROUPS) or []
                for item in raw_items:
                    url = clean_group_url(item.get("href", ""))
                    if not url or url in seen_candidates or url in peer_urls:
                        continue
                    if skip_joined and (url in joined_urls or is_already_joined_in_block(item.get("blockText", ""))):
                        if url not in seen_candidates:
                            skipped_joined_count += 1
                        continue
                    seen_candidates.add(url)
                    candidate_urls.append(url)
                    if limit and len(candidate_urls) >= limit:
                        break

                if limit and len(candidate_urls) >= limit:
                    break

                page.evaluate("window.scrollBy(0, Math.max(window.innerHeight * 0.85, 700))")
                page.wait_for_timeout(1500)

                if len(candidate_urls) == before_count:
                    idle_rounds += 1
                else:
                    idle_rounds = 0

                if idle_rounds >= 5:
                    break

        if auto_join and candidate_urls:
            join_page = context.pages[0] if (from_file and context.pages) else context.new_page()
            for idx, gurl in enumerate(candidate_urls, start=1):
                print(f"[find_unjoined_groups] Đang mở nhóm {idx}/{len(candidate_urls)}: {gurl}")
                try:
                    join_page.goto(gurl, wait_until="domcontentloaded", timeout=45000)
                    join_page.wait_for_timeout(2500)
                    if skip_joined and is_already_joined_on_group_page(join_page):
                        skipped_joined_count += 1
                        joined_urls.add(gurl)
                        print(f"[find_unjoined_groups] -> Bỏ qua (nhóm đã tham gia / đã gửi yêu cầu): {gurl}")
                    elif try_click_join_on_page(join_page):
                        joined_now.append(gurl)
                        joined_urls.add(gurl)
                        print(f"[find_unjoined_groups] -> Đã bấm tham gia: {gurl}")
                    else:
                        print(f"[find_unjoined_groups] -> Bỏ qua (không thấy nút Tham gia hoặc cần câu hỏi): {gurl}")
                except Exception as exc:
                    print(f"[find_unjoined_groups] -> Lỗi khi mở nhóm {gurl}: {exc}")
                time.sleep(random.uniform(JOIN_DELAY_MIN, max(JOIN_DELAY_MIN, JOIN_DELAY_MAX)))
            if not from_file:
                join_page.close()

        context.close()

    if not from_file:
        os.makedirs(os.path.dirname(os.path.abspath(out_file)), exist_ok=True)
        with open(out_file, "w", encoding="utf-8") as f:
            for u in candidate_urls:
                f.write(u + "\n")
        with open(UNJOINED_FILE, "w", encoding="utf-8") as uf:
            for u in candidate_urls:
                uf.write(u + "\n")

    if joined_now:
        browser_joined_file = joined_file_override or default_joined_for_browser(b_slug)
        existing_b_joined = set(load_urls_from_file(browser_joined_file))
        with open(browser_joined_file, "a", encoding="utf-8") as bf:
            for u in joined_now:
                if u not in existing_b_joined:
                    bf.write(u + "\n")
                    existing_b_joined.add(u)

        existing_global_joined = set(load_urls_from_file(JOINED_FILE))
        with open(JOINED_FILE, "a", encoding="utf-8") as jf:
            for u in joined_now:
                if u not in existing_global_joined:
                    jf.write(u + "\n")
                    existing_global_joined.add(u)

    print(f"[find_unjoined_groups] ROOT_DIR = {ROOT_DIR}")
    print(f"[find_unjoined_groups] Profile = {profile_dir}")
    print(
        f"[find_unjoined_groups] Browser = {b_slug} | FromFile = {from_file} | SkipJoined = {skip_joined} | "
        f"Limit = {limit} | AutoJoin = {auto_join} | Output = {out_file}"
    )
    if skip_joined:
        print(f"[find_unjoined_groups] Đã bỏ qua {skipped_joined_count} nhóm đã tham gia / đã gửi yêu cầu.")
    if not from_file:
        print(f"[find_unjoined_groups] Tìm được {len(candidate_urls)} nhóm chưa tham gia -> lưu {out_file}")
    if auto_join:
        print(f"[find_unjoined_groups] Đã gửi yêu cầu tham gia {len(joined_now)}/{len(candidate_urls)} nhóm")


def parse_args():
    parser = argparse.ArgumentParser(description="Tìm và tùy chọn tự tham gia nhóm Facebook chưa tham gia theo từng trình duyệt")
    parser.add_argument("--browser", default="chrome", help="chrome hoặc coccoc")
    parser.add_argument("--limit", type=int, default=10, help="Số lượng nhóm tối đa")
    parser.add_argument("-k", "--keyword", default="", help="Từ khóa tìm kiếm nhóm")
    parser.add_argument("--output", default="", help="Đường dẫn file nhóm chưa tham gia (mặc định: unjoined_<browser>.txt)")
    parser.add_argument("--peer-output", default="", help="File trình duyệt kia để tránh trùng chéo")
    parser.add_argument("--joined-file", default="", help="File danh sách nhóm đã tham gia để đối chiếu bỏ qua")
    parser.add_argument("--skip-joined", action="store_true", default=True, help="Bỏ qua nhóm đã tham gia (mặc định bật)")
    parser.add_argument("--no-skip-joined", action="store_true", help="Không bỏ qua nhóm đã tham gia")
    parser.add_argument("-j", "--auto-join", action="store_true", help="Tự động vào từng nhóm tìm được và bấm Tham gia")
    parser.add_argument("-f", "--from-file", action="store_true", help="Đọc thẳng danh sách từ file danh sách có sẵn để tham gia")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    skip_joined_flag = False if args.no_skip_joined else bool(args.skip_joined)
    run_finder(
        args.browser,
        args.limit,
        args.keyword,
        args.output or None,
        args.auto_join,
        args.from_file,
        peer_output_path=args.peer_output or None,
        skip_joined=skip_joined_flag,
        joined_file_override=args.joined_file or None,
    )
