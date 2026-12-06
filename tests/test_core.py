"""Kiểm thử các hàm thuần và cấu hình an toàn (không cần Telegram/Facebook/Ollama)."""
import importlib

import pytest

import brain
import config
import reports
import tools
import telegram_bot as tb
from modules import merge_groups


# ---------- config: fail-closed ----------
def test_config_refuses_without_allowed_user(monkeypatch):
    monkeypatch.setattr(config, "BOT_TOKEN", "abc")
    monkeypatch.setattr(config, "ALLOWED_USER_ID", 0)
    with pytest.raises(SystemExit):
        config.require_telegram_settings()


def test_config_refuses_without_token(monkeypatch):
    monkeypatch.setattr(config, "BOT_TOKEN", "")
    monkeypatch.setattr(config, "ALLOWED_USER_ID", 5)
    with pytest.raises(SystemExit):
        config.require_telegram_settings()


def test_redact_hides_token(monkeypatch):
    monkeypatch.setattr(config, "BOT_TOKEN", "123:SECRET")
    assert "SECRET" not in config.redact("lỗi https://api.telegram.org/bot123:SECRET/getUpdates")


# ---------- tools: AI không đọc bí mật / ghi mã ----------
@pytest.mark.parametrize("path", [".env", "profiles/chrome/Cookies", "venv/x.txt", ".git/config", "../etc/passwd", "rclone.conf"])
def test_tools_block_reading_sensitive(path):
    ok, _ = tools._resolve_safe_path(path, check_blocked=True)
    assert not ok


@pytest.mark.parametrize("path", ["brain.py", "a.bat", "x.ps1", ".env"])
def test_tools_block_writing_code(path):
    ok, _ = tools._resolve_safe_path(path, for_write=True, check_blocked=True)
    assert not ok


def test_tools_allow_normal_files():
    assert tools._resolve_safe_path("HANDOFF.md", check_blocked=True)[0]
    assert tools._resolve_safe_path("notes/ghichu.txt", for_write=True, check_blocked=True)[0]


# ---------- brain: nhận diện ý định ----------
@pytest.mark.parametrize(
    "text,expected",
    [
        ("tìm nhóm bds đã tham gia", "FIND_JOINED"),
        ("nhóm đã tham gia trên chrome", "FIND_JOINED"),
        ("tìm nhóm bds chưa tham gia", "FIND_UNJOINED"),
        ("tham gia nhóm bds", "FIND_UNJOINED"),
        ("tìm nhóm bds bỏ qua nhóm đã tham gia", "FIND_UNJOINED"),
        ("đăng bài chrome", "POST_FB"),
        ("chào bạn khỏe không", "CHAT"),
        ("https://youtu.be/abc123", "DOWNLOAD_VIDEO"),
    ],
)
def test_detect_intent(text, expected):
    assert brain.detect_intent(text) == expected


def test_audio_keyword():
    assert brain.wants_audio_only("nhạc https://youtu.be/x")
    assert not brain.wants_audio_only("tải https://youtu.be/x")


def test_video_url_not_fooled_by_lookalike_domain():
    assert brain.extract_video_url("https://notfacebook.com/x") is None


def test_plan_post_uses_groups_file_when_both_lists_exist(tmp_path, monkeypatch):
    monkeypatch.setattr(brain, "BASE_DIR", str(tmp_path))
    (tmp_path / "groups_chrome.txt").write_text("a\n")
    (tmp_path / "groups_coccoc.txt").write_text("b\n")
    plan = brain.plan_post_fb("đăng bài giới hạn 10", {})
    assert len(plan) == 2
    assert all("--groups-file" in p["args"] for p in plan)
    assert plan[0]["args"][plan[0]["args"].index("--limit") + 1] == "5"


def test_plan_find_unjoined_adds_merge_with_requires(tmp_path, monkeypatch):
    monkeypatch.setattr(brain, "BASE_DIR", str(tmp_path))
    (tmp_path / "modules").mkdir()
    (tmp_path / "modules" / "merge_groups.py").write_text("")
    plan = brain.plan_intent("FIND_UNJOINED", "tìm nhóm bds chưa tham gia trên chrome", {})
    assert [p["script"] for p in plan][-1].endswith("merge_groups.py")
    assert plan[-1]["requires"] == ["unjoined_chrome.txt"]


# ---------- telegram_bot: hàm thuần ----------
@pytest.mark.parametrize("cap,exp", [("1", "1"), ("2", "2"), ("12", "12"), ("12 anh moi", "12"), ("10 nhóm", None), ("", None), (None, None)])
def test_parse_alias(cap, exp):
    assert tb.parse_alias(cap) == exp


def test_parse_nd():
    assert tb.parse_nd("nd 1: Xin chào") == ("1", "Xin chào")
    assert tb.parse_nd("nd12: a\nb") == ("12", "a\nb")
    assert tb.parse_nd("nd: abc") == ("12", "abc")
    assert tb.parse_nd("sửa nội dung 2: abc") == ("2", "abc")
    assert tb.parse_nd("sửa nội dung bán nhà") == ("12", "bán nhà")
    assert tb.parse_nd("xin chào") is None


@pytest.mark.parametrize("name,exp", [("groups.txt", "groups.txt"), ("../../etc/x.txt", "x.txt"), ("a b.txt", "a b.txt"), ("evil.py", None), (".txt", None), ("..\\..\\boot.txt", "boot.txt")])
def test_safe_txt_name(name, exp):
    assert tb.safe_txt_name(name) == exp


def test_backup_then_write(tmp_path):
    p = tmp_path / "d" / "f.txt"
    assert tb.backup_then_write(p, b"1") is False
    assert tb.backup_then_write(p, b"2") is True
    assert p.read_bytes() == b"2"
    assert (tmp_path / "d" / "f.txt.bak").read_bytes() == b"1"


# ---------- reports ----------
def test_reports_diff(tmp_path):
    (tmp_path / "clean_chrome.txt").write_text("a\nb\n")
    before = reports.snapshot(tmp_path)
    (tmp_path / "clean_chrome.txt").write_text("a\nb\nc\nd\n")
    (tmp_path / "joined_coccoc.txt").write_text("x\n")
    text = reports.build_report(before, reports.snapshot(tmp_path))
    assert "clean_chrome.txt: 2 -> 4" in text and "+2" in text
    assert "joined_coccoc.txt: 0 -> 1" in text
    assert "c" in text.splitlines()
    assert reports.build_report(before, before) == "Không có file kết quả nào thay đổi."


# ---------- merge_groups ----------
def test_merge_normalize_group_url():
    assert merge_groups.normalize_group_url("https://m.facebook.com/groups/ABC/?x=1") == "https://www.facebook.com/groups/abc/"
    assert merge_groups.normalize_group_url("https://www.facebook.com/groups/joins/") is None
    assert merge_groups.normalize_group_url("# note") is None


def test_post_fb_never_uses_legacy_main(tmp_path):
    import brain

    assert brain.resolve_script("POST_FB", {}) == "modules/fb_poster.py"
    assert brain.resolve_script("POST_FB", {"POST_FB": {"script": "main.py"}}) == "modules/fb_poster.py"
    assert brain.resolve_script("POST_FB", {"POST_FB": {"script": "modules/fb_poster.py"}}) == "modules/fb_poster.py"


def test_long_term_memory_skips_files_with_token(tmp_path, monkeypatch):
    from modules import long_term_memory as ltm

    kd = tmp_path / "knowledge"
    (kd / "coding").mkdir(parents=True)
    (kd / "coding" / "ok.md").write_text("ghi chu playwright binh thuong", encoding="utf-8")
    (kd / "coding" / "bad.py").write_text('TOKEN = "123456789:' + "A" * 35 + '"', encoding="utf-8")
    monkeypatch.setattr(ltm, "KNOWLEDGE_DIR", kd)
    monkeypatch.setattr(ltm, "DB_PATH", tmp_path / "m.db")
    res = ltm.sync_knowledge_index(force=True)
    assert res["ok"] and res["indexed_files"] == 1
    assert ltm.search_knowledge_fts("playwright")
    assert not ltm.search_knowledge_fts("TOKEN")


def test_task_manager_paths_are_project_relative():
    from modules import task_manager as tm

    assert "JARVIS_AI" not in tm.DB_PATH or tm.DB_PATH.startswith(tm.BASE_DIR)


# ----------------------------------------------------------------- Ollama tools gốc
class _Resp:
    def __init__(self, data, status=200, text=""):
        self._d, self.status_code, self.text = data, status, text

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"HTTP {self.status_code}")


def _native_env(monkeypatch, responses):
    import brain

    sent = []

    def fake_post(url, json=None, timeout=None):
        sent.append(json)
        return responses.pop(0)

    monkeypatch.setattr(brain.requests, "post", fake_post)
    monkeypatch.setattr(brain, "_native_supported", True)
    monkeypatch.setattr(brain, "USE_NATIVE_TOOLS", True)
    monkeypatch.setattr(brain, "build_system_prompt", lambda u, native_tools=False: "sys")
    return brain, sent


def test_native_tool_call_then_answer(monkeypatch):
    calls = []
    call = {"function": {"name": "read_notes", "arguments": {"limit": 2}}}
    brain, sent = _native_env(monkeypatch, [
        _Resp({"message": {"role": "assistant", "content": "", "tool_calls": [call]}}),
        _Resp({"message": {"role": "assistant", "content": "Xong rồi"}}),
    ])
    monkeypatch.setitem(brain.TOOLS, "read_notes", lambda limit=1, tag=None: calls.append(limit) or '{"ok": true}')
    assert brain.chat_with_ollama("xem ghi chú", []) == "Xong rồi"
    assert calls == [2]
    assert sent[0]["tools"] and "format" not in sent[0]
    assert sent[1]["messages"][-1]["role"] == "tool"


def test_native_ignores_model_supplied_confirm_callback(monkeypatch):
    seen = {}
    call = {"function": {"name": "write_file", "arguments": {"path": "a.txt", "content": "x", "confirm_callback": "evil"}}}
    brain, _ = _native_env(monkeypatch, [
        _Resp({"message": {"content": "", "tool_calls": [call]}}),
        _Resp({"message": {"content": "ok"}}),
    ])
    monkeypatch.setitem(brain.TOOLS, "write_file", lambda **kw: seen.update(kw) or '{"ok": false}')
    brain.chat_with_ollama("ghi", [], confirm_callback=lambda *a: False)
    assert callable(seen["confirm_callback"]) and seen["confirm_callback"] != "evil"


def test_native_falls_back_when_model_has_no_tools(monkeypatch):
    brain, sent = _native_env(monkeypatch, [
        _Resp({}, status=400, text='{"error":"registry.ollama.ai/x does not support tools"}'),
        _Resp({"message": {"content": '{"action": "final", "answer": "Chào"}'}}),
    ])
    assert brain.chat_with_ollama("chào", []) == "Chào"
    assert brain._native_supported is False
    assert sent[1].get("format") == "json"


def test_native_step_limit(monkeypatch):
    call = {"function": {"name": "list_dir", "arguments": {}}}
    brain, sent = _native_env(monkeypatch, [_Resp({"message": {"content": "", "tool_calls": [call]}}) for _ in range(10)])
    monkeypatch.setitem(brain.TOOLS, "list_dir", lambda path=".": '{"ok": true}')
    assert "giới hạn" in brain.chat_with_ollama("lặp", [])
    assert len(sent) == brain.MAX_AGENT_STEPS
