import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


import pytest


@pytest.fixture(autouse=True)
def _isolate_sqlite(tmp_path, monkeypatch):
    """Không để test ghi vào cơ sở dữ liệu thật của dự án."""
    try:
        from modules import post_verifier, task_manager

        monkeypatch.setattr(task_manager, "DB_PATH", str(tmp_path / "tm.db"))
        monkeypatch.setattr(post_verifier, "DB_PATH", str(tmp_path / "pv.db"))
    except Exception:
        pass
