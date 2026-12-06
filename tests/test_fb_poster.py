"""Kiểm thử logic danh sách nhóm của fb_poster bằng trình duyệt giả (không đăng gì lên Facebook)."""
import threading

import pytest

from modules import fb_poster as fp


class FakePage:
    def goto(self, *a, **k): pass
    def set_default_timeout(self, *_): pass


class FakeCtx:
    pages = [FakePage()]
    def new_page(self): return FakePage()
    def close(self): pass


class FakePW:
    class chromium:
        @staticmethod
        def launch_persistent_context(**kw): return FakeCtx()
    def __enter__(self): return self
    def __exit__(self, *a): return False


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(fp, "LOGS_DIR", tmp_path / "logs")
    monkeypatch.setattr(fp, "ERROR_LOG", tmp_path / "logs" / "error.log")
    monkeypatch.setattr(fp, "sync_playwright", lambda: FakePW())
    monkeypatch.setattr(fp.time, "sleep", lambda *_: None)

    def make(name="CHROME", urls=("u1", "u2", "u3", "u4"), **kw):
        d = tmp_path / "data" / name.lower()
        d.mkdir(parents=True, exist_ok=True)
        groups = d / "groups.txt"
        groups.write_text("\n".join(urls) + "\n")
        poster = fp.FacebookGroupPoster(
            name=name, profile_dir=str(tmp_path / "prof"), groups_file=str(groups),
            content_file=str(d / "nd.txt"), pic_dir=str(d / "pic"), posted_file=str(d / "da_dang.txt"),
            log_file=str(tmp_path / "logs" / "x.log"), delay_min=0, delay_max=0,
            file_lock=threading.Lock(), **kw,
        )
        return poster, groups

    return make


def remaining(path):
    return [ln for ln in path.read_text().splitlines() if ln.strip()]


def test_success_marks_posted_and_removes(setup, monkeypatch):
    poster, groups = setup(urls=("u1", "u2"))
    monkeypatch.setattr(poster, "_post_one", lambda *a, **k: "DANG_THANH_CONG")
    poster.run()
    assert remaining(groups) == []
    assert remaining(poster.posted_file) == ["u1", "u2"]


def test_transient_error_keeps_group_until_third_failure(setup, monkeypatch):
    poster, groups = setup(urls=("u1",))
    def boom(*a, **k): raise RuntimeError("rớt mạng")
    monkeypatch.setattr(poster, "_post_one", boom)
    poster.run(); assert remaining(groups) == ["u1"]
    poster.run(); assert remaining(groups) == ["u1"]
    poster.run(); assert remaining(groups) == []


def test_permanent_skip_removes_immediately(setup, monkeypatch):
    poster, groups = setup(urls=("u1", "u2"))
    def fn(page, text, pics, url):
        if url == "u1": raise fp._SkipGroup("nhóm Chợ")
        return "DANG_THANH_CONG"
    monkeypatch.setattr(poster, "_post_one", fn)
    poster.run()
    assert remaining(groups) == [] and remaining(poster.posted_file) == ["u2"]


def test_daily_cap_stops_and_persists(setup, monkeypatch):
    poster, groups = setup(urls=("u1", "u2", "u3", "u4"), max_posts_per_day=2)
    monkeypatch.setattr(poster, "_post_one", lambda *a, **k: "DANG_THANH_CONG")
    poster.run()
    assert remaining(poster.posted_file) == ["u1", "u2"]
    assert remaining(groups) == ["u3", "u4"]
    poster.run()  # cùng ngày: không đăng thêm
    assert remaining(groups) == ["u3", "u4"]


def test_recycle_off_by_default(setup, monkeypatch):
    poster, groups = setup(urls=("u1",))
    monkeypatch.setattr(poster, "_post_one", lambda *a, **k: "DANG_THANH_CONG")
    poster.run()
    called = []
    monkeypatch.setattr(poster, "_post_one", lambda *a, **k: called.append(1) or "DANG_THANH_CONG")
    poster.run()  # hết nhóm mới -> không đăng lại
    assert called == [] and remaining(poster.posted_file) == ["u1"]


def test_recycle_when_enabled(setup, monkeypatch):
    poster, groups = setup(urls=("u1",), allow_recycle=True)
    monkeypatch.setattr(poster, "_post_one", lambda *a, **k: "DANG_THANH_CONG")
    poster.run()
    called = []
    monkeypatch.setattr(poster, "_post_one", lambda *a, **k: called.append(1) or "DANG_THANH_CONG")
    poster.run()
    assert called == [1]


def test_shards_do_not_overlap(setup, monkeypatch):
    a, groups = setup(name="CHROME", urls=("u1", "u2", "u3", "u4"), shard=(0, 2))
    seen = []
    monkeypatch.setattr(a, "_post_one", lambda p, t, pics, url: seen.append(url) or "DANG_THANH_CONG")
    a.run()
    assert seen == ["u1", "u3"]
    b, _ = setup(name="COCCOC", urls=("u1", "u2", "u3", "u4"), shard=(1, 2))
    seen2 = []
    monkeypatch.setattr(b, "_post_one", lambda p, t, pics, url: seen2.append(url) or "DANG_THANH_CONG")
    b.run()
    assert seen2 == ["u2", "u4"]


def test_explicit_groups_file_beats_merged(setup, tmp_path):
    (tmp_path / "merged_groups.txt").write_text("m1\nm2\n")
    poster, groups = setup(urls=("u1",), explicit_groups=True)
    assert poster._resolve_groups_source() == groups
    poster2, _ = setup(urls=("u1",), explicit_groups=False)
    assert poster2._resolve_groups_source().name == "merged_groups.txt"


def test_cli_accepts_groups_file_and_threadpool_imported():
    import argparse, inspect
    src = inspect.getsource(fp.main)
    assert "--groups-file" in src
    assert hasattr(fp, "ThreadPoolExecutor")


def test_has_shared_source(tmp_path):
    from modules.fb_poster import has_shared_source

    assert not has_shared_source(tmp_path)
    (tmp_path / "merged_groups.txt").write_text("\n \n")
    assert not has_shared_source(tmp_path)
    (tmp_path / "merged_groups.txt").write_text("https://facebook.com/groups/1\n")
    assert has_shared_source(tmp_path)
