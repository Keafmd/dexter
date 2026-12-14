import importlib
import sys
from pathlib import Path

import pytest
from wayland_fakes import FakeBus, child_command, wl

import dexter_linux
from dexter_client.permissions import Permission, PermissionMissing
from dexter_client.platform import Platform
from vla_protocol import Platform as ProtocolPlatform
from vla_protocol import Rect

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Wayland backend needs a POSIX system")

DISPLAY = Rect(0, 0, 1280, 800)


def make(bus=None, **kwargs):
    bus = bus or FakeBus()
    platform = wl("platform").WaylandPlatform(None, bus_factory=lambda: bus, child_command=child_command(), **kwargs)
    return platform, bus


def test_the_platform_satisfies_the_contract_and_names_itself_linux():
    platform, _ = make()
    assert isinstance(platform, Platform)
    assert platform.name is ProtocolPlatform.LINUX


def test_the_package_exports_the_platform_and_the_store_protocol():
    package = importlib.import_module("dexter_linux.wayland")
    assert package.__all__ == ["RestoreTokenStore", "WaylandPlatform"]


def test_the_lazy_package_export_reaches_the_wayland_platform():
    assert dexter_linux.WaylandPlatform is wl("platform").WaylandPlatform


def test_the_screen_lock_is_the_shared_linux_lock(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    platform, _ = make()
    assert platform.screen_lock().path == tmp_path / "dexter" / "screen.lock"


@pytest.mark.parametrize("operation", ["desktop", "capture", "watch"])
def test_every_operation_before_approval_names_the_call_order(operation):
    platform, bus = make()
    attempt = (lambda: platform.watch_mouse(lambda at: None, lambda error: None)) if operation == "watch" else getattr(platform, operation)
    with platform.permissions(), pytest.raises(RuntimeError, match=r"platform\.permissions\(\) first") as caught:
        attempt()
    assert not isinstance(caught.value, PermissionMissing)
    assert bus.calls == []


@pytest.mark.parametrize("operation", ["desktop", "capture", "watch"])
def test_every_operation_outside_the_permissions_context_names_the_call_order(operation):
    platform, _ = make()
    attempt = (lambda: platform.watch_mouse(lambda at: None, lambda error: None)) if operation == "watch" else getattr(platform, operation)
    with pytest.raises(RuntimeError, match="one session at a time"):
        attempt()


def test_opening_runs_permissions_then_the_child_and_watcher_then_capture(monkeypatch):
    events = []
    capture = wl("capture")
    real_start = capture.CaptureChild.start

    def start(self):
        events.append("child started")
        real_start(self)

    monkeypatch.setattr(capture.CaptureChild, "start", start)
    platform, bus = make()
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
        events.append("approved")
        assert "child started" not in events
        watch = platform.watch_mouse(lambda at: None, lambda error: None)
        events.append("watching")
        source = platform.capture()
        source.start(DISPLAY)
        events.append("capturing")
        desktop = platform.desktop()
        assert desktop.display_rects() == (DISPLAY,)
        watch.stop()
    assert events == ["approved", "child started", "watching", "capturing"]
    assert bus.names().index("Start") < bus.names().index("OpenPipeWireRemote")
    assert platform.link is None


def test_capture_and_the_watcher_share_one_child(monkeypatch):
    started = []
    capture = wl("capture")
    real_start = capture.CaptureChild.start
    monkeypatch.setattr(capture.CaptureChild, "start", lambda self: (started.append(self), real_start(self)))
    platform, _ = make()
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
        watch = platform.watch_mouse(lambda at: None, lambda error: None)
        platform.capture().start(DISPLAY)
        watch.stop()
    assert len(started) == 1


def test_leaving_the_context_stops_the_child_and_the_portal_session():
    platform, bus = make()
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
        watch = platform.watch_mouse(lambda at: None, lambda error: None)
        child = platform.link.child
    assert child.process.poll() is not None
    assert bus.names().count("Close") == 1
    assert bus.bus_closed
    assert not watch.thread.is_alive()


def test_a_missing_capture_executable_fails_before_any_dialog_and_names_the_file():
    bus = FakeBus()
    platform = wl("platform").WaylandPlatform(
        None, bus_factory=lambda: bus, child_command=["/nowhere/dexter-wayland-capture"]
    )
    with pytest.raises(wl("platform").MissingCaptureChild, match="/nowhere/dexter-wayland-capture"):
        with platform.permissions():
            pass
    assert bus.calls == []


def test_the_default_child_lives_inside_the_package():
    command = wl("platform").default_child_command()
    assert command == [str(Path(wl("platform").__file__).with_name("dexter-wayland-capture"))]


def test_a_denied_prompt_leaves_nothing_open_and_a_new_context_can_try_again():
    denied = FakeBus(responses={"Start": (1, {})})
    allowed = FakeBus()
    queue = [denied, allowed]
    platform = wl("platform").WaylandPlatform(None, bus_factory=lambda: queue.pop(0), child_command=child_command())
    with platform.permissions() as permissions:
        with pytest.raises(PermissionMissing, match="cancelled the start request"):
            permissions.request(Permission.SCREEN_SHARING)
        assert permissions.missing()
        assert platform.link is None
        with pytest.raises(RuntimeError, match="platform.permissions"):
            platform.desktop()
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
        assert permissions.missing() == []
    assert denied.bus_closed
    assert allowed.bus_closed
