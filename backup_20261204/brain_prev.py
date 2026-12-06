import os
import sys
import subprocess
import traceback
from datetime import datetime
import requests
from knowledge_loader import load_tools_index, load_text_knowledge

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "logs")
ERROR_LOG = os.path.join(LOGS_DIR, "error.log")
PYTHON_EXE = os.path.join(BASE_DIR, "venv", "Scripts", "python.exe")

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434/api/chat")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "qwen2.5:7b")


def log_error(message: str):
    os.makedirs(LOGS_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(ERROR_LOG, "a", encoding="utf-8") as f:
        f.write(f"[{timestamp}] {message}\n")


def detect_intent(user_input: str) -> str:
    text = user_input.lower().strip()
    if any(k in text for k in ["đăng bài", "post fb", "post facebook", "đăng nhóm"]):
        return "POST_FB"
    if any(k in text for k in ["đã tham gia", "joined", "nhóm đã vào"]):
        return "FIND_JOINED"
    if any(k in text for k in ["chưa tham gia", "unjoined", "tìm nhóm"]):
        return "FIND_UNJOINED"
    if any(k in text for k in ["gộp nhóm", "merge", "lọc trùng"]):
        return "MERGE_GROUPS"
    return "CHAT"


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
    return "\n\n".join(parts)


def chat_with_ollama(user_input: str, history: list) -> str:
    system_prompt = build_system_prompt(user_input)
    messages = [{"role": "system", "content": system_prompt}] + history[-6:] + [
        {"role": "user", "content": user_input}
    ]
    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        return data.get("message", {}).get("content", "").strip() or "(Không có phản hồi từ Ollama)"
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
            if intent in tools_map:
                tool_info = tools_map[intent]
                print(f"CrazyTop: Nhận diện lệnh [{intent}] -> {tool_info['script']}")
                run_module(tool_info["script"])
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


if __name__ == "__main__":
    main()
