import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import x11_support
from x11_support import require_display, wait_until, x11

from vla_protocol import Rect


@pytest.fixture
def desktop():
    require_display()
    return x11("desktop").X11Desktop()


def test_the_desktop_has_one_display_the_size_of_the_screen(desktop):
    width, height = x11_support.screen_size()

    assert desktop.display_rects() == (Rect(0, 0, width, height),)


def test_a_real_window_is_listed_by_its_x11_window_id(desktop):
    display = x11_support.xdisplay.Display()
    screen = display.screen()
    window = screen.root.create_window(
        120, 80, 420, 310, 0, screen.root_depth, x11_support.X.InputOutput, x11_support.X.CopyFromParent
    )
    window.set_wm_class("dexter-test", "DexterTest")
    window.set_wm_name("Dexter test window")
    window.map()
    display.sync()
    try:

        def listed() -> bool:
            return any(info.id == window.id for info in desktop.list_windows())

        wait_until(listed, "the window manager to list the new window")
        info = next(info for info in desktop.list_windows() if info.id == window.id)
    finally:
        window.destroy()
        display.sync()
        display.close()

    assert info.owner == "DexterTest"
    assert info.title == "Dexter test window"
    assert (info.rect.w, info.rect.h) == (420, 310)
    assert info.label == "DexterTest - Dexter test window"


def test_without_a_display_the_desktop_refuses_to_open(monkeypatch):
    require_display()
    monkeypatch.delenv("DISPLAY")

    with pytest.raises(RuntimeError, match="DISPLAY"):
        x11("desktop").X11Desktop()
