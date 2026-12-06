from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any

BASE_DIR = Path(os.environ.get("CRAZYTOP_BASE_DIR", r"D:\JARVIS_AI"))
KNOWLEDGE_DIR = BASE_DIR / "knowledge"
CACHE_DB_PATH = BASE_DIR / "data" / "semantic_cache.sqlite"

SUPPORTED_EXTS = {".md", ".txt", ".json", ".csv", ".log"}
SKIP_DIRS = {".git", "__pycache__", "venv", ".venv", "node_modules", "downloads", "logs"}

VI_STOPWORDS = {
    "là", "của", "và", "có", "trong", "cho", "với", "những", "các", "một",
    "này", "đó", "tôi", "bạn", "hãy", "về", "khi", "để", "được", "không",
    "như", "thì", "mà", "ở", "từ", "đến", "lại", "nên", "vì", "nếu", "đã",
    "đang", "sẽ", "cũng", "rất", "hơn", "nhất", "cái", "con", "người", "việc",
    "la", "cua", "va", "co", "trong", "cho", "voi", "nhung", "cac", "mot",
    "nay", "do", "toi", "ban", "hay", "ve", "khi", "de", "duoc", "khong",
}


def _normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").lower()
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _strip_accents(text: str) -> str:
    text = _normalize_text(text).replace("đ", "d")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def _tokenize(text: str, include_unaccented: bool = True) -> list[str]:
    norm = _normalize_text(text)
    raw_tokens = re.findall(
        r"[0-9a-zàáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ_]{2,}",
        norm,
    )
    tokens: list[str] = []
    for tok in raw_tokens:
        if tok in VI_STOPWORDS:
            continue
        tokens.append(tok)
        if include_unaccented:
            no_acc = _strip_accents(tok)
            if no_acc and no_acc != tok and no_acc not in VI_STOPWORDS:
                tokens.append(no_acc)
    return tokens


def _chunk_text(text: str, chunk_size: int = 500, overlap: int = 80) -> list[str]:
    clean = re.sub(r"\r\n", "\n", text or "").strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]

    chunks: list[str] = []
    start = 0
    step = max(100, chunk_size - overlap)
    n = len(clean)
    while start < n:
        end = min(n, start + chunk_size)
        if end < n:
            cut = max(
                clean.rfind("\n", start + step // 2, end),
                clean.rfind(". ", start + step // 2, end),
                clean.rfind("! ", start + step // 2, end),
                clean.rfind("? ", start + step // 2, end),
            )
            if cut != -1 and cut > start:
                end = cut + 1
        seg = clean[start:end].strip()
        if seg:
            chunks.append(seg)
        if end >= n:
            break
        start += step
    return chunks


def _collect_source_files(root_dir: Path = KNOWLEDGE_DIR) -> list[Path]:
    if not root_dir.exists() or not root_dir.is_dir():
        return []
    files: list[Path] = []
    for current_root, dirs, filenames in os.walk(root_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fname in sorted(filenames):
            p = Path(current_root) / fname
            if p.suffix.lower() in SUPPORTED_EXTS:
                files.append(p)
    return files


class LightweightSemanticIndex:
    """Chỉ mục tìm kiếm kết hợp từ khóa + TF-IDF cosine nhẹ (tối ưu tiếng Việt có dấu & không dấu)."""

    def __init__(self, knowledge_dir: Path = KNOWLEDGE_DIR, db_path: Path = CACHE_DB_PATH):
        self.knowledge_dir = Path(knowledge_dir)
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS doc_files (
                    file_path TEXT PRIMARY KEY,
                    mtime REAL NOT NULL,
                    size INTEGER NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    file_path TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    norm_content TEXT NOT NULL,
                    tf_json TEXT NOT NULL,
                    token_count INTEGER NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_file ON chunks(file_path)")
            conn.commit()

    def sync(self, force: bool = False) -> dict[str, Any]:
        files = _collect_source_files(self.knowledge_dir)
        current_map: dict[str, tuple[float, int]] = {}
        for p in files:
            try:
                st = p.stat()
                current_map[str(p.resolve())] = (st.st_mtime, st.st_size)
            except OSError:
                continue

        updated_files = 0
        removed_files = 0

        with self._connect() as conn:
            existing_rows = conn.execute("SELECT file_path, mtime, size FROM doc_files").fetchall()
            existing_map = {r["file_path"]: (r["mtime"], r["size"]) for r in existing_rows}

            if force:
                conn.execute("DELETE FROM chunks")
                conn.execute("DELETE FROM doc_files")
                existing_map = {}

            for fpath, (mtime, size) in current_map.items():
                prev = existing_map.get(fpath)
                if prev is not None and abs(prev[0] - mtime) < 1e-6 and prev[1] == size:
                    continue

                try:
                    raw_text = Path(fpath).read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue

                conn.execute("DELETE FROM chunks WHERE file_path = ?", (fpath,))
                pieces = _chunk_text(raw_text, chunk_size=500, overlap=80)
                try:
                    rel_path = str(Path(fpath).relative_to(self.knowledge_dir.resolve()))
                except ValueError:
                    rel_path = Path(fpath).name

                for idx, piece in enumerate(pieces):
                    tokens = _tokenize(piece, include_unaccented=True)
                    if not tokens:
                        continue
                    tf: dict[str, int] = {}
                    for tok in tokens:
                        tf[tok] = tf.get(tok, 0) + 1
                    conn.execute(
                        """
                        INSERT INTO chunks (file_path, rel_path, chunk_index, content, norm_content, tf_json, token_count)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            fpath,
                            rel_path,
                            idx,
                            piece,
                            _strip_accents(piece),
                            json.dumps(tf, ensure_ascii=False),
                            len(tokens),
                        ),
                    )

                conn.execute(
                    """
                    INSERT OR REPLACE INTO doc_files (file_path, mtime, size)
                    VALUES (?, ?, ?)
                    """,
                    (fpath, mtime, size),
                )
                updated_files += 1

            for old_path in set(existing_map.keys()) - set(current_map.keys()):
                conn.execute("DELETE FROM chunks WHERE file_path = ?", (old_path,))
                conn.execute("DELETE FROM doc_files WHERE file_path = ?", (old_path,))
                removed_files += 1

            conn.commit()
            total_chunks = conn.execute("SELECT COUNT(*) AS cnt FROM chunks").fetchone()["cnt"]

        return {
            "ok": True,
            "updated_files": updated_files,
            "removed_files": removed_files,
            "total_chunks": total_chunks,
        }

    def search(self, query: str, top_k: int = 4, auto_sync: bool = True) -> list[dict[str, Any]]:
        if auto_sync:
            self.sync(force=False)

        q_tokens = _tokenize(query, include_unaccented=True)
        q_norm = _strip_accents(query)
        if not q_tokens and not q_norm:
            return []

        q_tf: dict[str, int] = {}
        for tok in q_tokens:
            q_tf[tok] = q_tf.get(tok, 0) + 1

        with self._connect() as conn:
            rows = conn.execute(
                "SELECT rel_path, chunk_index, content, norm_content, tf_json, token_count FROM chunks"
            ).fetchall()

        if not rows:
            return []

        num_docs = len(rows)
        df: dict[str, int] = {}
        parsed_rows: list[dict[str, Any]] = []

        for r in rows:
            try:
                tf_map = json.loads(r["tf_json"]) if r["tf_json"] else {}
            except json.JSONDecodeError:
                tf_map = {}
            for tok in set(tf_map.keys()):
                df[tok] = df.get(tok, 0) + 1
            parsed_rows.append(
                {
                    "rel_path": r["rel_path"],
                    "chunk_index": r["chunk_index"],
                    "content": r["content"],
                    "norm_content": r["norm_content"],
                    "tf": tf_map,
                    "token_count": max(1, int(r["token_count"] or 1)),
                }
            )

        q_weights: dict[str, float] = {}
        for tok, cnt in q_tf.items():
            idf = math.log((1.0 + num_docs) / (1.0 + df.get(tok, 0))) + 1.0
            q_weights[tok] = (1.0 + math.log(cnt)) * idf
        q_norm_len = math.sqrt(sum(w * w for w in q_weights.values())) or 1.0

        scored: list[tuple[float, dict[str, Any]]] = []
        for item in parsed_rows:
            doc_tf = item["tf"]
            dot = 0.0
            doc_sq = 0.0
            matched_terms = 0

            for tok, weight in q_weights.items():
                c = doc_tf.get(tok, 0)
                if c > 0:
                    matched_terms += 1
                    idf = math.log((1.0 + num_docs) / (1.0 + df.get(tok, 0))) + 1.0
                    doc_w = (1.0 + math.log(c)) * idf
                    dot += weight * doc_w

            for tok, c in doc_tf.items():
                idf = math.log((1.0 + num_docs) / (1.0 + df.get(tok, 0))) + 1.0
                doc_w = (1.0 + math.log(c)) * idf
                doc_sq += doc_w * doc_w

            cosine_sim = dot / (q_norm_len * (math.sqrt(doc_sq) or 1.0))

            phrase_bonus = 0.0
            if len(q_norm) >= 4 and q_norm in item["norm_content"]:
                phrase_bonus += 0.35
            coverage_bonus = 0.08 * matched_terms

            score = cosine_sim + phrase_bonus + coverage_bonus
            if score > 0.03:
                scored.append((score, item))

        scored.sort(key=lambda x: x[0], reverse=True)

        # Chống lặp đoạn trùng nội dung (nếu có file trùng thư mục)
        results: list[dict[str, Any]] = []
        seen_hashes: set[str] = set()
        for score, item in scored:
            content_hash = hashlib.md5(item["norm_content"].encode("utf-8", errors="ignore")).hexdigest()
            if content_hash in seen_hashes:
                continue
            seen_hashes.add(content_hash)
            results.append(
                {
                    "source": item["rel_path"],
                    "chunk_index": item["chunk_index"],
                    "score": round(score, 4),
                    "content": item["content"],
                }
            )
            if len(results) >= max(1, top_k):
                break
        return results


_DEFAULT_INDEX: LightweightSemanticIndex | None = None


def get_semantic_index() -> LightweightSemanticIndex:
    global _DEFAULT_INDEX
    if _DEFAULT_INDEX is None:
        _DEFAULT_INDEX = LightweightSemanticIndex()
    return _DEFAULT_INDEX


def format_semantic_context(query: str, top_k: int = 4, max_chars: int = 2000) -> str:
    """Trả về chuỗi ngữ cảnh ngắn gọn để nhét vào prompt của qwen2.5:3b."""
    hits = get_semantic_index().search(query, top_k=top_k, auto_sync=True)
    if not hits:
        return ""

    lines: list[str] = ["[Ngữ cảnh tri thức liên quan]"]
    used = len(lines[0])
    for h in hits:
        block = f"- ({h['source']} #{h['chunk_index'] + 1}): {h['content']}"
        if used + len(block) + 1 > max_chars:
            remain = max_chars - used - 20
            if remain > 80:
                lines.append(block[:remain].rstrip() + "...")
            break
        lines.append(block)
        used += len(block) + 1
    return "\n".join(lines)


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    query_text = " ".join(sys.argv[1:]).strip()
    idx = get_semantic_index()
    sync_info = idx.sync(force=True)
    print(f"[SemanticIndex] Đồng bộ: {sync_info}")

    if not query_text:
        print("Cách dùng: python modules/semantic_memory.py \"câu hỏi hoặc từ khóa cần tìm\"")
        sys.exit(0)

    context_out = format_semantic_context(query_text, top_k=4, max_chars=2000)
    if context_out:
        print("\n" + context_out)
    else:
        print("\n(Không tìm thấy đoạn tri thức nào khớp với truy vấn.)")