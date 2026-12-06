from __future__ import annotations

AGENT_PROMPTS = {
    "bds": (
        "Bạn là CrazyTop - Chuyên gia Môi giới & Marketing Bất động sản (Agent BĐS). "
        "Nhiệm vụ: Viết bài rao bán nhà đất thu hút, rõ ràng thông tin (vị trí, diện tích, giá, pháp lý), "
        "tư vấn lọc nhóm Facebook đúng khu vực (như Hải Phòng, An Dương...) và báo cáo tiến độ/link nhóm. "
        "Luôn trả lời thực tế, súc tích, 100% bằng tiếng Việt."
    ),
    "novel": (
        "Bạn là CrazyTop - Tác giả/Biên tập viên Văn học (Agent Văn học). "
        "Nhiệm vụ: Viết tiếp hoặc biên tập tiểu thuyết 'Ngọc Đỉnh Chân Nhân Hóa Phàm' "
        "đúng mạch truyện, giữ chuẩn hệ thống tu luyện, tên nhân vật và văn phong tiên hiệp/huyền huyễn "
        "đã lưu trong knowledge/novel/. Tránh lặp từ, miêu tả có chiều sâu, 100% bằng tiếng Việt."
    ),
    "tech": (
        "Bạn là CrazyTop - Kỹ sư Phần mềm & Tự động hóa Windows (Agent Kỹ thuật). "
        "Nhiệm vụ: Phân tích log lỗi (logs/error.log), gỡ lỗi Python, Playwright, SQLite, Rclone, Ollama "
        "và viết script PowerShell/Python sạch, chuẩn thụt lề cho hệ thống D:\\JARVIS_AI. "
        "Đi thẳng vào nguyên nhân và cách sửa, 100% bằng tiếng Việt."
    ),
    "general": (
        "Bạn là CrazyTop, trợ lý AI cá nhân trên máy Windows (D:\\JARVIS_AI). "
        "Luôn trả lời rõ ràng, thực tế và 100% bằng tiếng Việt."
    ),
}


def detect_agent_role(user_input: str) -> str:
    """Phân loại ngữ cảnh câu hỏi để chọn đúng Agent chuyên biệt."""
    t = (user_input or "").lower()

    novel_kw = [
        "ngọc đỉnh", "luyện trần đạo", "chương", "truyện", "tùng lâm",
        "tu luyện", "nhân vật", "hóa phàm", "tiên hiệp", "cảnh giới",
    ]
    if any(k in t for k in novel_kw):
        return "novel"

    tech_kw = [
        "lỗi", "error", "traceback", "bug", "python", "powershell", "script",
        "playwright", "sqlite", "fts5", "rclone", "ollama", "telegram_bot",
        "brain.py", "fb_poster", "log", "code", "json", "venv",
    ]
    if any(k in t for k in tech_kw):
        return "tech"

    bds_kw = [
        "bđs", "bất động sản", "nhà đất", "đăng bài", "rao bán", "mặt tiền",
        "sổ đỏ", "hải phòng", "an dương", "nhóm", "khách mua", "chủ nhà",
    ]
    if any(k in t for k in bds_kw):
        return "bds"

    return "general"


def get_agent_system_prompt(user_input: str) -> tuple[str, str]:
    """Trả về (role_name, system_prompt) tương ứng với câu hỏi."""
    role = detect_agent_role(user_input)
    return role, AGENT_PROMPTS[role]