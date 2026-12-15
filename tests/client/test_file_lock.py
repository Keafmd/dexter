import multiprocessing
import os
import sys

import pytest

from dexter_client.adapter import Holder, ScreenBusy
from dexter_client.file_lock import FileScreenLock
from tests.client.lock_holder import hold

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="flock is not available on Windows")


def test_acquire_writes_the_holder_and_release_clears_it(tmp_path):
    lock = FileScreenLock(tmp_path)
    lock.acquire()
    pid, _, started_at = (tmp_path / "screen.lock").read_text().partition(" ")
    assert pid == str(os.getpid())
    assert started_at
    lock.release()
    assert (tmp_path / "screen.lock").read_text() == ""


def test_the_same_process_cannot_acquire_twice(tmp_path):
    lock = FileScreenLock(tmp_path)
    lock.acquire()
    with pytest.raises(RuntimeError, match="already holds"):
        lock.acquire()
    lock.release()


def test_release_is_safe_to_repeat(tmp_path):
    lock = FileScreenLock(tmp_path)
    lock.acquire()
    lock.release()
    lock.release()


def test_another_process_gets_screen_busy_with_the_holder(tmp_path):
    context = multiprocessing.get_context("spawn")
    ready, release = context.Event(), context.Event()
    child = context.Process(target=hold, args=(str(tmp_path), ready, release))
    child.start()
    try:
        assert ready.wait(30)
        with pytest.raises(ScreenBusy) as busy:
            FileScreenLock(tmp_path).acquire()
        assert isinstance(busy.value.holder, Holder)
        assert busy.value.holder.pid == child.pid
        assert str(child.pid) in str(busy.value)
    finally:
        release.set()
        child.join(30)
    lock = FileScreenLock(tmp_path)
    lock.acquire()
    lock.release()


def test_creates_the_missing_directory(tmp_path):
    lock = FileScreenLock(tmp_path / "a" / "b")
    lock.acquire()
    assert (tmp_path / "a" / "b" / "screen.lock").exists()
    lock.release()
