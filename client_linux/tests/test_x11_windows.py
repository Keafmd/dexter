import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from x11_fakes import FakeDisplay, FakeWindow, WindowGone

from vla_client.screen import WindowInfo
from vla_protocol import Rect


def list_windows(display):
    windows = importlib.import_module("dexter_linux.x11.windows")
    return windows.list_windows(display, (WindowGone,))


def test_app_windows_are_listed_with_title_owner_and_root_rect():
    chrome = FakeWindow(
        7, ("google-chrome", "Google-chrome"), "Docs", "_NET_WM_WINDOW_TYPE_NORMAL", Rect(10, 20, 800, 600)
    )

    windows = list_windows(FakeDisplay([chrome]))

    assert windows == (WindowInfo(7, "Google-chrome", "Docs", Rect(10, 20, 800, 600)),)


def test_a_window_is_targeted_by_its_x11_window_id():
    window = FakeWindow(
        0x4200007, ("app", "App"), "Main", "_NET_WM_WINDOW_TYPE_NORMAL", Rect(0, 0, 300, 300)
    )

    assert list_windows(FakeDisplay([window]))[0].id == 0x4200007


def test_desktop_background_dock_and_small_windows_are_not_targets():
    background = FakeWindow(
        1, ("xfdesktop", "Xfdesktop"), "Desktop", "_NET_WM_WINDOW_TYPE_DESKTOP", Rect(0, 0, 1920, 1080)
    )
    dock = FakeWindow(3, ("panel", "Panel"), None, "_NET_WM_WINDOW_TYPE_DOCK", Rect(0, 1040, 1920, 200))
    tooltip = FakeWindow(2, ("app", "App"), None, "_NET_WM_WINDOW_TYPE_NORMAL", Rect(0, 0, 40, 40))

    assert list_windows(FakeDisplay([background, dock, tooltip])) == ()


def test_windows_are_ordered_from_largest_to_smallest():
    small = FakeWindow(1, ("a", "A"), "small", "_NET_WM_WINDOW_TYPE_NORMAL", Rect(0, 0, 200, 200))
    large = FakeWindow(2, ("b", "B"), "large", "_NET_WM_WINDOW_TYPE_NORMAL", Rect(0, 0, 900, 700))

    assert [window.id for window in list_windows(FakeDisplay([small, large]))] == [2, 1]


def test_a_window_without_a_title_has_an_empty_one():
    window = FakeWindow(1, ("a", "A"), None, "_NET_WM_WINDOW_TYPE_NORMAL", Rect(0, 0, 200, 200))

    assert list_windows(FakeDisplay([window]))[0].title == ""


def test_a_window_manager_with_no_app_windows_lists_nothing():
    assert list_windows(FakeDisplay([])) == ()


def test_listing_without_a_window_manager_fails_loud():
    with pytest.raises(RuntimeError, match="no window manager"):
        list_windows(FakeDisplay([], window_manager=False))


def test_a_window_that_closes_during_the_listing_is_left_out():
    open_window = FakeWindow(1, ("a", "A"), "open", "_NET_WM_WINDOW_TYPE_NORMAL", Rect(0, 0, 200, 200))
    closing = FakeWindow(2, ("b", "B"), "closing", "_NET_WM_WINDOW_TYPE_NORMAL", Rect(0, 0, 400, 400), gone=True)

    assert [window.id for window in list_windows(FakeDisplay([open_window, closing]))] == [1]
