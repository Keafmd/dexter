import subprocess
import sys
from pathlib import Path

import pytest

import dexter_mac
from dexter_client.file_lock import FileScreenLock
from dexter_client.permissions import Permissions
from dexter_client.platform import Platform
from dexter_mac import MacPlatform
from dexter_mac import platform as platform_module
from dexter_mac.desktop import MacDesktop
from dexter_mac.frames import SckFrameSource
from dexter_mac.permissions import MacPermissions
from vla_client.screen import Desktop
from vla_protocol import Platform as ProtocolPlatform


@pytest.fixture(scope="module")
def mac() -> MacPlatform:
    return MacPlatform()


def test_the_mac_platform_satisfies_the_platform_contract(mac):
    assert isinstance(mac, Platform)
    assert mac.name is ProtocolPlatform.MACOS


def test_the_desktop_is_one_shared_mac_desktop(mac):
    assert isinstance(mac.desktop(), MacDesktop)
    assert isinstance(mac.desktop(), Desktop)
    assert mac.desktop() is mac.desktop()


def test_capture_is_a_fresh_unstarted_child_frame_source_each_time(mac):
    first, second = mac.capture(), mac.capture()
    assert isinstance(first, SckFrameSource)
    assert first is not second


def test_the_screen_lock_is_the_file_the_plugin_has_always_used(mac):
    lock = mac.screen_lock()
    assert isinstance(lock, FileScreenLock)
    assert lock.path == Path.home() / "Library" / "Application Support" / "Dexter" / "screen.lock"


def test_the_permissions_context_yields_the_mac_permissions(mac):
    with mac.permissions() as permissions:
        assert isinstance(permissions, MacPermissions)
        assert isinstance(permissions, Permissions)


def test_the_mouse_watch_starts_on_the_callback_and_is_returned_running(monkeypatch, mac):
    log: list = []

    class FakeWatch:
        def __init__(self, callback, on_failure) -> None:
            log.append(("made", callback, on_failure))

        def start(self) -> None:
            log.append("started")

        def stop(self) -> None:
            log.append("stopped")

    monkeypatch.setattr(platform_module, "MacUserMouse", FakeWatch)

    def callback(at: float) -> None:
        return None

    def on_failure(error: Exception) -> None:
        return None

    watch = mac.watch_mouse(callback, on_failure)
    assert log == [("made", callback, on_failure), "started"]
    watch.stop()
    assert log[-1] == "stopped"


def test_importing_the_package_loads_no_native_library():
    probe = "import sys, dexter_mac; print([m for m in ('Quartz', 'ScreenCaptureKit', 'pynput') if m in sys.modules])"
    loaded = subprocess.run([sys.executable, "-I", "-c", probe], capture_output=True, text=True, check=True)
    assert loaded.stdout.strip() == "[]"


def test_the_package_refuses_a_name_it_does_not_export():
    with pytest.raises(AttributeError, match="no attribute"):
        dexter_mac.__getattr__("Nothing")
