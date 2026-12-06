"""Kiểm thử lịch chạy định kỳ và báo cáo."""
import json
from datetime import datetime

import pytest

from modules import scheduler as sch
from test_bot_flow import OWNER, env, msg, wait_for  # noqa: F401


def test_valid_time_and_days():
    assert sch.valid_time("8:05") == "08:05"
    assert sch.valid_time("8h30") == "08:30"
    assert sch.valid_time("25:00") is None and sch.valid_time("abc") is None
    assert sch.parse_days("") == [] and sch.parse_days("t2,t4,cn") == [0, 2, 6]
    assert sch.parse_days("thứ hai") is None


def test_due_items_window_and_once_per_day():
    data = {"items": [], "report_times": [], "reports_sent": {}}
    item = sch.add_item(data, "08:00", "ca2", [])
    assert sch.due_items(data, datetime(2026, 12, 7, 7, 59)) == []
    assert sch.due_items(data, datetime(2026, 12, 7, 8, 3)) == [item]
    assert sch.due_items(data, datetime(2026, 12, 7, 8, 11)) == []  # trễ quá 10 phút: bỏ lượt
    item["last_run"] = "2026-12-07"
    assert sch.due_items(data, datetime(2026, 12, 7, 8, 3)) == []


def test_weekday_filter_and_disabled():
    data = {"items": [], "report_times": [], "reports_sent": {}}
    item = sch.add_item(data, "09:00", "chrome", [0])  # chỉ thứ hai
    assert sch.due_items(data, datetime(2026, 12, 7, 9, 0)) == [item]  # 7/12/2026 là thứ hai
    assert sch.due_items(data, datetime(2026, 12, 8, 9, 0)) == []
    item["enabled"] = False
    assert sch.due_items(data, datetime(2026, 12, 7, 9, 0)) == []


def test_report_text(tmp_path):
    (tmp_path / "data" / "chrome").mkdir(parents=True)
    (tmp_path / "data" / "coccoc").mkdir(parents=True)
    (tmp_path / "data" / "chrome" / "groups.txt").write_text("a\nb\n")
    (tmp_path / "data" / "fb_state.json").write_text(json.dumps({"daily": {"2026-12-07": {"CHROME": 12}}}))
    text = sch.build_daily_report(tmp_path, datetime(2026, 12, 7, 20, 0), 50)
    assert "hôm nay 12/50" in text and "còn 2 nhóm" in text


def test_bot_schedule_commands_and_tick(env):
    bot, tg, jobs, root = env
    (root / "Chay_Chrome.bat").write_text("@echo off\r\necho hi\r\n")
    bot.dispatch(msg("/lich them 08:00 chrome"))
    assert "TỰ ĐĂNG BÀI THẬT" in tg.all_text()
    data = sch.load_schedule(root)
    assert data["items"][0]["action"] == "chrome"
    bot.dispatch(msg("/lich them 99:00 chrome"))
    assert "Cú pháp" in tg.last()
    # đến giờ hẹn -> xếp việc vào hàng đợi, chạy đúng một lần trong ngày
    bot._schedule_tick(datetime(2026, 12, 7, 8, 1))
    assert "Đến giờ hẹn" in tg.all_text()
    n = len(tg.sent)
    bot._schedule_tick(datetime(2026, 12, 7, 8, 2))
    assert not any("Đến giờ hẹn" in t for _, t, _ in tg.sent[n:])
    # báo cáo tự động
    bot._schedule_tick(datetime(2026, 12, 7, 20, 1))
    assert "BÁO CÁO CRAZYTOP" in tg.all_text()
    bot.dispatch(msg("/lich tat 1"))
    assert sch.load_schedule(root)["items"][0]["enabled"] is False
    bot.dispatch(msg("/lich xoa 1"))
    assert sch.load_schedule(root)["items"] == []
