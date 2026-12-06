"""Kiểm thử luồng bot bằng Telegram giả: phân quyền, xác nhận bằng nút, hàng đợi, nhận file, dừng khẩn cấp."""
import sys
import time

import pytest

import config
import telegram_bot as tb
from job_queue import JobManager

OWNER = 111


class FakeTG:
    def __init__(self):
        self.sent = []  # (chat_id, text, keyboard)
        self.docs = []
        self.callbacks = []
        self.cleared = []
        self.files = {}

    def send(self, chat_id, text, keyboard=None):
        self.sent.append((chat_id, text, keyboard))

    def send_document(self, chat_id, path, caption=""):
        self.docs.append(path)

    def download_bytes(self, file_id, max_bytes):
        return self.files[file_id]

    def answer_callback(self, cid, text=""):
        self.callbacks.append(cid)

    def clear_keyboard(self, chat_id, message_id):
        self.cleared.append(message_id)

    def call(self, *a, **k):
        return None

    def last(self):
        return self.sent[-1][1]

    def all_text(self):
        return "\n".join(t for _, t, _ in self.sent)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ALLOWED_USER_ID", OWNER)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(config, "DOWNLOADS_DIR", tmp_path / "downloads")
    monkeypatch.setattr(tb, "BASE_DIR", tmp_path)
    monkeypatch.setattr(tb.brain, "BASE_DIR", str(tmp_path))
    (tmp_path / "modules").mkdir()
    tg = FakeTG()
    jobs = JobManager(tmp_path / "logs", timeout_sec=30)
    bot = tb.CrazyTopBot(tg, jobs)
    return bot, tg, jobs, tmp_path


def msg(text=None, user=OWNER, chat_type="private", **extra):
    m = {"from": {"id": user}, "chat": {"id": user, "type": chat_type}, **extra}
    if text is not None:
        m["text"] = text
    return {"update_id": 1, "message": m}


def wait_for(cond, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_stranger_and_group_are_ignored(env):
    bot, tg, *_ = env
    bot.dispatch(msg("/menu", user=999))
    bot.dispatch(msg("/menu", chat_type="group"))
    assert tg.sent == []


def test_owner_gets_menu(env):
    bot, tg, *_ = env
    bot.dispatch(msg("/menu"))
    assert tg.sent and tg.sent[-1][2]


def test_plan_requires_confirmation_then_runs(env):
    bot, tg, jobs, root = env
    script = root / "modules" / "find_joined_groups.py"
    script.write_text("print('xong')\nopen('joined_chrome.txt','w').write('https://www.facebook.com/groups/a/\\n')\n")
    bot.dispatch(msg("tìm nhóm bds đã tham gia trên chrome"))
    text, kb = tg.sent[-1][1], tg.sent[-1][2]
    assert "FIND_JOINED" in text and kb and kb[0][0][1].startswith("run:")
    # chưa bấm nút thì chưa chạy gì
    assert jobs.status()["current"] is None and not (root / "joined_chrome.txt").exists()

    token_data = kb[0][0][1]
    bot.dispatch({"update_id": 2, "callback_query": {"id": "c1", "from": {"id": OWNER}, "data": token_data,
                                                      "message": {"message_id": 7, "chat": {"id": OWNER}}}})
    assert wait_for(lambda: "Hoàn tất" in tg.all_text())
    assert (root / "joined_chrome.txt").exists()
    assert "joined_chrome.txt: 0 -> 1" in tg.all_text()


def test_cancel_button_runs_nothing(env):
    bot, tg, jobs, root = env
    (root / "modules" / "find_joined_groups.py").write_text("open('x.txt','w')")
    bot.dispatch(msg("tìm nhóm đã tham gia"))
    no = tg.sent[-1][2][0][1][1]
    bot.dispatch({"update_id": 2, "callback_query": {"id": "c", "from": {"id": OWNER}, "data": no,
                                                      "message": {"message_id": 1, "chat": {"id": OWNER}}}})
    assert "Đã hủy" in tg.last()
    time.sleep(0.3)
    assert not (root / "x.txt").exists()


def test_callback_from_stranger_is_ignored(env):
    bot, tg, *_ = env
    bot.dispatch({"update_id": 2, "callback_query": {"id": "c", "from": {"id": 5}, "data": "m:stop",
                                                      "message": {"message_id": 1, "chat": {"id": 5}}}})
    assert tg.sent == [] and tg.callbacks == []


def test_missing_script_reports_problem(env):
    bot, tg, *_ = env
    bot.dispatch(msg("đăng bài chrome"))
    assert "Không chạy được" in tg.last()


def test_nd_writes_files_with_backup(env):
    bot, tg, _, root = env
    bot.dispatch(msg("nd 12: Bán nhà đẹp"))
    for br in ("chrome", "coccoc"):
        assert (config.DATA_DIR / br / "noidung.txt").read_text(encoding="utf-8") == "Bán nhà đẹp"
    bot.dispatch(msg("nd 1: Mới"))
    assert (config.DATA_DIR / "chrome" / "noidung.txt.bak").read_text(encoding="utf-8") == "Bán nhà đẹp"
    assert (config.DATA_DIR / "coccoc" / "noidung.txt").read_text(encoding="utf-8") == "Bán nhà đẹp"


def test_txt_requires_alias_and_is_sanitized(env):
    bot, tg, *_ = env
    tg.files["f1"] = "https://www.facebook.com/groups/a/\nhttps://www.facebook.com/groups/b/\n".encode()
    doc = {"file_id": "f1", "file_name": "../../groups.txt"}
    bot.dispatch(msg(document=doc))
    assert "caption" in tg.last() and not (config.DATA_DIR / "chrome").exists()
    bot.dispatch(msg(document=doc, caption="2"))
    assert (config.DATA_DIR / "coccoc" / "groups.txt").exists()
    assert not (config.DATA_DIR / "chrome" / "groups.txt").exists()
    assert "2 dòng" in tg.last()


def test_binary_and_wrong_type_rejected(env):
    bot, tg, *_ = env
    tg.files["f2"] = b"\xff\xfe\x00\x80\x81"
    bot.dispatch(msg(document={"file_id": "f2", "file_name": "a.txt"}, caption="1"))
    assert "UTF-8" in tg.last()
    bot.dispatch(msg(document={"file_id": "f3", "file_name": "evil.py"}, caption="1"))
    assert "Chỉ nhận" in tg.last()


def test_photo_saved_per_alias(env):
    bot, tg, *_ = env
    tg.files["p1"] = b"JPEGDATA"
    bot.dispatch(msg(photo=[{"file_id": "p0", "file_unique_id": "u0"}, {"file_id": "p1", "file_unique_id": "u1"}], caption="1"))
    assert len(list((config.DATA_DIR / "chrome" / "pic").glob("*.jpg"))) == 1
    assert not (config.DATA_DIR / "coccoc").exists()


def test_emergency_stop_kills_running_and_drops_queue(env):
    bot, tg, jobs, root = env
    (root / "Chay_Chrome.bat").write_text("")
    from job_queue import Job, Step

    long = Job("dài", [Step("s", [sys.executable, "-c", "import time;time.sleep(60)"])])
    jobs.submit(long)
    jobs.submit(Job("chờ", [Step("s", [sys.executable, "-c", "print(1)"])]))
    assert wait_for(lambda: jobs.status()["current"] is not None)
    bot.dispatch(msg("/dung"))
    assert "Đã dừng khẩn cấp" in tg.last() and "dài" in tg.last() and "chờ" in tg.last()
    assert wait_for(lambda: jobs.status()["current"] is None)
    assert long.status == "stopped"


def test_stop_with_nothing_running(env):
    bot, tg, *_ = env
    bot.dispatch(msg("/dung"))
    assert "Không có tác vụ" in tg.last()


def test_video_url_goes_to_queue_not_llm(env):
    bot, tg, jobs, root = env
    (root / "modules" / "video_downloader.py").write_text(
        "import sys,os\nprint('ok')\nos.makedirs('downloads',exist_ok=True)\n"
        "open('downloads/v.mp3','wb').write(b'x')\nprint('RESULT_FILE='+os.path.abspath('downloads/v.mp3'))\n"
    )
    config.DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    bot.dispatch(msg("nhạc https://youtu.be/abc"))
    assert "Tách nhạc MP3" in tg.last() or "Tác vụ" in tg.last()
    assert wait_for(lambda: "Hoàn tất" in tg.all_text())
    assert wait_for(lambda: len(tg.docs) == 1)


def test_result_file_outside_downloads_not_sent(env):
    bot, tg, _, root = env
    secret = root / "secret.txt"
    secret.write_text("x")
    bot._send_result_file(OWNER, str(secret))
    assert tg.docs == [] and "ngoài thư mục downloads" in tg.last()


def test_flush_backlog_skips_old_updates(env):
    bot, tg, *_ = env
    tg.call = lambda method, **kw: [{"update_id": 41}, {"update_id": 42}]
    bot._flush_backlog()
    assert bot.offset == 43
