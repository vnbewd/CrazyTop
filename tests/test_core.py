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
