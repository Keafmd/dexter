import errno
import os
import subprocess
import sys
from dataclasses import dataclass

import pytest

if sys.platform != "win32":
    pytest.skip("the Windows screen lock runs on Windows", allow_module_level=True)

from dexter_adapter_windows import lock as lock_module
from dexter_adapter_windows.lock import WindowsScreenLock
from dexter_client.adapter import Holder, ScreenBusy

HOLDER = (
    "import os\n"
    "import sys\n"
    "from dexter_adapter_windows.lock import WindowsScreenLock\n"
    "lock = WindowsScreenLock(sys.argv[1])\n"
    "lock.acquire()\n"
    "print('held', os.getpid(), flush=True)\n"
    "sys.stdin.readline()\n"
    "lock.release()\n"
)
HOLDER_WAIT_S = 30


@dataclass(frozen=True)
class HeldScreen:
    process: subprocess.Popen
    pid: int


@pytest.fixture
def holder(tmp_path):
    process = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(tmp_path)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    )
    try:
        word, pid = process.stdout.readline().split()
        assert word == "held"
        yield HeldScreen(process, int(pid))
    finally:
        process.kill()
        process.wait(HOLDER_WAIT_S)
        process.stdin.close()
        process.stdout.close()


def test_acquire_writes_the_holder_and_release_clears_it(tmp_path):
    lock = WindowsScreenLock(tmp_path)
    lock.acquire()
    pid, _, started_at = (tmp_path / "screen.lock").read_text().partition(" ")
    assert pid.isdigit()
    assert started_at
    lock.release()
    assert (tmp_path / "screen.lock").read_text() == ""


def test_the_same_process_cannot_acquire_twice(tmp_path):
    lock = WindowsScreenLock(tmp_path)
    lock.acquire()
    with pytest.raises(RuntimeError, match="already holds"):
        lock.acquire()
    lock.release()


def test_release_is_safe_to_repeat(tmp_path):
    lock = WindowsScreenLock(tmp_path)
    lock.acquire()
    lock.release()
    lock.release()


def test_creates_the_missing_directory(tmp_path):
    lock = WindowsScreenLock(tmp_path / "a" / "b")
    lock.acquire()
    assert (tmp_path / "a" / "b" / "screen.lock").exists()
    lock.release()


def test_another_process_gets_screen_busy_and_can_read_who_holds_the_screen(tmp_path, holder):
    with pytest.raises(ScreenBusy) as busy:
        WindowsScreenLock(tmp_path).acquire()
    assert isinstance(busy.value.holder, Holder)
    assert busy.value.holder.pid == holder.pid
    assert busy.value.holder.started_at
    assert str(holder.pid) in str(busy.value)


def test_the_screen_is_free_again_after_the_holder_is_killed(tmp_path, holder):
    holder.process.kill()
    holder.process.wait(HOLDER_WAIT_S)
    lock = WindowsScreenLock(tmp_path)
    lock.acquire()
    assert (tmp_path / "screen.lock").read_text().split(" ")[0] == str(os.getpid())
    lock.release()


def test_the_screen_is_free_again_after_a_normal_release_by_the_holder(tmp_path, holder):
    holder.process.stdin.write("\n")
    holder.process.stdin.flush()
    assert holder.process.wait(HOLDER_WAIT_S) == 0
    lock = WindowsScreenLock(tmp_path)
    lock.acquire()
    lock.release()


def test_an_unexpected_lock_error_is_not_reported_as_a_busy_screen(tmp_path, monkeypatch):
    def refuse(_fd, _mode, _size):
        raise OSError(errno.EIO, "disk failure")

    monkeypatch.setattr(lock_module.msvcrt, "locking", refuse)
    lock = WindowsScreenLock(tmp_path)
    with pytest.raises(OSError, match="cannot take the screen lock") as failed:
        lock.acquire()
    assert not isinstance(failed.value, ScreenBusy)
    assert lock.fd is None


def leave_holder(tmp_path, pid):
    (tmp_path / "screen.lock").write_text(f"{pid} 2026-12-15T17:00:00+00:00")


def test_a_running_process_is_running_and_a_killed_one_is_not(holder):
    assert lock_module.process_running(os.getpid())
    holder.process.kill()
    holder.process.wait(HOLDER_WAIT_S)
    assert not lock_module.process_running(holder.pid)


def test_the_lock_of_a_dead_holder_is_taken_once_windows_frees_it(tmp_path, monkeypatch):
    leave_holder(tmp_path, 4242)
    real_try_lock = lock_module.try_lock
    attempts = []

    def free_on_the_third_try(fd):
        attempts.append(fd)
        return len(attempts) >= 3 and real_try_lock(fd)

    monkeypatch.setattr(lock_module, "try_lock", free_on_the_third_try)
    monkeypatch.setattr(lock_module, "process_running", lambda pid: False)
    lock = WindowsScreenLock(tmp_path)
    lock.acquire()
    assert len(attempts) == 3
    assert (tmp_path / "screen.lock").read_text().split(" ")[0] == str(os.getpid())
    lock.release()


def test_a_dead_holder_whose_lock_never_frees_still_reports_a_busy_screen(tmp_path, monkeypatch):
    leave_holder(tmp_path, 4242)
    monkeypatch.setattr(lock_module, "DEAD_HOLDER_RELEASE_S", 0.2)
    monkeypatch.setattr(lock_module, "try_lock", lambda fd: False)
    monkeypatch.setattr(lock_module, "process_running", lambda pid: False)
    lock = WindowsScreenLock(tmp_path)
    with pytest.raises(ScreenBusy) as busy:
        lock.acquire()
    assert busy.value.holder.pid == 4242
    assert lock.fd is None


def test_a_running_holder_reports_a_busy_screen_without_waiting(tmp_path, monkeypatch):
    leave_holder(tmp_path, 4242)
    attempts = []

    def refuse(fd):
        attempts.append(fd)
        return False

    monkeypatch.setattr(lock_module, "try_lock", refuse)
    monkeypatch.setattr(lock_module, "process_running", lambda pid: True)
    with pytest.raises(ScreenBusy):
        WindowsScreenLock(tmp_path).acquire()
    assert len(attempts) == 1
