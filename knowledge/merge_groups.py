import argparse
import re
import sys
from pathlib import Path

sys.stdin.reconfigure(encoding="utf-8")
sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent


def normalize_link(line: str) -> str | None:
    clean = line.strip().split("?")[0].split("#")[0]
    if not clean or clean.startswith("#"):
        return None
    m = re.match(r"^https?://(?:www\.|m\.|web\.)?facebook\.com/groups/([^/]+)/?$", clean)
    if not m:
        return None
    slug = m.group(1).strip()
    if not slug:
        return None
    return f"https://www.facebook.com/groups/{slug}/"


def main():
    parser = argparse.ArgumentParser(description="Gộp nhiều file link nhóm txt và loại bỏ link trùng")
    parser.add_argument("inputs", nargs="+", help="Các file txt nguồn, ví dụ: joined_groups.txt unjoined_groups.txt")
    parser.add_argument("--out", default="merged_groups.txt", help="File txt đầu ra sau khi gộp & lọc trùng")
    args = parser.parse_args()

    merged: list[str] = []
    seen: set[str] = set()
    total_raw = 0

    for item in args.inputs:
        p = Path(item)
        if not p.is_absolute():
            p = ROOT / p
        if not p.exists():
            print(f"[MERGE] Bỏ qua (không tìm thấy file): {p}")
            continue

        with open(p, "r", encoding="utf-8") as f:
            for line in f:
                norm = normalize_link(line)
                if not norm:
                    continue
                total_raw += 1
                if norm not in seen:
                    seen.add(norm)
                    merged.append(norm)

    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = ROOT / out_path

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        for url in merged:
            f.write(url + "\n")

    print(f"[MERGE] Tổng link hợp lệ đọc được: {total_raw} | Sau khi lọc trùng: {len(merged)}")
    print(f"[MERGE] Đã lưu vào: {out_path}")


if __name__ == "__main__":
    main()