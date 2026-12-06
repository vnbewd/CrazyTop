import json
import os
import re
import sys
import subprocess
import traceback
from datetime import datetime
import requests
import config  # noqa: F401  (nạp .env trước khi đọc biến môi trường bên dưới)
from knowledge_loader import load_tools_index, load_text_knowledge

try:
    from tools import TOOLS, format_memory_context
except ImportError:
    TOOLS = {}

    def format_memory_context(limit: int = 10) -> str:
        return "Chưa nạp được module tools.py."


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "logs")
ERROR_LOG = os.path.join(LOGS_DIR, "error.log")
PYTHON_EXE = os.path.join(BASE_DIR, "venv", "Scripts", "python.exe")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:3b")  # 3b: phản hồi nhanh (xem HANDOFF)
MAX_AGENT_STEPS = 5


def log_error(message: str):
    os.makedirs(LOGS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(ERROR_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


def extract_video_url(text: str):
    if not text:
        return None
    video_pattern = r"(https?://(?:www\.|m\.|web\.|vt\.|vm\.)?(?:facebook\.com|fb\.watch|tiktok\.com|youtube\.com|youtu\.be)/\S+)"
    match = re.search(video_pattern, text)
    return match.group(1) if match else None


def wants_audio_only(text: str) -> bool:
    t = (text or "").lower()
    # Hỗ trợ cả từ khóa ngắn gọn "nhạc" (dùng regex r"\bnhạc\b" để không dính nhầm chữ khác)
    keywords = ["tách nhạc", "tải nhạc", "mp3", "âm thanh", "audio", "lấy nhạc"]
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
            "message": "Chưa tìm thấy module tải video. Hãy lưu file vào D:\\JARVIS_AI\\modules\\video_downloader.py"
        }
    except Exception as exc:
        log_error(f"Video download error: {exc}\n{traceback.format_exc()}")
        return {
            "ok": False,
            "file_path": None,
            "message": f"Lỗi khi tải: {exc}. Chi tiết đã ghi vào logs/error.log."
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
        r"(?:từ khóa|keyword|chủ đề|lọc)\s+(.+?)(?:\s+(?:giới hạn|limit|số lượng|tối đa|đã tham gia|chưa tham gia|tự tham gia|tham gia|trình duyệt|chrome|cốc cốc|coccoc)\b.*|$)",
        text,
        flags=re.IGNORECASE,
    )
    if m_explicit:
        cleaned = _clean_keyword(m_explicit.group(1))
        if cleaned:
            return cleaned

    m_group_topic = re.search(
        r"(?:nhóm|groups?)\s+(?:về\s+|chủ đề\s+|từ khóa\s+)?(.+?)(?:\s+(?:đã tham gia|chưa tham gia|đã vào|tự tham gia|tham gia|giới hạn|limit|số lượng|tối đa|trên chrome|trên cốc cốc|trên coccoc|chrome|cốc cốc|coccoc)\b.*|$)",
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
    if extract_video_url(user_input):
        return "DOWNLOAD_VIDEO"
    text = user_input.lower().strip()
    if any(k in text for k in ["đăng bài", "post fb", "post facebook", "đăng nhóm"]):
        return "POST_FB"
    if any(k in text for k in ["tham gia chung", "chia đôi", "50/50", "50 50", "đồng bộ nhóm"]):
        return "SYNC_SPLIT_50_50"
    if any(k in text for k in ["tự tham gia", "tham gia luôn", "tham gia nhóm", "vào nhóm", "join nhóm", "auto join", "auto-join", "bỏ qua nhóm đã tham gia", "bỏ qua đã tham gia"]):
        return "FIND_UNJOINED"
    # "tìm nhóm X đã tham gia" là LIỆT KÊ nhóm đã vào, không phải xin tham gia nhóm mới.
    # (Trước đây rơi vào nhánh "tham gia" bên dưới và bị hiểu thành FIND_UNJOINED + auto-join.)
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

    notes_ctx = format_memory_context(limit=10)
    if notes_ctx:
        parts.append("[Ghi chú dài hạn đã lưu]\n" + notes_ctx)

    if TOOLS:
        parts.append(
            "Bạn có 5 công cụ cục bộ:\n"
            "1. list_dir(path): liệt kê tệp/thư mục trong dự án.\n"
            "2. read_file(path, max_lines): đọc tệp văn bản.\n"
            "3. write_file(path, content, mode): ghi hoặc nối ('overwrite' | 'append') vào tệp (có hỏi xác nhận).\n"
            "4. save_note(note, tag): lưu ghi chú dài hạn.\n"
            "5. read_notes(limit, tag): đọc lại ghi chú đã lưu.\n\n"
            "Mỗi lượt phản hồi, BẮT BUỘC trả về đúng 1 đối tượng JSON:\n"
            '- Gọi công cụ: {"action": "tool", "tool": "tên_tool", "args": {...}}\n'
            '- Trả lời cuối: {"action": "final", "answer": "câu trả lời tiếng Việt"}\n'
            "Quy tắc: Không bịa nội dung tệp khi chưa đọc. Chỉ gọi 1 công cụ mỗi bước."
        )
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
    video_url = extract_video_url(user_input)
    if video_url:
        res = handle_video_download(video_url, audio_only=wants_audio_only(user_input))
        return res["message"]

    system_prompt = build_system_prompt(user_input)
    use_agent = bool(TOOLS)
    messages = [{"role": "system", "content": system_prompt}] + history[-6:] + [
        {"role": "user", "content": user_input}
    ]

    try:
        if not use_agent:
            return _call_ollama(messages, json_mode=False) or "(Không có phản hồi từ Ollama)"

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
                        "hint": "Chỉ dùng list_dir, read_file, write_file, save_note, read_notes.",
                    }, ensure_ascii=False)
                else:
                    try:
                        if tool_name == "write_file" and confirm_callback is not None:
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
    if not os.path.exists(script_path):
        print(f"[CrazyTop] Không tìm thấy file: {script_path}")
        return
    py_cmd = PYTHON_EXE if os.path.exists(PYTHON_EXE) else sys.executable
    cmd = [py_cmd, script_path] + (extra_args or [])
    print(f"[CrazyTop] Đang chạy: {' '.join(cmd)}")
    subprocess.run(cmd, cwd=BASE_DIR)


DEFAULT_SCRIPTS = {
    "FIND_JOINED": "modules/find_joined_groups.py",
    "FIND_UNJOINED": "modules/find_unjoined_groups.py",
    "MERGE_GROUPS": "modules/merge_groups.py",
    "SYNC_SPLIT_50_50": "modules/sync_and_split_groups.py",
}


def resolve_script(intent: str, tools_map: dict) -> str:
    """Tìm script cho một intent: tools_index.json > mặc định (POST_FB: main.py nếu có, không thì fb_poster)."""
    declared = (tools_map.get(intent) or {}).get("script")
    if declared:
        return declared
    if intent == "POST_FB":
        return "main.py" if os.path.exists(os.path.join(BASE_DIR, "main.py")) else "modules/fb_poster.py"
    return DEFAULT_SCRIPTS.get(intent, "")


def plan_auto_clean(intent: str, user_input: str, tools_map: dict) -> list[dict]:
    """Các bước lọc file sạch chạy SAU khi tìm nhóm. Mỗi bước: {title, script, args, requires}."""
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
            "requires": [inp_rel],  # chỉ chạy nếu bước tìm nhóm đã tạo ra file này
        })
    return steps


def plan_post_fb(user_input: str, tools_map: dict) -> list[dict]:
    """Kế hoạch đăng bài: nếu có groups_chrome.txt và groups_coccoc.txt thì chia tải 50/50."""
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
    """Biến một intent tự động hóa thành danh sách bước chạy tuần tự. Rỗng nếu không phải intent tự động hóa."""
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


def main():
    print(f"=== CRAZYTOP AI (D:\\JARVIS_AI) | Model: {OLLAMA_MODEL} ===")
    print("Gõ lệnh tự nhiên hoặc 'exit' để thoát.\n")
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

            intent = detect_intent(user_input)
            if intent == "DOWNLOAD_VIDEO":
                video_url = extract_video_url(user_input)
                audio_only = wants_audio_only(user_input)
                print("CrazyTop: Đã nhận diện link. Đang kéo về cho bạn...")
                res = handle_video_download(video_url, audio_only=audio_only)
                print(f"CrazyTop: {res['message']}\n")
            elif intent == "SYNC_SPLIT_50_50":
                mod_args = build_module_args(intent, user_input)
                print(f"CrazyTop: Nhận diện lệnh [SYNC_SPLIT_50_50] -> modules/sync_and_split_groups.py {' '.join(mod_args)}")
                run_module("modules/sync_and_split_groups.py", mod_args)
            elif intent == "POST_FB":
                run_post_fb_50_50(user_input, tools_map)
            elif intent in tools_map:
                tool_info = tools_map[intent]
                mod_args = build_module_args(intent, user_input)
                print(f"CrazyTop: Nhận diện lệnh [{intent}] -> {tool_info['script']} {' '.join(mod_args)}")
                run_module(tool_info["script"], mod_args)
                auto_clean_browser_groups(intent, user_input, tools_map)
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
            return True

        err_msg = (result.stderr or result.stdout or "").strip()
        print(f"[brain] Đồng bộ Drive không hoàn tất (bỏ qua để chạy tiếp): {err_msg}")
        return False
    except subprocess.TimeoutExpired:
        print(f"[brain] Đồng bộ Drive quá {timeout_sec}s (bỏ qua để chạy tiếp).")
        return False
    except Exception as exc:
        print(f"[brain] Lỗi bất ngờ khi đồng bộ Drive (bỏ qua): {exc}")
        return False


if __name__ == "__main__":
    sync_knowledge_safe(timeout_sec=30)
    main()