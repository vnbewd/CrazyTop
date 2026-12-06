import argparse
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote
from playwright.sync_api import sync_playwright

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent


def get_browser_config(browser_name: str) -> tuple[Path, str | None]:
    name = browser_name.lower()
    if name == "coccoc":
        profile_dir = ROOT / "profiles" / "coccoc"
        candidates = [
            Path(r"C:\Program Files\CocCoc\Browser\Application\browser.exe"),
            Path(r"C:\Program Files (x86)\CocCoc\Browser\Application\browser.exe"),
        ]
        exe_path = next((str(p) for p in candidates if p.exists()), None)
        return profile_dir, exe_path

    profile_dir = ROOT / "profiles" / "chrome"
    candidates = [
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    exe_path = next((str(p) for p in candidates if p.exists()), None)
    return profile_dir, exe_path


def normalize_group_url(href: str) -> str | None:
    if not href:
        return None
    clean = href.split("?")[0].split("#")[0].strip()
    m = re.match(r"^https?://(?:www\.|m\.|web\.)?facebook\.com/groups/([^/]+)/?$", clean)
    if not m:
        return None
    slug = m.group(1).strip()
    blocked = {
        "feed",
        "discover",
        "joins",
        "create",
        "search",
        "notifications",
        "categories",
    }
    if slug.lower() in blocked:
        return None
    return f"https://www.facebook.com/groups/{slug}/"


def load_known_groups(known_file: Path) -> set[str]:
    known: set[str] = set()
    if not known_file.exists():
        return known
    with open(known_file, "r", encoding="utf-8") as f:
        for line in f:
            norm = normalize_group_url(line)
            if norm:
                known.add(norm)
    return known


def find_unjoined_groups(
    keyword: str,
    browser: str,
    max_groups: int,
    scrolls: int,
    known_file: Path,
    out_path: Path,
) -> list[str]:
    profile_dir, exe_path = get_browser_config(browser)
    profile_dir.mkdir(parents=True, exist_ok=True)

    known_groups = load_known_groups(known_file)
    search_url = f"https://www.facebook.com/search/groups/?q={quote(keyword)}"
    collected: list[str] = []
    seen: set[str] = set()

    print(f"[UNJOINED] Từ khóa: {keyword} | Trình duyệt: {browser.upper()} | Mục tiêu: {max_groups} nhóm mới")
    print(f"[UNJOINED] Loại trừ {len(known_groups)} nhóm đã biết từ: {known_file}")
    print(f"[UNJOINED] Profile: {profile_dir}")

    with sync_playwright() as p:
        launch_kwargs = {
            "user_data_dir": str(profile_dir),
            "headless": False,
            "viewport": {"width": 960, "height": 900},
            "args": ["--disable-blink-features=AutomationControlled"],
        }
        if exe_path:
            launch_kwargs["executable_path"] = exe_path

        context = p.chromium.launch_persistent_context(**launch_kwargs)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(search_url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)

            for step in range(scrolls):
                hrefs = page.eval_on_selector_all(
                    "a[href*='/groups/']",
                    "els => els.map(e => e.getAttribute('href') || '')",
                )
                for h in hrefs:
                    full_url = h if h.startswith("http") else f"https://www.facebook.com{h}"
                    norm = normalize_group_url(full_url)
                    if not norm or norm in seen or norm in known_groups:
                        continue
                    seen.add(norm)
                    collected.append(norm)
                    print(f"  + [{len(collected)}] {norm}")
                    if len(collected) >= max_groups:
                        break

                if len(collected) >= max_groups:
                    break

                print(f"[UNJOINED] Cuộn trang lần {step + 1}/{scrolls} (đã lấy {len(collected)} nhóm chưa tham gia)...")
                page.mouse.wheel(0, 1800)
                time.sleep(3.5)
        finally:
            context.close()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for url in collected:
            f.write(url + "\n")

    print(f"[UNJOINED] Hoàn tất! Đã lưu {len(collected)} link nhóm chưa tham gia vào: {out_path}")
    return collected


def main():
    parser = argparse.ArgumentParser(description="Tìm nhóm Facebook theo từ khóa và lọc bỏ nhóm đã tham gia")
    parser.add_argument("keyword", help="Từ khóa tìm kiếm nhóm, ví dụ: 'Bất động sản'")
    parser.add_argument("--browser", choices=["chrome", "coccoc"], default="chrome")
    parser.add_argument("--max", type=int, default=20, help="Số lượng link nhóm mới tối đa cần lấy")
    parser.add_argument("--scrolls", type=int, default=10, help="Số lần cuộn tìm kiếm")
    parser.add_argument("--known", default="joined_groups.txt", help="File danh sách nhóm đã tham gia để loại trừ")
    parser.add_argument("--out", default="unjoined_groups.txt", help="File txt đầu ra trong D:\\JARVIS_AI")
    args = parser.parse_args()

    known_file = Path(args.known)
    if not known_file.is_absolute():
        known_file = ROOT / known_file

    out_file = Path(args.out)
    if not out_file.is_absolute():
        out_file = ROOT / out_file

    find_unjoined_groups(
        keyword=args.keyword,
        browser=args.browser,
        max_groups=args.max,
        scrolls=args.scrolls,
        known_file=known_file,
        out_path=out_file,
    )


if __name__ == "__main__":
    main()