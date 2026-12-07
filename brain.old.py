import json
import os
import re
import sys
import subprocess
import traceback
from datetime import datetime
import requests
import config  # noqa: F401 (nạp .env trước khi đọc biến môi trường bên dưới)
from knowledge_loader import load_tools_index, load_text_knowledge

try:
    from tools import TOOLS, TOOL_SCHEMAS, format_memory_context
except ImportError:
    TOOLS = {}
    TOOL_SCHEMAS = []

    def format_memory_context(limit: int = 10) -> str:
        return "Chưa nạp được module tools.py."

try:
    from modules.task_manager import (
        init_db as init_task_db,
        record_task as record_sqlite_task,
        update_task_status as update_sqlite_task_status,
        format_recent_tasks,
    )
except ImportError:
    def init_task_db():
        return None

    def record_sqlite_task(title: str, intent: str = "RUN", status: str = "queued", detail: str = "", job_key: str = "") -> int:
        return -1

    def update_sqlite_task_status(run_id: int | None, status: str, detail: str = "") -> None:
        return None

    def format_recent_tasks(limit: int = 8) -> str:
        return ""

try:
    from modules.long_term_memory import (
        init_fts_db,
        sync_knowledge_index,
        format_long_term_memory,
    )
except ImportError:
    def init_fts_db() -> bool:
        return False

    def sync_knowledge_index(force: bool = False) -> dict:
        return {"ok": False}

    def format_long_term_memory(query: str, limit: int = 4, max_total_chars: int = 2400) -> str:
        return ""

try:
    from modules.semantic_memory import (
        get_semantic_index,
        format_semantic_context,
    )
except ImportError:
    def get_semantic_index():
        return None

    def format_semantic_context(query: str, top_k: int = 4, max_chars: int = 2000) -> str:
        return ""

try:
    from modules.planner import build_execution_plan
except ImportError:
    def build_execution_plan(user_input, tools_map, detect_intent_fn, plan_intent_fn, extract_browser_fn, extract_keyword_fn):
        intent = detect_intent_fn(user_input)
        return plan_intent_fn(intent, user_input, tools_map) if intent != "CHAT" else []

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "logs")
ERROR_LOG = os.path.join(LOGS_DIR, "error.log")
PYTHON_EXE = os.path.join(BASE_DIR, "venv", "Scripts", "python.exe")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")  # 3b: phản hồi nhanh (xem HANDOFF)
MAX_AGENT_STEPS = 5

init_task_db()
init_fts_db()


def log_error(message: str):
    os.makedirs(LOGS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(ERROR_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


def extract_video_urls(text: str) -> list[str]:
    if not text:
        return []
    video_pattern = r"(https?://(?:www\.|m\.|web\.|vt\.|vm\.)?(?:facebook\.com|fb\.watch|tiktok\.com|youtube\.com|youtu\.be)/\S+)"
    matches = re.findall(video_pattern, text)
    seen = set()
    urls = []
    for u in matches:
        clean_u = u.rstrip(".,;!?\"')")
        if clean_u not in seen:
            seen.add(clean_u)
            urls.append(clean_u)
    return urls


def extract_video_url(text: str):
    urls = extract_video_urls(text)
    return urls[0] if urls else None


def wants_audio_only(text: str) -> bool:
    t = (text or "").lower()
    keywords = ["tách nhạc", "tải nhạc", "mp3", "âm thanh", "audio", "lấy nhạc", "tách mp3"]
    if any(k in t for k in keywords):
        return True
    if re.search(r"\bnhạc\b", t):
        return True
    return False


def handle_video_download(url: str, audio_only: bool = False):
    try:
        from modules.video_downloader import download_video
        return download_video(url, output_dir=os.path.join(BASE_DIR, "downloads"), audio_only=audio_only)
    except ImportError:
        return {
            "ok": False,
            "file_path": None,
            "message": "Chưa tìm thấy module tải video. Hãy lưu file vào D:\\JARVIS_AI\\modules\\video_downloader.py",
        }
    except Exception as exc:
        log_error(f"Video download error: {exc}\n{traceback.format_exc()}")
        return {
            "ok": False,
            "file_path": None,
            "message": f"Lỗi khi tải: {exc}. Chi tiết đã ghi vào logs/error.log.",
        }


def handle_video_batch(source: str | list[str], audio_only: bool = True, folder_name: str | None = None) -> dict:
    try:
        from modules.video_batch_agent import run_video_batch
        return run_video_batch(
            source=source,
            folder_name=folder_name,
            extract_mp3=audio_only,
        )
    except ImportError:
        return {
            "ok": False,
            "report": "Chưa tìm thấy module xử lý hàng loạt. Hãy lưu file vào D:\\JARVIS_AI\\modules\\video_batch_agent.py",
        }
    except Exception as exc:
        log_error(f"Video batch error: {exc}\n{traceback.format_exc()}")
        return {
            "ok": False,
            "report": f"Lỗi khi tải danh sách video: {exc}. Chi tiết đã ghi vào logs/error.log.",
        }


def extract_number(text: str):
    m = re.search(r"(?:giới hạn|limit|số lượng|tối đa)\s*[:\-]?\s*(\d{1,3})\b", text.lower())
    if m:
        val = int(m.group(1))
        if val > 0:
            return val
    m2 = re.search(r"\b(\d{1,3})\s*(?:nhóm|bài|link)\b", text.lower())
    if m2:
        val = int(m2.group(1))
        if val > 0:
            return val
    return None


def extract_browser(text: str):
    t = text.lower()
    if "cả 2" in t or "both" in t or ("chrome" in t and ("cốc cốc" in t or "coccoc" in t)):
        return "both"
    if "cốc cốc" in t or "coccoc" in t:
        return "coccoc"
    if "chrome" in t:
        return "chrome"
    return None


def extract_content(text: str):
    m = re.search(r'["“](.+?)["”]', text)
    if m:
        return m.group(1).strip()
    m2 = re.search(r"(?:nội dung|content)\s*[:\-]\s*(.+)$", text, flags=re.IGNORECASE)
    if m2:
        return m2.group(1).strip()
    return None


def wants_from_file(text: str) -> bool:
    t = (text or "").lower()
    return any(k in t for k in [
        "danh sách có sẵn",
        "trong danh sách",
        "từ danh sách",
        "file có sẵn",
        "unjoined_groups",
        "unjoined_coccoc",
        "unjoined_chrome",
        "clean_coccoc",
        "clean_chrome",
        "có sẵn",
    ])


def wants_auto_join(text: str) -> bool:
    t = (text or "").lower()
    if wants_from_file(t) and ("tham gia" in t or "join" in t):
        return True
    if any(k in t for k in ["tự tham gia", "tham gia luôn", "tham gia nhóm", "vào nhóm", "join nhóm", "auto join", "auto-join"]):
        return True
    if ("tham gia" in t or "join" in t) and any(k in t for k in ["tìm", "lấy", "quét", "tìm kiếm", "chưa tham gia", "danh sách", "bỏ qua"]):
        return True
    return False


def wants_skip_joined(text: str) -> bool:
    t = (text or "").lower()
    if any(k in t for k in ["không bỏ qua nhóm đã tham gia", "kể cả nhóm đã tham gia", "cho phép nhóm đã tham gia"]):
        return False
    if any(k in t for k in ["bỏ qua", "đã tham gia", "đã vào", "tránh trùng"]):
        return True
    return True


def _clean_keyword(raw_kw: str) -> str | None:
    kw = (raw_kw or "").strip(r' :\-"\u201c\u201d.,!?')
    kw = re.sub(
        r"\s+(?:đã tham gia|chưa tham gia|đã vào|tự tham gia|tham gia luôn|tham gia nhóm|tham gia|danh sách có sẵn|có sẵn|giới hạn|limit|số lượng|tối đa|trên chrome|trên cốc cốc|trên coccoc|chrome|cốc cốc|coccoc)\b.*$",
        "",
        kw,
        flags=re.IGNORECASE,
    ).strip(r" :\-")
    return kw or None


def extract_keyword(text: str):
    if wants_from_file(text):
        return None
    m_quoted = re.search(
        r'(?:từ khóa|keyword|chủ đề|lọc|nhóm)\s+["“](.+?)["”]',
        text,
        flags=re.IGNORECASE,
    )
    if m_quoted:
        cleaned = _clean_keyword(m_quoted.group(1))
        if cleaned:
            return cleaned

    m_explicit = re.search(
        r"(?:từ khóa|keyword|chủ đề|lọc)\s+(.+?)(?:\s+(?:giới hạn|limit|số lượng|tối đa|đã tham gia|chưa tham gia|tự tham gia|tham gia|trình duyệt|chrome|cốc cốc|coccoc)\b.*$)",
        text,
        flags=re.IGNORECASE,
    )
    if m_explicit:
        cleaned = _clean_keyword(m_explicit.group(1))
        if cleaned:
            return cleaned

    m_group_topic = re.search(
        r"(?:nhóm|groups?)\s+(?:về\s+|chủ đề\s+|từ khóa\s+)?(.+?)(?:\s+(?:đã tham gia|chưa tham gia|đã vào|tự tham gia|tham gia|giới hạn|limit|số lượng|tối đa|trên chrome|trên cốc cốc|trên coccoc|chrome|cốc cốc|coccoc)\b.*$)",
        text,
        flags=re.IGNORECASE,
    )
    if m_group_topic:
        cleaned = _clean_keyword(m_group_topic.group(1))
        if cleaned and cleaned.lower() not in {"đã tham gia", "chưa tham gia", "đã vào", "mới", "tất cả", "trong danh sách", "danh sách có sẵn"}:
            return cleaned

    m_before_joined = re.search(
        r"(?:tìm|lấy|quét|tìm kiếm)\s+(?:\d{1,3}\s+)?(.+?)\s+(?:đã tham gia|chưa tham gia|đã vào|tham gia)\b",
        text,
        flags=re.IGNORECASE,
    )
    if m_before_joined:
        cleaned = _clean_keyword(m_before_joined.group(1))
        if cleaned and cleaned.lower() not in {"nhóm", "các nhóm", "nhóm facebook", "groups"}:
            return cleaned

    return None


def detect_intent(user_input: str) -> str:
    urls = extract_video_urls(user_input)
    if len(urls) > 1:
        return "DOWNLOAD_VIDEO_BATCH"
    if len(urls) == 1:
        return "DOWNLOAD_VIDEO"
    text = user_input.lower().strip()
    if any(k in text for k in ["đăng bài", "post fb", "post facebook", "đăng nhóm"]):
        return "POST_FB"
    if any(k in text for k in ["tham gia chung", "chia đôi", "50/50", "50 50", "đồng bộ nhóm"]):
        return "SYNC_SPLIT_50_50"
    if any(k in text for k in ["tự tham gia", "tham gia luôn", "tham gia nhóm", "vào nhóm", "join nhóm", "auto join", "auto-join", "bỏ qua nhóm đã tham gia", "bỏ qua đã tham gia"]):
        return "FIND_UNJOINED"
    mentions_joined = any(k in text for k in ["đã tham gia", "joined", "nhóm đã vào"])
    mentions_skip = any(k in text for k in ["bỏ qua", "chưa tham gia", "unjoined", "tránh trùng"])
    if mentions_joined and not mentions_skip:
        return "FIND_JOINED"
    if "tham gia" in text or "join" in text:
        if any(k in text for k in ["danh sách có sẵn", "trong danh sách", "từ danh sách", "file có sẵn", "có sẵn", "bỏ qua", "chưa tham gia", "tìm", "lấy", "quét"]):
            return "FIND_UNJOINED"
        if not any(k in text for k in ["nhóm đã tham gia", "danh sách nhóm đã tham gia", "đã tham gia"]):
            return "FIND_UNJOINED"
    if any(k in text for k in ["đã tham gia", "joined", "nhóm đã vào"]):
        return "FIND_JOINED"
    if any(k in text for k in ["chưa tham gia", "unjoined", "tìm nhóm", "bỏ qua"]):
        return "FIND_UNJOINED"
    if any(k in text for k in ["gộp nhóm", "merge", "lọc trùng"]):
        return "MERGE_GROUPS"
    return "CHAT"


def build_module_args(intent: str, user_input: str) -> list:
    args = []
    browser = extract_browser(user_input)
    limit = extract_number(user_input)
    content = extract_content(user_input)
    keyword = extract_keyword(user_input)

    if intent == "POST_FB":
        args.extend(["--browser", browser or "chrome"])
        if limit is not None:
            args.extend(["--limit", str(limit)])
        if content:
            args.extend(["--content", content])
        if keyword:
            args.extend(["--keyword", keyword])
    elif intent == "SYNC_SPLIT_50_50":
        if "không tham gia" in user_input.lower() or "chỉ chia" in user_input.lower():
            args.append("--no-join-coccoc")
        if limit is not None:
            args.extend(["--join-limit", str(limit)])
    elif intent == "FIND_JOINED":
        args.extend(["--browser", browser or "chrome"])
        if limit is not None:
            args.extend(["--limit", str(limit)])
        if keyword:
            args.extend(["--keyword", keyword])
    elif intent == "FIND_UNJOINED":
        args.extend(["--browser", browser or "chrome"])
        if limit is not None:
            args.extend(["--limit", str(limit)])
        if keyword:
            args.extend(["--keyword", keyword])
        if wants_from_file(user_input):
            args.append("--from-file")
        if wants_auto_join(user_input):
            args.append("--auto-join")
        if wants_skip_joined(user_input):
            args.append("--skip-joined")
        else:
            args.append("--no-skip-joined")
    elif intent == "MERGE_GROUPS":
        if keyword:
            args.extend(["--keyword", keyword])
    return args


def _format_tools_guide() -> str:
    if not TOOLS:
        return ""
    lines = ["Bạn có các công cụ sau:"]
    for idx, name in enumerate(TOOLS.keys(), start=1):
        desc = ""
        for schema in TOOL_SCHEMAS:
            if schema.get("name") == name:
                desc = f": {schema.get('description', '')}"
                break
        lines.append(f"{idx}. {name}{desc}")
    lines.append(
        "\nMỗi lượt phản hồi, BẮT BUỘC trả về đúng 1 đối tượng JSON:\n"
        '- Gọi công cụ: {"action": "tool", "tool": "tên_tool", "args": {...}}\n'
        '- Trả lời cuối: {"action": "final", "answer": "câu trả lời tiếng Việt"}\n'
        "Quy tắc: Không bịa nội dung tệp khi chưa đọc. Chỉ gọi 1 công cụ mỗi bước."
    )
    return "\n".join(lines)


def build_system_prompt(user_input: str) -> str:
    text = user_input.lower()
    parts = [
        "Bạn là CrazyTop, trợ lý AI cá nhân trên máy Windows (D:\\JARVIS_AI). "
        "Luôn trả lời rõ ràng, thực tế và 100% bằng tiếng Việt."
    ]
    if any(k in text for k in ["ngọc đỉnh", "luyện trần đạo", "chương", "truyện", "tùng lâm", "đỉnh"]):
        novel_ctx = load_text_knowledge("novel", "ngoc_dinh_chan_nhan_profile.md")
        if novel_ctx:
            parts.append("Hồ sơ tác phẩm:\n" + novel_ctx)
    else:
        coding_ctx = load_text_knowledge("coding", "coding_notes.md")
        if coding_ctx:
            parts.append("Ghi chú kỹ thuật:\n" + coding_ctx)

    sem_ctx = format_semantic_context(user_input, top_k=4, max_chars=2000)
    if sem_ctx:
        parts.append(sem_ctx)

    fts_ctx = format_long_term_memory(user_input, limit=4, max_total_chars=2400)
    if fts_ctx:
        parts.append("[Tri thức dài hạn liên quan - SQLite FTS5]\n" + fts_ctx)

    notes_ctx = format_memory_context(limit=10)
    if notes_ctx:
        parts.append("[Ghi chú dài hạn đã lưu]\n" + notes_ctx)

    tools_guide = _format_tools_guide()
    if tools_guide:
        parts.append(tools_guide)
    return "\n\n".join(parts)


def _call_ollama(messages: list, json_mode: bool = False) -> str:
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {"temperature": 0.2},
    }
    if json_mode:
        payload["format"] = "json"

    resp = requests.post(OLLAMA_URL, json=payload, timeout=300)
    resp.raise_for_status()
    data = resp.json()
    return data.get("message", {}).get("content", "").strip()


def _parse_model_json(raw: str) -> dict:
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {"action": "final", "answer": raw}
    except json.JSONDecodeError:
        return {"action": "final", "answer": raw.strip() or "(Không có phản hồi từ Ollama)"}


def chat_with_ollama(user_input: str, history: list, confirm_callback=None) -> str:
    urls = extract_video_urls(user_input)
    if len(urls) > 1:
        res = handle_video_batch(urls, audio_only=wants_audio_only(user_input))
        return res["report"]
    if len(urls) == 1:
        res = handle_video_download(urls[0], audio_only=wants_audio_only(user_input))
        return res["message"]

    system_prompt = build_system_prompt(user_input)
    use_agent = bool(TOOLS)
    messages = [{"role": "system", "content": system_prompt}] + history[-6:] + [
        {"role": "user", "content": user_input}
    ]

    try:
        if not use_agent:
            return _call_ollama(messages, json_mode=False) or "(Không có phản hồi từ Ollama)"

        allowed_names = ", ".join(TOOLS.keys())
        for step in range(1, MAX_AGENT_STEPS + 1):
            raw_reply = _call_ollama(messages, json_mode=True)
            decision = _parse_model_json(raw_reply)
            action = decision.get("action")

            if action == "final":
                return str(decision.get("answer", "")).strip() or "(Không có phản hồi từ Ollama)"

            if action == "tool":
                tool_name = decision.get("tool", "")
                args = decision.get("args") or {}
                if not isinstance(args, dict):
                    args = {}

                func = TOOLS.get(tool_name)
                if not func:
                    tool_output = json.dumps({
                        "ok": False,
                        "data": None,
                        "error": f"Tool không tồn tại: {tool_name}",
                        "hint": f"Chỉ dùng các tool hợp lệ: {allowed_names}.",
                    }, ensure_ascii=False)
                else:
                    try:
                        if tool_name in {"write_file", "drive_trash"} and confirm_callback is not None:
                            args["confirm_callback"] = confirm_callback
                        tool_output = func(**args)
                    except TypeError as exc:
                        tool_output = json.dumps({
                            "ok": False,
                            "data": None,
                            "error": f"Sai tham số tool: {exc}",
                            "hint": "Kiểm tra lại tên và kiểu tham số của công cụ.",
                        }, ensure_ascii=False)

                messages.append({"role": "assistant", "content": raw_reply})
                messages.append({
                    "role": "user",
                    "content": f"[Bước {step}/{MAX_AGENT_STEPS}] Kết quả tool '{tool_name}': {tool_output}",
                })
                continue

            if "answer" in decision:
                return str(decision["answer"]).strip()
            return json.dumps(decision, ensure_ascii=False)

        return "Đã đạt giới hạn số bước xử lý mà chưa hoàn tất. Hãy thu hẹp yêu cầu cụ thể hơn."
    except requests.exceptions.ConnectionError:
        return (
            f"Không kết nối được tới Ollama ({OLLAMA_URL}). "
            "Hãy kiểm tra Ollama đang chạy (lệnh: ollama serve) hoặc kiểm tra model đã tải (ollama list)."
        )
    except Exception as exc:
        log_error(f"Ollama error: {exc}\n{traceback.format_exc()}")
        return f"Lỗi khi gọi Ollama ({OLLAMA_MODEL}): {exc}. Chi tiết đã ghi vào logs/error.log."


def run_module(script_rel_path: str, extra_args=None):
    script_path = os.path.join(BASE_DIR, script_rel_path)
    cmd_str = f"{script_rel_path} {' '.join(extra_args or [])}".strip()
    run_id = record_sqlite_task(title=cmd_str, intent="CLI_RUN", status="running", detail=cmd_str)
    if not os.path.exists(script_path):
        print(f"[CrazyTop] Không tìm thấy file: {script_path}")
        update_sqlite_task_status(run_id, "failed", f"Không tìm thấy file: {script_path}")
        return
    py_cmd = PYTHON_EXE if os.path.exists(PYTHON_EXE) else sys.executable
    cmd = [py_cmd, script_path] + (extra_args or [])
    print(f"[CrazyTop] Đang chạy: {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=BASE_DIR)
    if proc.returncode == 0:
        update_sqlite_task_status(run_id, "done", "Hoàn tất (rc=0)")
    else:
        update_sqlite_task_status(run_id, "failed", f"Thoát với mã lỗi {proc.returncode}")


DEFAULT_SCRIPTS = {
    "FIND_JOINED": "modules/find_joined_groups.py",
    "FIND_UNJOINED": "modules/find_unjoined_groups.py",
    "MERGE_GROUPS": "modules/merge_groups.py",
    "SYNC_SPLIT_50_50": "modules/sync_and_split_groups.py",
}


def resolve_script(intent: str, tools_map: dict) -> str:
    declared = (tools_map.get(intent) or {}).get("script")
    if declared:
        return declared
    if intent == "POST_FB":
        return "main.py" if os.path.exists(os.path.join(BASE_DIR, "main.py")) else "modules/fb_poster.py"
    return DEFAULT_SCRIPTS.get(intent, "")


def plan_auto_clean(intent: str, user_input: str, tools_map: dict) -> list[dict]:
    if intent not in {"FIND_JOINED", "FIND_UNJOINED"}:
        return []
    if intent == "FIND_UNJOINED" and wants_from_file(user_input):
        return []
    merge_script = resolve_script("MERGE_GROUPS", tools_map)
    if not merge_script or not os.path.exists(os.path.join(BASE_DIR, merge_script)):
        return []

    raw_browser = extract_browser(user_input) or "chrome"
    browsers = ["chrome", "coccoc"] if raw_browser == "both" else [raw_browser]
    prefix = "joined" if intent == "FIND_JOINED" else "unjoined"
    keyword = extract_keyword(user_input)

    steps = []
    for br in browsers:
        inp_rel = f"{prefix}_{br}.txt"
        out_rel = f"clean_{br}.txt"
        merge_args = ["--inputs", inp_rel, "--output", out_rel]
        if keyword:
            merge_args.extend(["--keyword", keyword])
        steps.append({
            "title": f"Lọc file sạch {br} -> {out_rel}",
            "script": merge_script,
            "args": merge_args,
            "requires": [inp_rel],
        })
    return steps


def plan_post_fb(user_input: str, tools_map: dict) -> list[dict]:
    poster_script = resolve_script("POST_FB", tools_map)
    chrome_list_file = os.path.join(BASE_DIR, "groups_chrome.txt")
    coccoc_list_file = os.path.join(BASE_DIR, "groups_coccoc.txt")
    limit = extract_number(user_input)
    content = extract_content(user_input)
    keyword = extract_keyword(user_input)

    if os.path.exists(chrome_list_file) and os.path.exists(coccoc_list_file):
        steps = []
        for br, groups_file in [("chrome", chrome_list_file), ("coccoc", coccoc_list_file)]:
            br_args = ["--browser", br, "--groups-file", groups_file]
            if limit is not None:
                br_args.extend(["--limit", str(max(1, limit // 2))])
            if content:
                br_args.extend(["--content", content])
            if keyword:
                br_args.extend(["--keyword", keyword])
            steps.append({"title": f"Đăng bài trên {br} (50/50)", "script": poster_script, "args": br_args, "requires": []})
        return steps
    return [{
        "title": "Đăng bài Facebook",
        "script": poster_script,
        "args": build_module_args("POST_FB", user_input),
        "requires": [],
    }]


def plan_intent(intent: str, user_input: str, tools_map: dict) -> list[dict]:
    if intent == "POST_FB":
        return plan_post_fb(user_input, tools_map)
    if intent in {"SYNC_SPLIT_50_50", "FIND_JOINED", "FIND_UNJOINED", "MERGE_GROUPS"}:
        script = resolve_script(intent, tools_map)
        steps = [{
            "title": f"Chạy {intent}",
            "script": script,
            "args": build_module_args(intent, user_input),
            "requires": [],
        }]
        return steps + plan_auto_clean(intent, user_input, tools_map)
    return []


def auto_clean_browser_groups(intent: str, user_input: str, tools_map: dict):
    for step in plan_auto_clean(intent, user_input, tools_map):
        if any(not os.path.exists(os.path.join(BASE_DIR, r)) for r in step["requires"]):
            continue
        print(f"[CrazyTop] {step['title']}...")
        run_module(step["script"], step["args"])


def run_post_fb_50_50(user_input: str, tools_map: dict):
    steps = plan_post_fb(user_input, tools_map)
    if len(steps) > 1:
        print("[CrazyTop] Chế độ chia tải 50/50: Chrome đăng nửa đầu, Cốc Cốc đăng nửa sau.")
        for step in steps:
            run_module(step["script"], step["args"])


def run_plan(user_input: str, tools_map: dict) -> bool:
    plan = build_execution_plan(
        user_input=user_input,
        tools_map=tools_map,
        detect_intent_fn=detect_intent,
        plan_intent_fn=plan_intent,
        extract_browser_fn=extract_browser,
        extract_keyword_fn=extract_keyword,
    )
    if not plan:
        return False

    print(f"[Planner] Lập kế hoạch {len(plan)} bước:")
    for step in plan:
        print(f" {step.get('step_index')}. {step.get('title')} -> {step.get('script')} {' '.join(step.get('args', []))}")

    for step in plan:
        reqs = step.get("requires") or []
        if any(not os.path.exists(os.path.join(BASE_DIR, r)) for r in reqs):
            print(f"[Planner] Bỏ qua bước '{step.get('title')}' vì thiếu file đầu vào: {reqs}")
            continue
        run_module(step["script"], step["args"])
    return True


def main():
    print(f"=== CRAZYTOP AI (D:\\JARVIS_AI) | Model: {OLLAMA_MODEL} ===")
    sync_res = sync_knowledge_index(force=False)
    if sync_res.get("ok"):
        print(f"[LTM-FTS5] Đã cập nhật {sync_res.get('indexed_files', 0)} file tri thức.")
    sem_idx = get_semantic_index()
    if sem_idx is not None:
        sem_res = sem_idx.sync(force=False)
        print(f"[SemanticIndex] Tổng {sem_res.get('total_chunks', 0)} đoạn tri thức sẵn sàng.")
    print("Gõ lệnh tự nhiên, 'tasks' để xem lịch sử SQLite, hoặc 'exit' để thoát.\n")
    tools_data = load_tools_index()
    tools_map = {t["intent"]: t for t in tools_data.get("tools", [])}
    chat_history = []

    while True:
        try:
            user_input = input("Bạn: ").strip()
            if not user_input:
                continue
            if user_input.lower() in ["exit", "quit", "thoát"]:
                print("CrazyTop: Tạm biệt!")
                break
            if user_input.lower() in ["tasks", "lich su", "lịch sử"]:
                print(format_recent_tasks(8) + "\n")
                continue

            intent = detect_intent(user_input)
            if intent == "DOWNLOAD_VIDEO_BATCH":
                urls = extract_video_urls(user_input)
                audio_only = wants_audio_only(user_input)
                print(f"CrazyTop: Đã nhận diện {len(urls)} link. Đang chạy CrazyTop V2 xử lý hàng loạt...")
                res = handle_video_batch(urls, audio_only=audio_only)
                print(f"CrazyTop:\n{res['report']}\n")
            elif intent == "DOWNLOAD_VIDEO":
                video_url = extract_video_url(user_input)
                audio_only = wants_audio_only(user_input)
                print("CrazyTop: Đã nhận diện link. Đang kéo về cho bạn...")
                res = handle_video_download(video_url, audio_only=audio_only)
                print(f"CrazyTop: {res['message']}\n")
            elif run_plan(user_input, tools_map):
                print()
            else:
                reply = chat_with_ollama(user_input, chat_history)
                print(f"CrazyTop: {reply}\n")
                chat_history.append({"role": "user", "content": user_input})
                chat_history.append({"role": "assistant", "content": reply})

        except KeyboardInterrupt:
            print("\nCrazyTop: Đã dừng theo yêu cầu.")
            break
        except Exception:
            err = traceback.format_exc()
            log_error(err)
            print("[CrazyTop] Có lỗi xảy ra, đã ghi vào logs/error.log.")


def sync_knowledge_safe(timeout_sec: int = 30) -> bool:
    script_path = os.path.join(BASE_DIR, "modules", "sync_drive.py")
    if not os.path.exists(script_path):
        print(f"[brain] Bỏ qua đồng bộ Drive: không tìm thấy {script_path}")
        sync_knowledge_index(force=False)
        sem_idx = get_semantic_index()
        if sem_idx is not None:
            sem_idx.sync(force=False)
        return False

    py_cmd = PYTHON_EXE if os.path.exists(PYTHON_EXE) else sys.executable
    try:
        result = subprocess.run(
            [py_cmd, script_path, "pull"],
            cwd=BASE_DIR,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
            check=False,
        )
        if result.returncode == 0:
            print("[brain] Đồng bộ tri thức từ Drive thành công.")
            sync_knowledge_index(force=False)
            sem_idx = get_semantic_index()
            if sem_idx is not None:
                sem_idx.sync(force=False)
            return True

        err_msg = (result.stderr or result.stdout or "").strip()
        print(f"[brain] Đồng bộ Drive không hoàn tất (bỏ qua để chạy tiếp): {err_msg}")
        sync_knowledge_index(force=False)
        sem_idx = get_semantic_index()
        if sem_idx is not None:
            sem_idx.sync(force=False)
        return False
    except subprocess.TimeoutExpired:
        print(f"[brain] Đồng bộ Drive quá {timeout_sec}s (bỏ qua để chạy tiếp).")
        sync_knowledge_index(force=False)
        sem_idx = get_semantic_index()
        if sem_idx is not None:
            sem_idx.sync(force=False)
        return False
    except Exception as exc:
        print(f"[brain] Lỗi bất ngờ khi đồng bộ Drive (bỏ qua): {exc}")
        sync_knowledge_index(force=False)
        sem_idx = get_semantic_index()
        if sem_idx is not None:
            sem_idx.sync(force=False)
        return False


if __name__ == "__main__":
    sync_knowledge_safe(timeout_sec=30)
    main()