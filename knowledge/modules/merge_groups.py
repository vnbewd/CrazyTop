import argparse
import os
import re
import unicodedata

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_OUTPUT = os.path.join(ROOT_DIR, "merged_groups.txt")
DEFAULT_INPUTS = [
    os.path.join(ROOT_DIR, "joined_groups.txt"),
    os.path.join(ROOT_DIR, "unjoined_groups.txt"),
]

KEYWORD_SYNONYMS = {
    "bat dong san": ["bds", "nha dat", "dat nen", "can ho", "chung cu", "biet thu", "cho thue nha", "mua ban nha", "hai phong", "muabanre", "raovat"],
    "bds": ["bat dong san", "nha dat", "dat nen", "can ho", "chung cu", "biet thu", "hai phong", "muabanre", "raovat"],
    "nha dat": ["bat dong san", "bds", "dat nen", "can ho", "chung cu", "mua ban nha", "hai phong", "muabanre", "raovat"],
}


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u0111", "d").replace("\u0110", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^a-z0-9\s]+", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def normalize_group_url(raw_line: str) -> str | None:
    line = (raw_line or "").strip()
    if not line or line.startswith("#"):
        return None
    m_url = re.search(r"https?://(?:www\.|m\.|mbasic\.)?facebook\.com/groups/[^/?#&\s]+", line, flags=re.IGNORECASE)
    if m_url:
        base = m_url.group(0)
        base = re.sub(r"^http://", "https://", base, flags=re.IGNORECASE)
        base = re.sub(r"://(?:m|mbasic)\.facebook\.com/", "://www.facebook.com/", base, flags=re.IGNORECASE)
        base = base.rstrip("/").lower()
        slug = base.split("/")[-1]
        if slug in {"joins", "discover", "feed", "create", "category", "categories", "search"}:
            return None
        return base + "/"
    if re.fullmatch(r"[A-Za-z0-9._-]+", line):
        if line.lower() in {"joins", "discover", "feed", "create", "category", "categories", "search"}:
            return None
        return f"https://www.facebook.com/groups/{line.lower()}/"
    return None


def matches_keyword(group_url: str, keyword: str, strict_keyword: bool = False) -> bool:
    if not keyword or keyword.strip().lower() in {"", "(tat ca)", "tat ca", "all"}:
        return True
    slug = group_url.rstrip("/").split("/")[-1]
    if slug.isdigit() and not strict_keyword:
        return True
    kw_norm = normalize_text(keyword)
    if not kw_norm:
        return True
    # Check both normalized spaces and compact slug (for joined slugs like muabanre)
    url_spaced = normalize_text(group_url)
    url_compact = re.sub(r"[^a-z0-9]+", "", group_url.lower())
    tokens = [tok for tok in kw_norm.split(" ") if tok]
    if all(tok in url_spaced for tok in tokens):
        return True
    for syn in KEYWORD_SYNONYMS.get(kw_norm, []):
        syn_compact = syn.replace(" ", "")
        if syn in url_spaced or (syn_compact and syn_compact in url_compact):
            return True
    return False


def merge_group_files(input_files: list[str], output_file: str, keyword: str = "", strict_keyword: bool = False) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    total_raw = 0
    invalid_count = 0
    dup_count = 0
    filtered_out = 0

    for fpath in input_files:
        if not fpath or not os.path.exists(fpath):
            continue
        with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                total_raw += 1
                norm_url = normalize_group_url(stripped)
                if not norm_url:
                    invalid_count += 1
                    continue
                if norm_url in seen:
                    dup_count += 1
                    continue
                if not matches_keyword(norm_url, keyword, strict_keyword=strict_keyword):
                    filtered_out += 1
                    continue
                seen.add(norm_url)
                merged.append(norm_url)

    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    with open(output_file, "w", encoding="utf-8") as f:
        for u in merged:
            f.write(u + "\n")

    print(f"[merge_groups] ROOT_DIR = {ROOT_DIR}")
    print(f"[merge_groups] Đọc {total_raw} dòng -> trùng {dup_count}, không hợp lệ {invalid_count}, lệch từ khóa {filtered_out}")
    print(f"[merge_groups] Đã lưu {len(merged)} link nhóm sạch vào {output_file}")
    return merged


def parse_args():
    parser = argparse.ArgumentParser(description="Gộp và chuẩn hóa/lọc trùng danh sách link nhóm Facebook")
    parser.add_argument("--inputs", nargs="*", default=DEFAULT_INPUTS, help="Danh sách file .txt đầu vào")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="File .txt xuất kết quả")
    parser.add_argument("--keyword", default="", help="Từ khóa lọc slug nhóm (không loại ID số trừ khi bật --strict-keyword)")
    parser.add_argument("--strict-keyword", action="store_true", help="Loại cả nhóm dùng ID số nếu URL không khớp từ khóa")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    merge_group_files(args.inputs, args.output, args.keyword, strict_keyword=args.strict_keyword)
