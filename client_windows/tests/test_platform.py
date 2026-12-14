import sys

import pytest

if sys.platform != "win32":
    pytest.skip("the Windows platform runs on Windows", allow_module_level=True)

from dexter_client.platform import Platform
from dexter_windows import WindowsPlatform
from dexter_windows.capture import WgcFrameSource
from dexter_windows.desktop import WindowsDesktop
from dexter_windows.lock import WindowsScreenLock


@pytest.fixture
def local_app_data(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def test_the_platform_builds_the_windows_parts(local_app_data):
    platform = WindowsPlatform()
    assert isinstance(platform, Platform)
    assert isinstance(platform.desktop(), WindowsDesktop)
    assert isinstance(platform.capture(), WgcFrameSource)
    assert isinstance(platform.screen_lock(), WindowsScreenLock)


def test_the_desktop_lists_the_displays_the_capture_can_start_on(local_app_data):
    platform = WindowsPlatform()
    displays = platform.desktop().display_rects()
    assert displays
    assert all(rect.w > 0 and rect.h > 0 for rect in displays)


def test_the_screen_lock_lives_under_the_local_app_data_folder(local_app_data):
    lock = WindowsPlatform().screen_lock()
    lock.acquire()
    try:
        assert (local_app_data / "Dexter" / "screen.lock").exists()
    finally:
        lock.release()


def test_the_mouse_watch_starts_and_stops(local_app_data):
    failures: list[Exception] = []
    watch = WindowsPlatform().watch_mouse(lambda _at: None, failures.append)
    watch.stop()
    assert failures == []
