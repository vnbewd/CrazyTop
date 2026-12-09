import argparse
import os
import re
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(BASE_DIR, "data")


def log(msg):
    print(msg, flush=True)


def resolve_profile_dir(browser_type: str) -> str:
    candidates = [
        os.path.join(BASE_DIR, "profiles", browser_type),
        os.path.join(BASE_DIR, "profiles", f"profile_{browser_type}"),
        os.path.join(BASE_DIR, f"browser_profile_{browser_type}"),
        os.path.join(BASE_DIR, f"{browser_type}_profile"),
    ]
    for p in candidates:
        if os.path.exists(p) and os.path.isdir(p):
            return p
    default_dir = os.path.join(BASE_DIR, "profiles", browser_type)
    os.makedirs(default_dir, exist_ok=True)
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


def clean_group_url(href: str) -> str:
    m = re.search(r"https?://(?:www\.|m\.|web\.)?facebook\.com/groups/([^/?#&]+)", href)
    if not m:
        return ""
    slug = m.group(1).strip()
    blocked = {
        "joins", "feed", "discover", "create", "notifications", "requests",
        "search", "members", "media", "files", "events", "about", "buy_sell_discussion",
        "announcements", "learning", "chats", "pending_posts", "scheduled_posts", "user",
    }
    if not slug or slug.lower() in blocked:
        return ""
    return f"https://www.facebook.com/groups/{slug}/"


def extract_group_entries(page):
    raw_items = page.evaluate(
        r"""() => {
            const out = [];
            const anchors = Array.from(document.querySelectorAll("a[href*='/groups/']"));
            for (const a of anchors) {
                const href = a.getAttribute("href") || "";
                const aria = (a.getAttribute("aria-label") || "").trim();
                const txt = (a.innerText || "").replace(/\s+/g, " ").trim();
                let title = aria || txt;
                if (!title) {
                    const parent = a.closest("div[role='listitem']") || a.parentElement;
                    if (parent) {
                        title = (parent.innerText || "").replace(/\s+/g, " ").trim();
                    }
                }
                out.push({ href, title });
            }
            return out;
        }"""
    )

    entries = {}
    for item in raw_items or []:
        url = clean_group_url(item.get("href") or "")
        if not url:
            continue
        title = re.sub(r"\s+", " ", (item.get("title") or "")).strip()
        if title.lower() in {"xem nhóm", "view group", "tham gia", "đã tham gia", "joined", "rời nhóm", "leave group"}:
            title = ""
        if url not in entries or (len(title) > len(entries[url])):
            entries[url] = title
    return entries


def find_joined(browser_type: str, limit: int = 300):
    profile_dir = resolve_profile_dir(browser_type)
    out_file = os.path.join(BASE_DIR, f"joined_{browser_type}.txt")
    browser_out_file = os.path.join(DATA_DIR, browser_type, "joined_groups.txt")
    meta_out_file = os.path.join(DATA_DIR, browser_type, "joined_groups_meta.txt")
    coccoc_exe = resolve_coccoc_exe()

    with sync_playwright() as p:
        if browser_type == "coccoc" and coccoc_exe:
            context = p.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                executable_path=coccoc_exe,
                headless=False,
                no_viewport=True,
            )
        else:
            context = p.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                channel="chrome",
                headless=False,
                no_viewport=True,
            )

        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://www.facebook.com/groups/joins/", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(4000)

        collected = {}
        stale_rounds = 0
        for step in range(35):
            prev_len = len(collected)
            found = extract_group_entries(page)
            for k, v in found.items():
                if k not in collected or (len(v) > len(collected[k])):
                    collected[k] = v

            log(f"[{browser_type}] Buoc {step + 1}: da quet duoc {len(collected)} nhom...")
            if len(collected) >= limit:
                break

            if len(collected) == prev_len:
                stale_rounds += 1
                if stale_rounds >= 5:
                    break
            else:
                stale_rounds = 0

            page.mouse.wheel(0, 2600)
            page.wait_for_timeout(1600)

        sorted_urls = sorted(collected.keys())[:limit]
        for target in (out_file, browser_out_file):
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
            with open(target, "w", encoding="utf-8") as f:
                for u in sorted_urls:
                    f.write(u + "\n")

        os.makedirs(os.path.dirname(meta_out_file) or ".", exist_ok=True)
        with open(meta_out_file, "w", encoding="utf-8") as f:
            for u in sorted_urls:
                t = collected.get(u, "")
                f.write(f"{u}\t{t}\n")

        log(f"[{browser_type}] Da luu {len(sorted_urls)} nhom vao:")
        log(f"  - {browser_out_file}")
        log(f"  - {meta_out_file}")
        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", choices=["chrome", "coccoc"], default="chrome")
    parser.add_argument("--limit", type=int, default=300)
    args = parser.parse_args()
    find_joined(args.browser, args.limit)
