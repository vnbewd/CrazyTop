# Lưu thành: D:\JARVIS_AI\modules\github_agent.py
"""Công cụ đọc và kiểm tra repository GitHub cho CrazyTop qua GitHub REST API."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests

try:
    import config as _config
except ImportError:
    _config = None


DEFAULT_API_BASE = "https://api.github.com"
DEFAULT_MAX_CHARS = 12000


def _redact(text: str) -> str:
    if _config and hasattr(_config, "redact"):
        return _config.redact(text)
    return text


def _load_env_file_fallback() -> dict[str, str]:
    env_map: dict[str, str] = {}
    base_dir = getattr(_config, "BASE_DIR", Path(__file__).resolve().parent.parent)
    env_path = Path(base_dir) / ".env"
    if not env_path.is_file():
        return env_map
    for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            env_map[key] = val
    return env_map


def _get_github_settings() -> tuple[str, str]:
    fallback = _load_env_file_fallback()
    token = (os.getenv("GITHUB_TOKEN") or fallback.get("GITHUB_TOKEN") or "").strip()
    repo = (os.getenv("GITHUB_REPO") or fallback.get("GITHUB_REPO") or "vnbewd/CrazyTop").strip()
    return token, repo


def _api_headers(token: str) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "CrazyTop-Agent/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _request_json(url: str, token: str, params: dict[str, Any] | None = None, timeout: int = 20) -> tuple[bool, Any, str]:
    try:
        resp = requests.get(url, headers=_api_headers(token), params=params, timeout=timeout)
    except requests.RequestException as exc:
        return False, None, _redact(f"Lỗi kết nối GitHub API: {exc}")

    try:
        payload = resp.json()
    except ValueError:
        payload = None

    if resp.status_code >= 400:
        msg = ""
        if isinstance(payload, dict):
            msg = str(payload.get("message") or "").strip()
        if not msg:
            msg = f"HTTP {resp.status_code}"
        return False, None, _redact(f"GitHub API lỗi ({resp.status_code}): {msg}")

    return True, payload, ""


def github_list_files(path: str = "", ref: str = "main", limit: int = 100) -> str:
    """Liệt kê file và thư mục tại đường dẫn `path` trên nhánh `ref` của repo GitHub."""
    token, repo = _get_github_settings()
    if not token:
        return json.dumps({"ok": False, "error": "Thiếu GITHUB_TOKEN trong .env"}, ensure_ascii=False)
    if not repo or "/" not in repo:
        return json.dumps({"ok": False, "error": "Thiếu hoặc sai GITHUB_REPO (dạng owner/repo)"}, ensure_ascii=False)

    clean_path = (path or "").strip().strip("/")
    encoded_path = quote(clean_path, safe="/") if clean_path else ""
    url = f"{DEFAULT_API_BASE}/repos/{repo}/contents/{encoded_path}" if encoded_path else f"{DEFAULT_API_BASE}/repos/{repo}/contents"

    ok, payload, err = _request_json(url, token, params={"ref": (ref or "main").strip()})
    if not ok:
        return json.dumps({"ok": False, "error": err, "repo": repo, "path": clean_path}, ensure_ascii=False)

    if isinstance(payload, dict):
        items = [{
            "name": payload.get("name"),
            "path": payload.get("path"),
            "type": payload.get("type"),
            "size": payload.get("size"),
        }]
        return json.dumps({"ok": True, "repo": repo, "path": clean_path, "ref": ref, "items": items}, ensure_ascii=False)

    if not isinstance(payload, list):
        return json.dumps({"ok": False, "error": "Dữ liệu trả về từ GitHub không hợp lệ"}, ensure_ascii=False)

    max_items = max(1, min(int(limit or 100), 200))
    items: list[dict[str, Any]] = []
    for entry in payload[:max_items]:
        items.append({
            "name": entry.get("name"),
            "path": entry.get("path"),
            "type": entry.get("type"),
            "size": entry.get("size"),
        })

    return json.dumps({
        "ok": True,
        "repo": repo,
        "path": clean_path,
        "ref": ref,
        "count": len(items),
        "truncated_by_limit": len(payload) > max_items,
        "items": items,
    }, ensure_ascii=False)


def github_read_file(path: str, ref: str = "main", max_chars: int = DEFAULT_MAX_CHARS) -> str:
    """Đọc nội dung 1 file từ repo GitHub (giữ nguyên thụt dòng gốc của file)."""
    token, repo = _get_github_settings()
    if not token:
        return json.dumps({"ok": False, "error": "Thiếu GITHUB_TOKEN trong .env"}, ensure_ascii=False)
    if not repo or "/" not in repo:
        return json.dumps({"ok": False, "error": "Thiếu hoặc sai GITHUB_REPO (dạng owner/repo)"}, ensure_ascii=False)

    clean_path = (path or "").strip().strip("/")
    if not clean_path:
        return json.dumps({"ok": False, "error": "Thiếu đường dẫn file (path)"}, ensure_ascii=False)

    encoded_path = quote(clean_path, safe="/")
    url = f"{DEFAULT_API_BASE}/repos/{repo}/contents/{encoded_path}"
    ok, payload, err = _request_json(url, token, params={"ref": (ref or "main").strip()})
    if not ok:
        return json.dumps({"ok": False, "error": err, "repo": repo, "path": clean_path}, ensure_ascii=False)

    if not isinstance(payload, dict) or payload.get("type") != "file":
        return json.dumps({"ok": False, "error": f"'{clean_path}' không phải là file"}, ensure_ascii=False)

    b64_raw = payload.get("content") or ""
    encoding = payload.get("encoding") or "base64"
    if encoding != "base64" or not b64_raw:
        return json.dumps({"ok": False, "error": f"Không hỗ trợ encoding '{encoding}' cho file '{clean_path}'"}, ensure_ascii=False)

    try:
        raw_bytes = base64.b64decode(b64_raw)
        content = raw_bytes.decode("utf-8", errors="replace")
    except Exception as exc:
        return json.dumps({"ok": False, "error": _redact(f"Lỗi giải mã nội dung file: {exc}")}, ensure_ascii=False)

    limit_chars = max(500, min(int(max_chars or DEFAULT_MAX_CHARS), 100000))
    truncated = len(content) > limit_chars
    if truncated:
        content = content[:limit_chars]

    return json.dumps({
        "ok": True,
        "repo": repo,
        "path": payload.get("path") or clean_path,
        "ref": ref,
        "size": payload.get("size"),
        "sha": payload.get("sha"),
        "truncated": truncated,
        "total_chars": len(raw_bytes.decode("utf-8", errors="replace")),
        "content": content,
    }, ensure_ascii=False)


def github_recent_commits(limit: int = 5, ref: str = "main") -> str:
    """Xem danh sách các commit gần nhất trên nhánh `ref` của repo GitHub."""
    token, repo = _get_github_settings()
    if not token:
        return json.dumps({"ok": False, "error": "Thiếu GITHUB_TOKEN trong .env"}, ensure_ascii=False)
    if not repo or "/" not in repo:
        return json.dumps({"ok": False, "error": "Thiếu hoặc sai GITHUB_REPO (dạng owner/repo)"}, ensure_ascii=False)

    max_commits = max(1, min(int(limit or 5), 30))
    url = f"{DEFAULT_API_BASE}/repos/{repo}/commits"
    ok, payload, err = _request_json(url, token, params={"sha": (ref or "main").strip(), "per_page": max_commits})
    if not ok:
        return json.dumps({"ok": False, "error": err, "repo": repo, "ref": ref}, ensure_ascii=False)

    if not isinstance(payload, list):
        return json.dumps({"ok": False, "error": "Phản hồi commits từ GitHub không hợp lệ"}, ensure_ascii=False)

    commits: list[dict[str, Any]] = []
    for item in payload[:max_commits]:
        commit_obj = item.get("commit") or {}
        author_obj = commit_obj.get("author") or {}
        full_msg = str(commit_obj.get("message") or "").strip()
        first_line = full_msg.splitlines()[0] if full_msg else ""
        commits.append({
            "sha": str(item.get("sha") or "")[:8],
            "message": first_line,
            "author": author_obj.get("name"),
            "date": author_obj.get("date"),
            "url": item.get("html_url"),
        })

    return json.dumps({
        "ok": True,
        "repo": repo,
        "ref": ref,
        "count": len(commits),
        "commits": commits,
    }, ensure_ascii=False)
