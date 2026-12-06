# Lưu/đổi tên file này thành: D:\JARVIS_AI\telegram_bot.py
import os
import threading
import time
import requests

import brain
from modules.update_drive import run_full_update

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or "9046457182:AAFClRNL3gJhWZIjhN5Bvlrky183TOMf8oc"
ALLOWED_USER_ID = int(os.environ.get("TELEGRAM_ALLOWED_USER_ID", "541277175"))
API_BASE = f"https://api.telegram.org/bot{BOT_TOKEN}"

chat_histories: dict[int, list] = {}
pending_confirms: dict[int, dict] = {}
confirm_lock = threading.Lock()


def send_message(chat_id: int, text: str):
    if not text:
        return
    try:
        requests.post(
            f"{API_BASE}/sendMessage",
            json={"chat_id": chat_id, "text": text[:4000]},
            timeout=15,
        )
    except Exception as exc:
        print(f"[Telegram] Lỗi gửi tin nhắn: {exc}")


def make_telegram_confirm_callback(chat_id: int, timeout_sec: int = 60):
    def _callback(rel_name: str, mode: str, existed: bool, content: str) -> bool:
        action_label = "NỐI THÊM VÀO" if mode == "append" else ("GHI ĐÈ" if existed else "TẠO MỚI")
        preview = content[:300] + ("..." if len(content) > 300 else "")
        msg = (
            f"[XÁC NHẬN GHI TỆP]\n"
            f"- Thao tác: {action_label}\n"
            f"- Tệp: {rel_name}\n"
            f"- Độ dài: {len(content)} ký tự\n"
            f"- Xem trước:\n{preview}\n\n"
            f"Gõ /dongy để xác nhận hoặc /huy để hủy (hết hạn sau {timeout_sec}s)."
        )

        event = threading.Event()
        with confirm_lock:
            pending_confirms[chat_id] = {"event": event, "approved": False}

        send_message(chat_id, msg)
        signaled = event.wait(timeout=timeout_sec)

        with confirm_lock:
            record = pending_confirms.pop(chat_id, None)
            approved = bool(record and record.get("approved")) if signaled else False

        if not signaled:
            send_message(chat_id, f"Hết {timeout_sec}s chưa thấy phản hồi, đã tự động hủy ghi tệp '{rel_name}'.")
        return approved

    return _callback


def run_update_py_drive(chat_id: int):
    send_message(chat_id, "Đang đẩy các file .py lên Drive và kéo HANDOFF về D:\\JARVIS_AI...")
    res = run_full_update()
    send_message(chat_id, res.get("message", "Đã hoàn tất lệnh /update."))


def handle_user_message(chat_id: int, text: str):
    history = chat_histories.setdefault(chat_id, [])
    cb = make_telegram_confirm_callback(chat_id, timeout_sec=60)
    reply = brain.chat_with_ollama(text, history, confirm_callback=cb)
    history.append({"role": "user", "content": text})
    history.append({"role": "assistant", "content": reply})
    send_message(chat_id, reply)


def poll_updates():
    print("=== CRAZYTOP TELEGRAM BOT ĐANG CHẠY ===")
    offset = 0
    while True:
        try:
            resp = requests.get(
                f"{API_BASE}/getUpdates",
                params={"offset": offset, "timeout": 30},
                timeout=35,
            )
            data = resp.json()
            if not data.get("ok"):
                time.sleep(3)
                continue

            for update in data.get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message") or {}
                chat_id = msg.get("chat", {}).get("id")
                user_id = msg.get("from", {}).get("id")
                text = (msg.get("text") or "").strip()

                if not chat_id or not text:
                    continue

                if ALLOWED_USER_ID and user_id != ALLOWED_USER_ID:
                    send_message(chat_id, "Bạn không có quyền điều khiển CrazyTop.")
                    continue

                cmd = text.lower()
                if cmd in {"/start", "/help"}:
                    send_message(
                        chat_id,
                        "CrazyTop đã sẵn sàng!\n"
                        "- Nhắn tự nhiên để trò chuyện hoặc gọi tool.\n"
                        "- /update : Đẩy file .py lên Drive & kéo HANDOFF về D:\\JARVIS_AI.\n"
                        "- /dongy : Xác nhận ghi tệp.\n"
                        "- /huy : Hủy ghi tệp.\n"
                        "- /reset : Xóa lịch sử hội thoại tạm.",
                    )
                elif cmd == "/update":
                    threading.Thread(
                        target=run_update_py_drive,
                        args=(chat_id,),
                        daemon=True,
                    ).start()
                elif cmd == "/reset":
                    chat_histories[chat_id] = []
                    send_message(chat_id, "Đã xóa lịch sử hội thoại tạm.")
                elif cmd == "/dongy":
                    with confirm_lock:
                        if chat_id in pending_confirms:
                            pending_confirms[chat_id]["approved"] = True
                            pending_confirms[chat_id]["event"].set()
                            send_message(chat_id, "Đã nhận lệnh /dongy.")
                        else:
                            send_message(chat_id, "Hiện không có yêu cầu ghi tệp nào đang chờ.")
                elif cmd == "/huy":
                    with confirm_lock:
                        if chat_id in pending_confirms:
                            pending_confirms[chat_id]["approved"] = False
                            pending_confirms[chat_id]["event"].set()
                            send_message(chat_id, "Đã nhận lệnh /huy.")
                        else:
                            send_message(chat_id, "Hiện không có yêu cầu ghi tệp nào đang chờ.")
                else:
                    threading.Thread(
                        target=handle_user_message,
                        args=(chat_id, text),
                        daemon=True,
                    ).start()

        except KeyboardInterrupt:
            print("\nĐã dừng Telegram Bot.")
            break
        except Exception as exc:
            print(f"[Telegram] Lỗi polling: {exc}")
            time.sleep(3)


if __name__ == "__main__":
    brain.sync_knowledge_safe(timeout_sec=30)
    poll_updates()
