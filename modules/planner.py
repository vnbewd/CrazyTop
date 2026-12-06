from __future__ import annotations

import re
from typing import Callable


# Từ nối tách các vế trong 1 câu lệnh phức tạp
_SPLIT_PATTERN = re.compile(
    r"\s*(?:,|;|\brồi\b|\bsau đó\b|\bxong\b|\btiếp theo\b|\bvà\b(?=\s*(?:tìm|lấy|quét|lọc|gộp|đăng|post|tham gia|join)))\s*",
    flags=re.IGNORECASE,
)


def split_compound_command(user_input: str) -> list[str]:
    """Tách câu lệnh dài thành các vế hành động tuần tự."""
    raw = (user_input or "").strip()
    if not raw:
        return []
    parts = [p.strip(" .") for p in _SPLIT_PATTERN.split(raw) if p and p.strip(" .")]
    return parts if len(parts) > 1 else [raw]


def build_execution_plan(
    user_input: str,
    tools_map: dict,
    detect_intent_fn: Callable[[str], str],
    plan_intent_fn: Callable[[str, str, dict], list[dict]],
    extract_browser_fn: Callable[[str], str | None],
    extract_keyword_fn: Callable[[str], str | None],
) -> list[dict]:
    """
    Tạo danh sách các bước thực thi tuần tự (JSON plan) từ 1 câu lệnh phức tạp.
    Tự động kế thừa browser/keyword từ vế trước nếu vế sau không nhắc lại.
    """
    clauses = split_compound_command(user_input)
    full_plan: list[dict] = []

    last_browser = extract_browser_fn(user_input)
    last_keyword = extract_keyword_fn(user_input)

    for idx, clause in enumerate(clauses, start=1):
        intent = detect_intent_fn(clause)
        if intent == "CHAT":
            continue

        # Kế thừa ngữ cảnh (trình duyệt / từ khóa) nếu vế sau viết tắt
        enriched_clause = clause
        if not extract_browser_fn(clause) and last_browser:
            enriched_clause += f" trên {last_browser}"
        if not extract_keyword_fn(clause) and last_keyword and intent in {"FIND_JOINED", "FIND_UNJOINED", "MERGE_GROUPS", "POST_FB"}:
            enriched_clause += f" từ khóa {last_keyword}"

        steps = plan_intent_fn(intent, enriched_clause, tools_map)
        for step in steps:
            step_copy = dict(step)
            step_copy["step_index"] = len(full_plan) + 1
            step_copy["clause"] = clause
            step_copy["intent"] = intent
            full_plan.append(step_copy)

        # Cập nhật ngữ cảnh cho vế kế tiếp
        last_browser = extract_browser_fn(clause) or last_browser
        last_keyword = extract_keyword_fn(clause) or last_keyword

    return full_plan