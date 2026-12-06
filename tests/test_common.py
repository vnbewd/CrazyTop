"""Kiểm thử modules/common.py, keywords.json và việc các script chạy được bằng `python modules/xxx.py`."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from modules import common, fb_poster, merge_groups

ROOT = Path(__file__).resolve().parent.parent


def write_kw(tmp_path, data):
    p = tmp_path / "kw.json"
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_repo_keywords_file_is_valid():
    groups = common.load_keyword_groups(str(ROOT / "keywords.json"))
    assert groups and all(g["anchors"] and g["terms"] for g in groups)
    # file thật khớp với bộ mặc định dự phòng
    assert common.expand_keyword("bds", str(ROOT / "keywords.json")) == common.expand_keyword("bds", "/không/tồn/tại.json")


def test_expand_keyword_ignores_accents_and_case(tmp_path):
    path = write_kw(tmp_path, {"groups": [{"anchors": ["Ăn Vặt"], "terms": ["Đồ ăn", "snack"]}]})
    assert common.expand_keyword("an vat", path) == ["do an", "snack"]
    assert common.expand_keyword("ĂN VẶT", path) == ["do an", "snack"]
    assert common.expand_keyword("xe cộ", path) == []
    assert common.expand_keyword("", path) == []


@pytest.mark.parametrize("content", ["{không phải json", "[]", '{"groups": "oops"}', '{"groups": [{"anchors": ["a"]}]}'])
def test_bad_keywords_file_falls_back_to_default(tmp_path, content):
    p = tmp_path / "kw.json"
    p.write_text(content, encoding="utf-8")
    assert "bds" in common.expand_keyword("bds", str(p))


def test_user_edit_changes_filter_terms(tmp_path, monkeypatch):
    path = write_kw(tmp_path, {"groups": [{"anchors": ["bds"], "terms": ["chỉ một từ"]}]})
    monkeypatch.setattr(common, "KEYWORDS_FILE", path)
    assert fb_poster.build_filter_terms("bds") == ["bds", "chi mot tu"]


def test_load_urls_dedupes_and_cleans(tmp_path):
    f = tmp_path / "u.txt"
    f.write_text("https://m.facebook.com/groups/ABC/?x\nhttps://www.facebook.com/groups/abc\nrác\n/groups/joins/\n")
    assert common.load_urls_from_file(str(f)) == ["https://www.facebook.com/groups/abc/"]
    assert common.load_urls_from_file(str(tmp_path / "none.txt")) == []


def test_merge_warns_about_unverifiable_numeric_groups(tmp_path, capsys):
    f = tmp_path / "in.txt"
    f.write_text("https://www.facebook.com/groups/123456/\nhttps://www.facebook.com/groups/muabanre/\nhttps://www.facebook.com/groups/xecu/\n")
    out = tmp_path / "out.txt"
    merged = merge_groups.merge_group_files([str(f)], str(out), keyword="bds")
    assert len(merged) == 2  # muabanre (khớp từ mở rộng) + 123456 (ID số, không kiểm tra được)
    assert "ID số không kiểm tra được" in capsys.readouterr().out
    assert len(merge_groups.merge_group_files([str(f)], str(out), keyword="bds", strict_keyword=True)) == 1


@pytest.mark.parametrize("script", ["merge_groups", "find_joined_groups", "find_unjoined_groups", "fb_poster"])
def test_scripts_run_standalone_from_any_cwd(script, tmp_path):
    """brain chạy module bằng `python <đường dẫn>/modules/x.py`, sys.path[0] là thư mục modules chứ không phải gốc dự án."""
    res = subprocess.run(
        [sys.executable, str(ROOT / "modules" / f"{script}.py"), "--help"],
        cwd=tmp_path, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    assert "usage" in res.stdout.lower()


def test_merge_script_end_to_end(tmp_path):
    src = tmp_path / "in.txt"
    src.write_text("https://www.facebook.com/groups/muabanre/\nhttps://www.facebook.com/groups/muabanre/\n")
    out = tmp_path / "out.txt"
    res = subprocess.run(
        [sys.executable, str(ROOT / "modules" / "merge_groups.py"), "--inputs", str(src), "--output", str(out), "--keyword", "bds"],
        cwd=tmp_path, capture_output=True, text=True, timeout=60,
    )
    assert res.returncode == 0, res.stderr
    assert out.read_text().split() == ["https://www.facebook.com/groups/muabanre/"]
