import pytest

from dexter_client.permissions import Permission, PermissionMissing


def test_permission_missing_carries_the_missing_permission_and_the_recovery_steps():
    error = PermissionMissing([Permission.SCREEN_RECORDING], "Switch it on in System Settings.")
    assert error.missing == (Permission.SCREEN_RECORDING,)
    assert error.recovery == "Switch it on in System Settings."
    assert "Screen Recording is missing" in str(error)
    assert "Switch it on in System Settings." in str(error)


def test_permission_missing_names_every_permission():
    error = PermissionMissing([Permission.SCREEN_RECORDING, Permission.ACCESSIBILITY], "Fix both.")
    assert "Screen Recording and Accessibility are missing" in str(error)


def test_permission_missing_needs_something_missing():
    with pytest.raises(ValueError, match="at least one"):
        PermissionMissing([], "Nothing.")
