import argparse
import os
import re
import sys
from urllib.parse import quote_plus
from playwright.sync_api import sync_playwright

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOINED_FILE = os.path.join(ROOT_DIR, "joined_groups.txt")
if ROOT_DIR not in sys.path:  # để chạy được cả bằng `python modules/xxx.py`
    sys.path.insert(0, ROOT_DIR)
from modules.common import (  # noqa: E402
    browser_slug,
    clean_group_url,
    expand_keyword,
    get_executable_path,
    get_profile_dir,
    load_urls_from_file,
    normalize_text,
)

def default_output_for_browser(browser_name: str) -> str:
    return os.path.join(ROOT_DIR, f"joined_{browser_slug(browser_name)}.txt")


JS_COLLECT_JOINED_GROUPS = r"""() => {
    const out = [];
    const seen = new Set();
    const links = Array.from(document.querySelectorAll('a[href*="/groups/"]'));
    for (const a of links) {
        const href = a.getAttribute('href') || '';
        if (seen.has(href)) continue;
        seen.add(href);
        const label = (a.innerText || '').trim();
        let container = a.closest('[role="listitem"]') || a.closest('[role="article"]') || a.parentElement;
        let blockText = label;
        for (let i = 0; i < 6 && container && container.parentElement; i++) {
            const txt = (container.innerText || '').trim();
            if (txt && txt.length > 3 && txt.length < 1200) {
                blockText = txt;
                break;
            }
            container = container.parentElement;
        }
        out.push({ href, label, blockText });
    }
    return out;
}"""


def matches_search_keyword(item: dict, keyword: str, strict: bool = False) -> bool:
    kw_norm = normalize_text(keyword)
    if not kw_norm or kw_norm in {"tat ca", "all", "nhom"}:
        return True

    raw_hay = f"{item.get('href', '')} {item.get('label', '')} {item.get('blockText', '')}"
    hay_spaced = normalize_text(raw_hay)
    hay_compact = re.sub(r"[^a-z0-9]+", "", raw_hay.lower())

    tokens = [t for t in kw_norm.split(" ") if t]
    if all(tok in hay_spaced for tok in tokens):
        return True

    if strict:
        return False

    # Từ khóa mở rộng lấy từ keywords.json (dùng chung với merge_groups và fb_poster)
    variants = list(expand_keyword(keyword))
    if "dat" in tokens or "nha" in tokens or "bds" in tokens:
        variants.extend(expand_keyword("bds"))

    for phrase in variants:
        p_norm = normalize_text(phrase)
        if not p_norm:
            continue
        p_tokens = [t for t in p_norm.split(" ") if t]
        if len(p_tokens) > 1 and all(pt in hay_spaced for pt in p_tokens):
            return True
        if len(p_tokens) == 1 and re.search(rf"\b{re.escape(p_tokens[0])}\b", hay_spaced):
            return True
        p_compact = p_norm.replace(" ", "")
        if len(p_compact) >= 3 and p_compact in hay_compact:
            return True

    return False


def load_existing_set(path: str) -> set[str]:
    return set(load_urls_from_file(path))


def run_joined_finder(
    browser_name: str,
    limit: int,
    keyword: str,
    output_path: str | None = None,
    peer_output_path: str | None = None,
    strict: bool = False,
    no_peer_skip: bool = False,
):
    b_slug = browser_slug(browser_name)
    out_file = output_path or default_output_for_browser(b_slug)
    peer_slug = "coccoc" if b_slug == "chrome" else "chrome"
    peer_file = peer_output_path or default_output_for_browser(peer_slug)

    profile_dir = get_profile_dir(b_slug)
    os.makedirs(profile_dir, exist_ok=True)
    exec_path = get_executable_path(b_slug)

    peer_urls = set() if no_peer_skip else load_existing_set(peer_file)
    found_urls: list[str] = []
    seen_urls: set[str] = set()
    scanned_count = 0

    kw_query = (keyword or "").strip()
    target_url = (
        f"https://www.facebook.com/groups/joins/?q={quote_plus(kw_query)}"
        if kw_query
        else "https://www.facebook.com/groups/joins/"
    )

    with sync_playwright() as p:
        launch_kwargs = {
            "user_data_dir": profile_dir,
            "headless": False,
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if exec_path:
            launch_kwargs["executable_path"] = exec_path

        context = p.chromium.launch_persistent_context(**launch_kwargs)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(3500)

        idle_rounds = 0
        for _ in range(45):
            before_found = len(found_urls)
            raw_items = page.evaluate(JS_COLLECT_JOINED_GROUPS) or []
            for item in raw_items:
                url = clean_group_url(item.get("href", ""))
                if not url or url in seen_urls:
                    continue
                seen_urls.add(url)
                scanned_count += 1
                if url in peer_urls:
                    continue
                if not matches_search_keyword(item, keyword, strict=strict):
                    continue
                found_urls.append(url)
                if limit and len(found_urls) >= limit:
                    break

            if limit and len(found_urls) >= limit:
                break

            page.evaluate("window.scrollBy(0, Math.max(window.innerHeight * 0.85, 700))")
            page.wait_for_timeout(1500)

            if len(found_urls) == before_found:
                idle_rounds += 1
            else:
                idle_rounds = 0

            if idle_rounds >= 6:
                break

        context.close()

    os.makedirs(os.path.dirname(os.path.abspath(out_file)), exist_ok=True)
    with open(out_file, "w", encoding="utf-8") as f:
        for u in found_urls:
            f.write(u + "\n")

    # Gộp thêm vào danh sách chung (không ghi đè): chạy Chrome rồi Cốc Cốc không làm mất dữ liệu nhau
    merged_global = list(dict.fromkeys(list(load_existing_set(JOINED_FILE)) + found_urls))
    with open(JOINED_FILE, "w", encoding="utf-8") as jf:
        for u in merged_global:
            jf.write(u + "\n")

    print(f"[find_joined_groups] ROOT_DIR = {ROOT_DIR}")
    print(f"[find_joined_groups] Profile = {profile_dir}")
    print(f"[find_joined_groups] Browser = {b_slug} | Limit = {limit} | Keyword = '{keyword}' | Output = {out_file}")
    print(f"[find_joined_groups] Đã quét {scanned_count} nhóm -> lưu {len(found_urls)} nhóm phù hợp vào {out_file}")
    return found_urls


def parse_args():
    parser = argparse.ArgumentParser(description="Tìm danh sách nhóm Facebook đã tham gia theo từng trình duyệt")
    parser.add_argument("--browser", default="chrome", help="chrome hoặc coccoc")
    parser.add_argument("--limit", type=int, default=0, help="Số lượng nhóm tối đa (0 = không giới hạn)")
    parser.add_argument("-k", "--keyword", default="", help="Từ khóa lọc nhóm đã tham gia")
    parser.add_argument("--output", default="", help="Đường dẫn file xuất riêng (mặc định: joined_<browser>.txt)")
    parser.add_argument("--peer-output", default="", help="File trình duyệt kia để tránh trùng chéo")
    parser.add_argument("--strict", action="store_true", help="Chỉ khớp đủ từng từ trong từ khóa, không mở rộng nhà đất/BĐS/đất nền")
    parser.add_argument("--no-peer-skip", action="store_true", help="Không bỏ qua link đã có trong file của trình duyệt kia")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_joined_finder(
        args.browser,
        args.limit,
        args.keyword,
        output_path=args.output or None,
        peer_output_path=args.peer_output or None,
        strict=args.strict,
        no_peer_skip=args.no_peer_skip,
    )
