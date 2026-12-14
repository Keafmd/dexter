import sys

import pytest

from dexter_adapter_linux.lock import lock_directory, screen_lock
from dexter_client.adapter import ScreenBusy

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Linux lock path needs flock")


def test_lock_lives_under_the_runtime_dir(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    assert lock_directory() == tmp_path / "dexter"
    assert screen_lock().path == tmp_path / "dexter" / "screen.lock"


def test_missing_runtime_dir_fails_loudly(monkeypatch):
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    with pytest.raises(RuntimeError, match="XDG_RUNTIME_DIR"):
        screen_lock()


def test_empty_runtime_dir_fails_loudly(monkeypatch):
    monkeypatch.setenv("XDG_RUNTIME_DIR", "")
    with pytest.raises(RuntimeError, match="XDG_RUNTIME_DIR"):
        lock_directory()


def test_two_locks_on_the_same_runtime_dir_exclude_each_other(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    first, second = screen_lock(), screen_lock()
    first.acquire()
    try:
        with pytest.raises(ScreenBusy):
            second.acquire()
    finally:
        first.release()
