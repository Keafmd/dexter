import importlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from x11_support import require_display

from dexter_client.permissions import Permissions
from vla_client.screen import Desktop, PixelFrameSource


@pytest.fixture
def platform():
    require_display()
    return importlib.import_module("dexter_linux.x11").X11Platform()


def test_the_platform_hands_out_a_working_desktop_and_frame_source(platform):
    desktop, source = platform.desktop(), platform.capture()

    assert isinstance(desktop, Desktop)
    assert isinstance(source, PixelFrameSource)
    source.start(desktop.display_rects()[0])
    try:
        source.check()
    finally:
        source.stop()


def test_the_permission_context_gives_the_session_its_permissions(platform):
    with platform.permissions() as permissions:
        assert isinstance(permissions, Permissions)
        assert permissions.missing() == []


def test_the_watch_the_platform_hands_out_stops(platform):
    watch = platform.watch_mouse(lambda _at: None, lambda _error: None)
    watch.stop()
