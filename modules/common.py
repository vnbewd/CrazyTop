"""Hàm dùng chung cho các module nhóm Facebook (trước đây bị chép lặp ở 2-3 file).

Các script trong modules/ chạy trực tiếp bằng `python modules/xxx.py`, nên mỗi script tự thêm
thư mục gốc vào sys.path trước khi `from modules.common import ...`.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYWORDS_FILE = os.environ.get("CRAZYTOP_KEYWORDS_FILE") or os.path.join(ROOT_DIR, "keywords.json")

RESERVED_SLUGS = {"joins", "discover", "feed", "create", "category", "categories", "search"}

# Dùng khi keywords.json không có hoặc hỏng, để hệ thống vẫn chạy.
_DEFAULT_KEYWORD_GROUPS = [
    {
        "name": "bat dong san",
        "anchors": ["bds", "bất động sản", "nhà đất", "đất nền", "chung cư", "căn hộ"],
        "terms": [
            "bất động sản", "bds", "nhà đất", "đất nền", "đất thổ cư", "căn hộ", "chung cư",
            "biệt thự", "nhà phố", "cho thuê nhà", "cho thuê", "mua bán nhà", "môi giới", "dự án",
            "muabanre", "raovat", "hải phòng",
        ],
    }
]


def normalize_text(text: str) -> str:
    """Bỏ dấu tiếng Việt, hạ chữ thường, giữ chữ-số-khoảng trắng."""
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u0111", "d").replace("\u0110", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^a-z0-9\s]+", " ", text.lower())
    return re.sub(r"\s+", " ", text).strip()


def clean_group_url(href: str) -> str | None:
    """Chuẩn hóa link nhóm Facebook về dạng https://www.facebook.com/groups/<slug>/ (hoặc None)."""
    if not href or "/groups/" not in href:
        return None
    full_url = href if href.startswith("http") else f"https://www.facebook.com{href}"
    full_url = full_url.split("?")[0].split("#")[0]
    m = re.match(r"^(https?://(?:www\.|m\.)?facebook\.com/groups/[^/]+)", full_url)
    if not m:
        return None
    base = m.group(1).replace("://m.facebook.com/", "://www.facebook.com/").lower()
    slug = base.rstrip("/").split("/")[-1]
    if slug in RESERVED_SLUGS:
        return None
    if not base.endswith("/"):
        base += "/"
    return base


def load_urls_from_file(file_path: str) -> list[str]:
    """Đọc file link nhóm, chuẩn hóa, bỏ trùng, giữ thứ tự."""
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


def browser_slug(browser_name: str) -> str:
    b = (browser_name or "chrome").strip().lower()
    if b in {"coccoc", "cốc cốc", "coc coc"}:
        return "coccoc"
    return "chrome"


def get_profile_dir(browser_name: str) -> str:
    b = browser_slug(browser_name)
    profiles_root = os.path.join(ROOT_DIR, "profiles")
    names = ["coccoc", "coccoc_profile"] if b == "coccoc" else ["chrome", "chrome_profile"]
    for candidate in names:
        p = os.path.join(profiles_root, candidate)
        if os.path.isdir(p):
            return p
    return os.path.join(profiles_root, names[0])


def get_executable_path(browser_name: str) -> str | None:
    if browser_slug(browser_name) == "coccoc":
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


# ----------------------------------------------------------------- từ khóa mở rộng
def load_keyword_groups(path: str | None = None) -> list[dict]:
    """Đọc keywords.json; lỗi hoặc thiếu file thì dùng bộ mặc định. Đọc lại mỗi lần gọi (file nhỏ)."""
    target = path or KEYWORDS_FILE
    try:
        with open(target, "r", encoding="utf-8-sig") as f:
            groups = json.load(f).get("groups", [])
        valid = [g for g in groups if isinstance(g, dict) and g.get("terms")]
        if valid:
            return valid
    except (OSError, ValueError, AttributeError):
        pass
    return _DEFAULT_KEYWORD_GROUPS


def expand_keyword(keyword: str, path: str | None = None) -> list[str]:
    """Nếu keyword là một 'anchor' của nhóm từ khóa nào thì trả về toàn bộ 'terms' (đã bỏ dấu); không thì []."""
    kw = normalize_text(keyword)
    if not kw:
        return []
    for group in load_keyword_groups(path):
        anchors = {normalize_text(a) for a in group.get("anchors", [])}
        if kw in anchors:
            seen: list[str] = []
            for term in group.get("terms", []):
                t = normalize_text(term)
                if t and t not in seen:
                    seen.append(t)
            return seen
    return []
