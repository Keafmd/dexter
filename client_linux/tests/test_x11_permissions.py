import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from x11_support import require_display, serve, x11

from dexter_client.permissions import Permission, PermissionMissing, Permissions


@pytest.fixture
def permissions():
    return x11("permissions").X11Permissions()


def test_a_working_display_misses_nothing(permissions):
    require_display()

    assert permissions.missing() == []


def test_the_permissions_satisfy_the_client_interface(permissions):
    assert isinstance(permissions, Permissions)


def test_an_unset_display_is_missing_display_access(permissions, monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)

    assert permissions.missing() == [Permission.DISPLAY_ACCESS]


def test_an_empty_display_is_missing_display_access(permissions, monkeypatch):
    monkeypatch.setenv("DISPLAY", "")

    assert permissions.missing() == [Permission.DISPLAY_ACCESS]


def test_a_display_nobody_serves_is_missing_display_access(permissions, monkeypatch):
    monkeypatch.setenv("DISPLAY", ":50")

    assert permissions.missing() == [Permission.DISPLAY_ACCESS]


@pytest.mark.parametrize("extension", ["XTEST", "Generic Event Extension"])
def test_a_missing_extension_is_a_missing_prerequisite(permissions, monkeypatch, extension):
    require_display()
    with serve("Xvfb", "-screen", "0", "640x480x24", "-extension", extension) as name:
        monkeypatch.setenv("DISPLAY", name)

        assert permissions.missing() == [Permission.X11_EXTENSIONS]


def test_requesting_display_access_raises_the_steps_to_fix_it(permissions):
    with pytest.raises(PermissionMissing, match="DISPLAY") as error:
        permissions.request(Permission.DISPLAY_ACCESS)

    assert error.value.missing == (Permission.DISPLAY_ACCESS,)


def test_requesting_the_extensions_raises_the_steps_to_fix_them(permissions):
    with pytest.raises(PermissionMissing, match="XTEST") as error:
        permissions.request(Permission.X11_EXTENSIONS)

    assert error.value.missing == (Permission.X11_EXTENSIONS,)
    assert "XInput" in error.value.recovery


def test_a_permission_that_x11_does_not_have_is_refused(permissions):
    with pytest.raises(ValueError, match="Screen Recording"):
        permissions.request(Permission.SCREEN_RECORDING)


class FakeDisplay:
    def __init__(self, *extensions: str) -> None:
        self.extensions = extensions

    def has_extension(self, name: str) -> bool:
        return name in self.extensions


def test_a_server_without_the_generic_event_extension_lacks_the_required_xinput():
    assert x11("display").has_required_xinput(FakeDisplay("Generic Event Extension")) is False


def test_a_server_without_xtest_has_no_xtest():
    assert x11("display").has_xtest(FakeDisplay("XInputExtension")) is False


def test_a_server_that_offers_an_older_xinput_lacks_the_required_one(monkeypatch):
    display = x11("display")
    monkeypatch.setattr(display, "xinput_version", lambda _display: (2, 1))

    assert display.has_required_xinput(FakeDisplay("Generic Event Extension")) is False


def test_a_server_that_offers_the_required_xinput_has_it(monkeypatch):
    display = x11("display")
    monkeypatch.setattr(display, "xinput_version", lambda _display: (2, 4))

    assert display.has_required_xinput(FakeDisplay("Generic Event Extension")) is True
