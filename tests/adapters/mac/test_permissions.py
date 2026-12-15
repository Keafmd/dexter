import json
import subprocess
import sys

import pytest

from dexter_adapter_mac import permissions as permissions_module
from dexter_adapter_mac.permissions import STALE_TRUST_TEXT, MacPermissions, ProcessInfo, find_launcher_app
from dexter_client.permissions import Permission, PermissionMissing, Permissions


def trusted() -> bool:
    return True


def probe_command(script: str) -> list[str]:
    return [sys.executable, "-c", script]


def test_mac_permissions_satisfy_the_client_interface():
    assert isinstance(MacPermissions(), Permissions)


def test_the_probe_answer_lists_the_missing_permissions_in_order():
    answer = json.dumps({"Screen Recording": False, "Accessibility": False})
    assert MacPermissions(probe_command(f"print({answer!r})"), trusted=trusted).missing() == [
        Permission.SCREEN_RECORDING,
        Permission.ACCESSIBILITY,
    ]


def test_a_granted_permission_is_not_missing():
    answer = json.dumps({"Screen Recording": True, "Accessibility": False})
    assert MacPermissions(probe_command(f"print({answer!r})"), trusted=trusted).missing() == [Permission.ACCESSIBILITY]


def test_everything_granted_is_nothing_missing():
    answer = json.dumps({"Screen Recording": True, "Accessibility": True})
    assert MacPermissions(probe_command(f"print({answer!r})"), trusted=trusted).missing() == []


def test_a_failed_probe_raises_with_its_stderr():
    with pytest.raises(RuntimeError, match="exit code 3: broken"):
        MacPermissions(probe_command("import sys; sys.stderr.write('broken'); sys.exit(3)"), trusted=trusted).missing()


def test_a_probe_that_never_answers_raises(monkeypatch):
    monkeypatch.setattr(permissions_module, "PYOBJC_IMPORT_AND_EXIT_S", 0.05)
    with pytest.raises(RuntimeError, match="did not answer"):
        MacPermissions(probe_command("import time; time.sleep(5)"), trusted=trusted).missing()


def test_the_real_probe_answers_for_both_permissions():
    missing = MacPermissions(trusted=trusted).missing()
    assert set(missing) <= {Permission.SCREEN_RECORDING, Permission.ACCESSIBILITY}


@pytest.mark.parametrize(
    ("permission", "pane"),
    [
        (Permission.SCREEN_RECORDING, "Privacy_ScreenCapture"),
        (Permission.ACCESSIBILITY, "Privacy_Accessibility"),
    ],
)
def test_a_request_asks_natively_and_opens_only_the_pane_of_that_permission(monkeypatch, permission, pane):
    asked: list[Permission] = []
    opened: list[list[str]] = []
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: opened.append(command))
    MacPermissions(ask=asked.append).request(permission)
    assert asked == [permission]
    assert opened == [["open", f"x-apple.systempreferences:com.apple.preference.security?{pane}"]]


@pytest.mark.parametrize("permission", [Permission.DISPLAY_ACCESS, Permission.X11_EXTENSIONS, Permission.SCREEN_SHARING])
def test_a_permission_that_is_not_a_mac_one_is_refused_before_any_prompt(monkeypatch, permission):
    asked: list[Permission] = []
    monkeypatch.setattr(subprocess, "run", lambda command, **kwargs: pytest.fail("opened a pane"))
    with pytest.raises(ValueError, match="not a macOS permission"):
        MacPermissions(ask=asked.append).request(permission)
    assert asked == []


def test_a_process_that_the_probe_calls_trusted_but_is_not_fails_before_any_input():
    answer = json.dumps({"Screen Recording": True, "Accessibility": True})
    permissions = MacPermissions(probe_command(f"print({answer!r})"), trusted=lambda: False)
    with pytest.raises(PermissionMissing) as raised:
        permissions.missing()
    assert raised.value.missing == (Permission.ACCESSIBILITY,)
    assert raised.value.recovery == STALE_TRUST_TEXT


def test_an_accessibility_that_is_off_is_missing_and_not_a_stale_process():
    answer = json.dumps({"Screen Recording": True, "Accessibility": False})
    permissions = MacPermissions(probe_command(f"print({answer!r})"), trusted=lambda: False)
    assert permissions.missing() == [Permission.ACCESSIBILITY]


def lookup_from(table: dict[int, ProcessInfo]):
    return lambda pid: table[pid]


def test_the_launcher_app_is_the_nearest_app_bundle_up_the_process_tree():
    table = {
        30: ProcessInfo(20, "/usr/bin/python3 -m dexter_mcp"),
        20: ProcessInfo(10, "/Applications/Terminal.app/Contents/MacOS/Terminal"),
        10: ProcessInfo(1, "/sbin/launchd"),
    }
    assert find_launcher_app(30, lookup_from(table)) == "Terminal"


def test_no_app_bundle_in_the_tree_gives_none():
    table = {30: ProcessInfo(20, "python"), 20: ProcessInfo(1, "sh")}
    assert find_launcher_app(30, lookup_from(table)) is None
