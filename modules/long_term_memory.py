from __future__ import annotations

import logging
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = BASE_DIR / "knowledge"
DB_PATH = BASE_DIR / "data" / "crazytop_memory.db"
LOG_PATH = BASE_DIR / "logs" / "long_term_memory.log"

# Token bot Telegram dạng 123456789:AAA... - tuyệt đối không đưa vào chỉ mục/ngữ cảnh LLM
_SECRET_RE = re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")

SUPPORTED_EXTS = {".md", ".txt", ".json", ".csv", ".log", ".py", ".ps1", ".bat"}
MAX_FILE_BYTES = 2 * 1024 * 1024

os.makedirs(DB_PATH.parent, exist_ok=True)
os.makedirs(LOG_PATH.parent, exist_ok=True)

log = logging.getLogger("crazytop.ltm")
if not log.handlers:
    log.setLevel(logging.INFO)
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(fh)

_LOCK = threading.RLock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def _tokenize_vi(text: str) -> str:
    """Chuyển văn bản về chữ thường và giữ từ khóa tiếng Việt/ASCII để FTS5 khớp tốt hơn."""
    cleaned = re.sub(r"[^\w\s]", " ", (text or "").lower(), flags=re.UNICODE)
    tokens = [tok.strip() for tok in cleaned.split() if len(tok.strip()) >= 1]
    return " ".join(tokens)


def init_fts_db() -> bool:
    """Khởi tạo bảng meta và bảng ảo FTS5 knowledge_fts."""
    with _LOCK:
        try:
            with _connect() as conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS knowledge_files (
                        rel_path TEXT PRIMARY KEY,
                        category TEXT NOT NULL,
                        mtime REAL NOT NULL,
                        size INTEGER NOT NULL,
                        chunk_count INTEGER DEFAULT 0
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
                        rel_path UNINDEXED,
                        category,
                        title,
                        content_norm,
                        content_raw,
                        tokenize = 'unicode61 remove_diacritics 0'
                    );
                    """
                )
                conn.commit()
            return True
        except sqlite3.OperationalError as exc:
            log.error("SQLite hiện tại không hỗ trợ FTS5: %s", exc)
            return False
        except Exception as exc:
            log.exception("Lỗi init_fts_db: %s", exc)
            return False


def _split_chunks(text: str, chunk_size: int = 700, overlap: int = 120) -> list[str]:
    """Chia văn bản dài thành các đoạn ngắn gọn để tránh quá tải ngữ cảnh cho model 3b."""
    normalized = text.replace("\r\n", "\n").strip()
    if not normalized:
        return []
    if len(normalized) <= chunk_size:
        return [normalized]

    chunks: list[str] = []
    start = 0
    step = max(200, chunk_size - overlap)
    n = len(normalized)
    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            para_break = normalized.rfind("\n\n", start + 200, end)
            if para_break != -1:
                end = para_break
        piece = normalized[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= n:
            break
        start = max(start + step, end - overlap) if end - overlap > start else end
    return chunks


def sync_knowledge_index(force: bool = False) -> dict[str, Any]:
    """Quét thư mục knowledge/ và cập nhật chỉ mục FTS5 cho các file mới/đổi."""
    if not init_fts_db():
        return {"ok": False, "indexed_files": 0, "removed_files": 0, "error": "FTS5 không khả dụng"}

    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    current_files: dict[str, Path] = {}

    for root, dirs, files in os.walk(KNOWLEDGE_DIR):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d != "__pycache__"]
        for fname in files:
            fpath = Path(root) / fname
            if fpath.suffix.lower() not in SUPPORTED_EXTS:
                continue
            try:
                if fpath.stat().st_size > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            rel = fpath.relative_to(KNOWLEDGE_DIR).as_posix()
            current_files[rel] = fpath

    indexed_count = 0
    removed_count = 0

    with _LOCK:
        try:
            with _connect() as conn:
                existing_rows = conn.execute(
                    "SELECT rel_path, mtime, size FROM knowledge_files;"
                ).fetchall()
                existing_map = {r["rel_path"]: (float(r["mtime"]), int(r["size"])) for r in existing_rows}

                for rel_path in list(existing_map.keys()):
                    if rel_path not in current_files:
                        conn.execute("DELETE FROM knowledge_fts WHERE rel_path = ?;", (rel_path,))
                        conn.execute("DELETE FROM knowledge_files WHERE rel_path = ?;", (rel_path,))
                        removed_count += 1

                for rel_path, fpath in current_files.items():
                    stat = fpath.stat()
                    mtime = float(stat.st_mtime)
                    size = int(stat.st_size)
                    prev = existing_map.get(rel_path)
                    if not force and prev and abs(prev[0] - mtime) < 1e-6 and prev[1] == size:
                        continue

                    try:
                        raw_text = fpath.read_text(encoding="utf-8", errors="replace")
                    except Exception as exc:
                        log.warning("Không đọc được file tri thức %s: %s", rel_path, exc)
                        continue

                    if _SECRET_RE.search(raw_text):
                        log.warning("Bỏ qua %s: có vẻ chứa token bí mật", rel_path)
                        continue
                    chunks = _split_chunks(raw_text)
                    category = rel_path.split("/")[0] if "/" in rel_path else "general"
                    title = fpath.name

                    conn.execute("DELETE FROM knowledge_fts WHERE rel_path = ?;", (rel_path,))
                    for chunk in chunks:
                        conn.execute(
                            """
                            INSERT INTO knowledge_fts (rel_path, category, title, content_norm, content_raw)
                            VALUES (?, ?, ?, ?, ?);
                            """,
                            (rel_path, category, title, _tokenize_vi(chunk), chunk),
                        )

                    conn.execute(
                        """
                        INSERT INTO knowledge_files (rel_path, category, mtime, size, chunk_count)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(rel_path) DO UPDATE SET
                            category = excluded.category,
                            mtime = excluded.mtime,
                            size = excluded.size,
                            chunk_count = excluded.chunk_count;
                        """,
                        (rel_path, category, mtime, size, len(chunks)),
                    )
                    indexed_count += 1

                conn.commit()
            return {"ok": True, "indexed_files": indexed_count, "removed_files": removed_count}
        except Exception as exc:
            log.exception("Lỗi sync_knowledge_index: %s", exc)
            return {"ok": False, "indexed_files": indexed_count, "removed_files": removed_count, "error": str(exc)}


def _build_fts_query(query: str) -> str:
    """Tạo biểu thức MATCH an toàn cho FTS5 từ câu hỏi tiếng Việt."""
    words = re.findall(r"[\w]+", (query or "").lower(), flags=re.UNICODE)
    stop_words = {
        "la", "là", "gi", "gì", "nao", "nào", "cho", "toi", "tôi", "minh", "mình",
        "ban", "bạn", "ve", "về", "trong", "cua", "của", "va", "và", "hay",
        "nhung", "những", "cac", "các", "mot", "một", "nay", "này", "do", "đó",
        "thi", "thì", "ma", "mà", "di", "đi", "ne", "nhé", "nha", "ạ", "oi", "ơi",
    }
    terms: list[str] = []
    for w in words:
        if len(w) >= 2 and w not in stop_words:
            safe_w = w.replace('"', "")
            terms.append(f'"{safe_w}"')
        if len(terms) >= 8:
            break
    if not terms:
        terms = [f'"{w.replace(chr(34), "")}"' for w in words[:4] if w]
    return " OR ".join(terms)


def search_knowledge_fts(query: str, limit: int = 4, category: str | None = None) -> list[dict[str, Any]]:
    """Truy vấn các đoạn tri thức liên quan nhất bằng SQLite FTS5."""
    if not (query or "").strip():
        return []
    sync_knowledge_index(force=False)
    fts_expr = _build_fts_query(query)
    if not fts_expr:
        return []

    sql = (
        "SELECT rel_path, category, title, content_raw, bm25(knowledge_fts) AS rank "
        "FROM knowledge_fts WHERE knowledge_fts MATCH ? "
    )
    params: list[Any] = [fts_expr]
    if category:
        sql += "AND category = ? "
        params.append(category)
    sql += "ORDER BY rank ASC LIMIT ?;"
    params.append(max(1, min(int(limit or 4), 10)))

    with _LOCK:
        try:
            with _connect() as conn:
                rows = conn.execute(sql, params).fetchall()
                return [
                    {
                        "rel_path": r["rel_path"],
                        "category": r["category"],
                        "title": r["title"],
                        "content": r["content_raw"],
                        "rank": float(r["rank"] or 0.0),
                    }
                    for r in rows
                ]
        except Exception as exc:
            log.warning("FTS5 search fallback do lỗi cú pháp/chỉ mục (%s): %s", fts_expr, exc)
            return _fallback_like_search(query, limit=limit, category=category)


def _fallback_like_search(query: str, limit: int = 4, category: str | None = None) -> list[dict[str, Any]]:
    """Dự phòng tìm kiếm LIKE nếu FTS5 gặp ký tự đặc biệt."""
    tokens = [t for t in re.findall(r"[\w]+", (query or "").lower(), flags=re.UNICODE) if len(t) >= 2][:4]
    if not tokens:
        return []
    clauses = []
    params: list[Any] = []
    for tok in tokens:
        clauses.append("content_norm LIKE ?")
        params.append(f"%{tok}%")
    sql = "SELECT rel_path, category, title, content_raw FROM knowledge_fts WHERE (" + " OR ".join(clauses) + ") "
    if category:
        sql += "AND category = ? "
        params.append(category)
    sql += "LIMIT ?;"
    params.append(max(1, min(int(limit or 4), 10)))

    with _LOCK:
        try:
            with _connect() as conn:
                rows = conn.execute(sql, params).fetchall()
                return [
                    {
                        "rel_path": r["rel_path"],
                        "category": r["category"],
                        "title": r["title"],
                        "content": r["content_raw"],
                        "rank": 0.0,
                    }
                    for r in rows
                ]
        except Exception as exc:
            log.exception("Lỗi _fallback_like_search: %s", exc)
            return []


def format_long_term_memory(query: str, limit: int = 4, max_total_chars: int = 2400) -> str:
    """Trả về chuỗi ngữ cảnh tri thức liên quan nhất để nhét gọn vào system prompt."""
    hits = search_knowledge_fts(query=query, limit=limit)
    if not hits:
        return ""

    blocks: list[str] = []
    used = 0
    for h in hits:
        snippet = (h.get("content") or "").strip()
        if not snippet:
            continue
        if len(snippet) > 700:
            snippet = snippet[:700] + "..."
        block = f"[{h['rel_path']}]\n{snippet}"
        if used + len(block) + 2 > max_total_chars:
            break
        blocks.append(block)
        used += len(block) + 2

    return "\n\n".join(blocks)
