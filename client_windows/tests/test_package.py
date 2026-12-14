import pytest

import dexter_windows
from dexter_client.permissions import Permission, Permissions
from dexter_client.platform import Platform
from dexter_windows.config import LOCK_FILE_NAME, lock_directory
from dexter_windows.permissions import WindowsPermissions
from vla_protocol import Platform as ProtocolPlatform


def test_the_package_imports_on_every_system():
    assert dexter_windows.__name__ == "dexter_windows"


def test_the_windows_platform_satisfies_the_platform_contract():
    platform = dexter_windows.WindowsPlatform()
    assert isinstance(platform, Platform)
    assert platform.name == ProtocolPlatform.WINDOWS


def test_windows_never_reports_a_missing_permission():
    with dexter_windows.WindowsPlatform().permissions() as permissions:
        assert isinstance(permissions, Permissions)
        assert permissions.missing() == []


def test_windows_has_no_permission_to_request():
    with pytest.raises(RuntimeError, match="Windows has no Screen Recording permission to request"):
        WindowsPermissions().request(Permission.SCREEN_RECORDING)


def test_the_screen_lock_lives_in_the_local_app_data_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert lock_directory() == tmp_path / "Dexter"
    assert LOCK_FILE_NAME == "screen.lock"


def test_a_missing_local_app_data_folder_is_an_error_not_a_guess(monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    with pytest.raises(RuntimeError, match="LOCALAPPDATA is not set"):
        lock_directory()
