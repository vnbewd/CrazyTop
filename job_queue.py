"""Hàng đợi tác vụ cho CrazyTop: mỗi lúc chỉ chạy MỘT việc, có thể dừng khẩn cấp.

Vì sao cần: các tác vụ tự động hóa dùng chung profile trình duyệt và các file danh sách nhóm.
Nếu hai việc chạy cùng lúc sẽ tranh nhau trình duyệt và ghi đè file của nhau.
"""
from __future__ import annotations

import itertools
import logging
import os
import queue
import signal
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

log = logging.getLogger("crazytop.jobs")
IS_WINDOWS = os.name == "nt"
MARKER_PREFIX = "RESULT_FILE="


@dataclass
class Step:
    title: str
    cmd: list
    cwd: Optional[Path] = None
    # Chỉ chạy bước này nếu các file này đã tồn tại (vd: bước lọc cần file do bước tìm nhóm tạo ra)
    requires: list = field(default_factory=list)


@dataclass
class Job:
    title: str
    steps: list
    on_start: Optional[Callable[["Job"], None]] = None
    on_done: Optional[Callable[["Job"], None]] = None
    id: int = 0
    context: dict = field(default_factory=dict)
    markers: list = field(default_factory=list)  # giá trị các dòng RESULT_FILE=...
    tail: deque = field(default_factory=lambda: deque(maxlen=25))
    notes: list = field(default_factory=list)
    status: str = "queued"  # queued | running | done | failed | stopped | timeout
    step_index: int = 0
    started_at: float = 0.0
    finished_at: float = 0.0


def _safe_call(fn: Optional[Callable], job: Job) -> None:
    if fn is None:
        return
    try:
        fn(job)
    except Exception:  # không để lỗi callback làm chết luồng xử lý
        log.exception("Callback của tác vụ #%s bị lỗi", job.id)


class JobManager:
    def __init__(self, logs_dir: Path, timeout_sec: int = 4 * 3600):
        self.logs_dir = Path(logs_dir) / "jobs"
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self.timeout_sec = timeout_sec
        self._q: "queue.Queue[Job]" = queue.Queue()
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self.current: Optional[Job] = None
        self._proc: Optional[subprocess.Popen] = None
        self._stop_requested = False
        self._timed_out = False
        threading.Thread(target=self._loop, name="job-worker", daemon=True).start()

    # ------------------------------------------------------------------ API
    def submit(self, job: Job) -> int:
        """Đưa tác vụ vào hàng đợi. Trả về số tác vụ đang ở phía trước (0 = chạy ngay)."""
        job.id = next(self._ids)
        with self._lock:
            ahead = self._q.qsize() + (1 if self.current else 0)
        self._q.put(job)
        return ahead

    def stop(self) -> dict:
        """Dừng khẩn cấp: bỏ hàng đợi và kết thúc cả cây tiến trình của tác vụ đang chạy."""
        dropped: list[Job] = []
        while True:
            try:
                dropped.append(self._q.get_nowait())
            except queue.Empty:
                break
        with self._lock:
            cur, proc = self.current, self._proc
            if cur:
                self._stop_requested = True
        if proc:
            self._kill_tree(proc)
        return {"running": cur.title if cur else None, "dropped": [j.title for j in dropped]}

    def status(self) -> dict:
        with self._lock:
            cur = self.current
        with self._q.mutex:
            queued = [j.title for j in list(self._q.queue)]
        info: dict = {"queued": queued, "current": None}
        if cur:
            info["current"] = {
                "id": cur.id,
                "title": cur.title,
                "step": f"{cur.step_index + 1}/{len(cur.steps)}",
                "running_for": int(time.time() - cur.started_at),
                "tail": list(cur.tail)[-6:],
            }
        return info

    # ------------------------------------------------------------- internals
    def _loop(self) -> None:
        while True:
            job = self._q.get()
            with self._lock:
                self.current = job
                self._stop_requested = False
                self._timed_out = False
            job.status = "running"
            job.started_at = time.time()
            _safe_call(job.on_start, job)
            try:
                self._run_job(job)
            except Exception as exc:
                log.exception("Tác vụ #%s lỗi bất ngờ", job.id)
                job.status = "failed"
                job.notes.append(f"Lỗi nội bộ: {exc}")
            finally:
                job.finished_at = time.time()
                with self._lock:
                    self.current = None
                    self._proc = None
                _safe_call(job.on_done, job)

    def _run_job(self, job: Job) -> None:
        log_path = self.logs_dir / f"job_{job.id:04d}.log"
        with log_path.open("a", encoding="utf-8") as lf:
            lf.write(f"=== {job.title} ===\n")
            for i, step in enumerate(job.steps):
                job.step_index = i
                if self._stop_requested:
                    job.status = "stopped"
                    return
                missing = [str(r) for r in step.requires if not Path(r).exists()]
                if missing:
                    note = f"Bỏ qua bước '{step.title}' vì chưa có file: {', '.join(Path(m).name for m in missing)}"
                    job.notes.append(note)
                    lf.write(note + "\n")
                    continue

                lf.write(f"--- {step.title}: {' '.join(map(str, step.cmd))}\n")
                lf.flush()
                rc = self._run_step(job, step, lf)

                if self._stop_requested:
                    job.status = "stopped"
                    return
                if self._timed_out:
                    job.status = "timeout"
                    job.notes.append(f"Quá {self.timeout_sec // 60} phút nên đã bị dừng.")
                    return
                if rc != 0:
                    job.status = "failed"
                    job.notes.append(f"Bước '{step.title}' kết thúc với mã lỗi {rc}.")
                    return
            job.status = "done"

    def _run_step(self, job: Job, step: Step, logfile) -> int:
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        kwargs: dict = {}
        if IS_WINDOWS:
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(
                subprocess, "CREATE_NO_WINDOW", 0
            )
        else:
            kwargs["start_new_session"] = True  # để kill được cả nhóm tiến trình con
        try:
            proc = subprocess.Popen(
                [str(c) for c in step.cmd],
                cwd=str(step.cwd) if step.cwd else None,
                stdin=subprocess.DEVNULL,  # file .bat có "pause" sẽ không treo chờ phím
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                **kwargs,
            )
        except (OSError, ValueError) as exc:
            job.notes.append(f"Không chạy được '{step.title}': {exc}")
            return 127

        with self._lock:
            self._proc = proc
        timer = threading.Timer(self.timeout_sec, self._on_timeout, args=(proc,))
        timer.daemon = True
        timer.start()
        try:
            assert proc.stdout is not None
            for raw in proc.stdout:
                line = raw.rstrip("\r\n")
                logfile.write(line + "\n")
                if line.startswith(MARKER_PREFIX):
                    job.markers.append(line[len(MARKER_PREFIX):].strip())
                elif line.strip():
                    job.tail.append(line)
            return proc.wait()
        finally:
            timer.cancel()
            if proc.poll() is None:
                self._kill_tree(proc)
            if proc.stdout is not None:
                proc.stdout.close()
            logfile.flush()

    def _on_timeout(self, proc: subprocess.Popen) -> None:
        self._timed_out = True
        self._kill_tree(proc)

    @staticmethod
    def _kill_tree(proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            if IS_WINDOWS:
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
            else:
                pgid = os.getpgid(proc.pid)
                os.killpg(pgid, signal.SIGTERM)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(pgid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
        except Exception:
            log.exception("Không kill được cây tiến trình %s", proc.pid)


def close_all_browsers() -> str:
    """Đóng TẤT CẢ Chrome và Cốc Cốc trên máy (kể cả cửa sổ bạn đang dùng). Chỉ chạy khi người dùng bấm xác nhận."""
    if not IS_WINDOWS:
        return "Chức năng này chỉ có trên Windows."
    done = []
    for exe in ("chrome.exe", "browser.exe"):
        res = subprocess.run(["taskkill", "/IM", exe, "/F"], capture_output=True, text=True, check=False)
        done.append(f"{exe}: {'đã đóng' if res.returncode == 0 else 'không có tiến trình'}")
    return "\n".join(done)
