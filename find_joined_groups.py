import argparse
import re
import sys
import time
from pathlib import Path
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


def find_joined_groups(browser: str, max_groups: int, scrolls: int, out_path: Path) -> list[str]:
    profile_dir, exe_path = get_browser_config(browser)
    profile_dir.mkdir(parents=True, exist_ok=True)

    target_url = "https://www.facebook.com/groups/joins/"
    collected: list[str] = []
    seen: set[str] = set()

    print(f"[JOINED] Trình duyệt: {browser.upper()} | Tối đa: {max_groups} nhóm đã tham gia")
    print(f"[JOINED] Profile: {profile_dir}")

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
            page.goto(target_url, wait_until="domcontentloaded", timeout=60000)
            time.sleep(5)

            for step in range(scrolls):
                hrefs = page.eval_on_selector_all(
                    "a[href*='/groups/']",
                    "els => els.map(e => e.getAttribute('href') || '')",
                )
                for h in hrefs:
                    full_url = h if h.startswith("http") else f"https://www.facebook.com{h}"
                    norm = normalize_group_url(full_url)
                    if norm and norm not in seen:
                        seen.add(norm)
                        collected.append(norm)
                        print(f"  + [{len(collected)}] {norm}")
                        if len(collected) >= max_groups:
                            break

                if len(collected) >= max_groups:
                    break

                print(f"[JOINED] Cuộn trang lần {step + 1}/{scrolls} (đã lấy {len(collected)} link)...")
                page.mouse.wheel(0, 1800)
                time.sleep(3.5)
        finally:
            context.close()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for url in collected:
            f.write(url + "\n")

    print(f"[JOINED] Hoàn tất! Đã lưu {len(collected)} link nhóm đã tham gia vào: {out_path}")
    return collected


def main():
    parser = argparse.ArgumentParser(description="Lấy danh sách link nhóm Facebook đã tham gia")
    parser.add_argument("--browser", choices=["chrome", "coccoc"], default="chrome")
    parser.add_argument("--max", type=int, default=100, help="Số lượng link nhóm tối đa cần lấy")
    parser.add_argument("--scrolls", type=int, default=15, help="Số lần cuộn trang")
    parser.add_argument("--out", default="joined_groups.txt", help="File txt đầu ra trong D:\\JARVIS_AI")
    args = parser.parse_args()

    out_file = Path(args.out)
    if not out_file.is_absolute():
        out_file = ROOT / out_file

    find_joined_groups(
        browser=args.browser,
        max_groups=args.max,
        scrolls=args.scrolls,
        out_path=out_file,
    )


if __name__ == "__main__":
    main()