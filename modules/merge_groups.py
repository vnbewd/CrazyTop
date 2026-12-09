import argparse
import os
import re
import unicodedata

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA_DIR = os.path.join(BASE_DIR, "data")

SYNONYM_GROUPS = [
    ["bds", "bat dong san", "nha dat", "dat nen", "nha pho", "du an", "nha gia", "mua ban"],
    ["an duong", "hai phong", "hp"],
]


def strip_accents(text: str) -> str:
    if not text:
        return ""
    norm = unicodedata.normalize("NFD", text)
    no_marks = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    return no_marks.replace("đ", "d").replace("Đ", "D").lower()


def extract_slug_tokens(url: str) -> str:
    m = re.search(r"/groups/([^/?#&\s]+)", url or "", flags=re.IGNORECASE)
    slug = m.group(1) if m else (url or "")
    slug = re.sub(r"([a-z])([A-Z])", r"\1 \2", slug)
    slug = re.sub(r"[-_.]+", " ", slug)
    plain = re.sub(r"\s+", " ", strip_accents(slug)).strip()
    compact = re.sub(r"[^a-z0-9]+", "", plain)
    return f"{plain} {compact}".strip()


def expand_keyword_variants(kw: str) -> list[str]:
    kw_plain = re.sub(r"\s+", " ", strip_accents(kw)).strip()
    if not kw_plain:
        return []
    variants = {kw_plain, re.sub(r"[^a-z0-9]+", "", kw_plain)}
    for group in SYNONYM_GROUPS:
        for term in group:
            term_compact = re.sub(r"[^a-z0-9]+", "", term)
            pattern = r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])"
            if re.search(pattern, kw_plain) or (term_compact and term_compact in re.sub(r"[^a-z0-9]+", "", kw_plain)):
                for alt in group:
                    alt_exp = re.sub(pattern, alt, kw_plain)
                    variants.add(alt_exp)
                    variants.add(re.sub(r"[^a-z0-9]+", "", alt_exp))
                    variants.add(re.sub(r"[^a-z0-9]+", "", alt))
    return sorted(v for v in variants if v)


def normalize_url(url: str) -> str:
    m = re.search(r"https?://(?:www\.|m\.|web\.)?facebook\.com/groups/([^/?#&\s]+)", url or "")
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


def parse_line(line: str):
    raw = (line or "").strip()
    if not raw or "/groups/" not in raw:
        return None, ""
    if "\t" in raw:
        left, right = raw.split("\t", 1)
        return normalize_url(left), right.strip()
    if " | " in raw:
        left, right = raw.split(" | ", 1)
        u = normalize_url(left)
        if u:
            return u, right.strip()
    return normalize_url(raw), ""


def matches_url_and_title(url: str, title: str, keywords: list[str], match_all: bool = False) -> bool:
    if not url or not keywords:
        return False

    url_raw = url.lower()
    slug_haystack = extract_slug_tokens(url)
    title_plain = re.sub(r"\s+", " ", strip_accents(title)).strip()
    title_compact = re.sub(r"[^a-z0-9]+", "", title_plain)
    haystack = f"{url_raw} {slug_haystack} {title_plain} {title_compact}"

    checks = []
    for kw in keywords:
        kw_raw = kw.lower().strip()
        variants = expand_keyword_variants(kw)
        direct_hit = (kw_raw in haystack) or any(v in haystack for v in variants)
        tokens = [t for t in re.sub(r"\s+", " ", strip_accents(kw)).split(" ") if len(t) >= 2]
        token_hit = any(tok in haystack for tok in tokens)
        checks.append(direct_hit or token_hit)

    return all(checks) if match_all else any(checks)


def read_browser_records(browser_type: str):
    paths = [
        os.path.join(DATA_DIR, browser_type, "joined_groups_meta.txt"),
        os.path.join(DATA_DIR, browser_type, "joined_groups.txt"),
        os.path.join(BASE_DIR, f"joined_{browser_type}.txt"),
    ]
    records = {}
    order = []
    for path in paths:
        if not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                url, title = parse_line(line)
                if not url:
                    continue
                if url not in records:
                    records[url] = title
                    order.append(url)
                elif len(title) > len(records[url]):
                    records[url] = title
    return records, order


def write_lines(path: str, lines: list[str]):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for item in lines:
            f.write(item + "\n")


def merge_and_filter(
    inputs,
    output=None,
    keywords_raw="",
    match_all=False,
    meta_output=None,
    both_browsers=False,
    all_common=False,
):
    if both_browsers:
        chrome_records, chrome_order = read_browser_records("chrome")
        coccoc_records, coccoc_order = read_browser_records("coccoc")

        if all_common:
            coccoc_set = set(coccoc_order)
            common_urls = [u for u in chrome_order if u in coccoc_set]
            mode_msg = "[LAY TOAN BO NHOM CHUNG - KHONG LOC TU KHOA]"
        else:
            keywords = [k.strip() for k in re.split(r"[,;|]+", keywords_raw or "") if k.strip()]
            if not keywords:
                print("[CHUA NHAP TU KHOA] Hay nhap dung tu khoa can tim (vi du: bds an duong).", flush=True)
                return

            chrome_matched = [
                u for u in chrome_order if matches_url_and_title(u, chrome_records.get(u, ""), keywords, match_all=match_all)
            ]
            coccoc_matched = [
                u for u in coccoc_order if matches_url_and_title(u, coccoc_records.get(u, ""), keywords, match_all=match_all)
            ]
            coccoc_set = set(coccoc_matched)
            common_urls = [u for u in chrome_matched if u in coccoc_set]
            mode_msg = f"[LOC TEN + LINK - TU KHOA: {', '.join(keywords)}]"

        if not output:
            output = os.path.join(DATA_DIR, "shared", "clean_groups.txt")
        if not meta_output:
            meta_output = os.path.join(DATA_DIR, "shared", "clean_groups_meta.txt")

        common_meta = []
        for u in common_urls:
            t_ch = chrome_records.get(u, "")
            t_cc = coccoc_records.get(u, "")
            title = t_ch if len(t_ch) >= len(t_cc) else t_cc
            common_meta.append(f"{u}\t{title}")

        write_lines(output, common_urls)
        write_lines(meta_output, common_meta)

        print(mode_msg, flush=True)
        print(f"  - Chrome tong: {len(chrome_order)} nhom | Coc Coc tong: {len(coccoc_order)} nhom", flush=True)
        print(f"  - GIU KET QUA CHUNG (giao nhau ca 2 trinh duyet): {len(common_urls)} nhom", flush=True)
        print(f"[DA LUU KET QUA CHUNG] {output} (KHONG de len groups.txt cua chrome/coccoc)", flush=True)
        return

    keywords = [k.strip() for k in re.split(r"[,;|]+", keywords_raw or "") if k.strip()]
    if not keywords:
        print("[CHUA NHAP TU KHOA]", flush=True)
        return

    if not output:
        output = os.path.join(DATA_DIR, "shared", "clean_groups.txt")

    records = {}
    order = []
    for path in inputs:
        if not path or not os.path.exists(path):
            continue
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                url, title = parse_line(line)
                if not url:
                    continue
                if url not in records:
                    records[url] = title
                    order.append(url)
                elif len(title) > len(records[url]):
                    records[url] = title

    filtered_urls = [
        u for u in order if matches_url_and_title(u, records.get(u, ""), keywords, match_all=match_all)
    ]
    write_lines(output, filtered_urls)
    if meta_output:
        write_lines(meta_output, [f"{u}\t{records.get(u, '')}" for u in filtered_urls])

    print(f"Tu {len(order)} nhom -> giu {len(filtered_urls)} nhom -> luu {output}", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", nargs="+", default=[])
    parser.add_argument("--output", default=None)
    parser.add_argument("--keywords", default="")
    parser.add_argument("--match-all", action="store_true")
    parser.add_argument("--all-common", action="store_true")
    parser.add_argument("--meta-output", default=None)
    parser.add_argument("--both-browsers", action="store_true")
    args = parser.parse_args()
    merge_and_filter(
        inputs=args.inputs,
        output=args.output,
        keywords_raw=args.keywords,
        match_all=args.match_all,
        meta_output=args.meta_output,
        both_browsers=args.both_browsers,
        all_common=args.all_common,
    )
