import sys

import pytest
from wayland_fakes import FakeBus, MemoryStore, child_command, wl

from dexter_client.permissions import Permission, PermissionMissing, Permissions

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Wayland backend needs a POSIX system")

BOTH = [Permission.SCREEN_SHARING, Permission.REMOTE_CONTROL]


def platform_with(buses, store=None):
    queue = list(buses)
    return wl("platform").WaylandPlatform(store, bus_factory=lambda: queue.pop(0), child_command=child_command())


def test_the_permissions_object_satisfies_the_contract():
    platform = platform_with([])
    with platform.permissions() as permissions:
        assert isinstance(permissions, Permissions)


def test_without_a_token_both_permissions_are_missing_and_no_dialog_opens():
    bus = FakeBus()
    platform = platform_with([bus])
    with platform.permissions() as permissions:
        assert permissions.missing() == BOTH
    assert bus.calls == []


def test_one_request_grants_both_and_the_recheck_finds_nothing_missing():
    bus = FakeBus()
    platform = platform_with([bus])
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
        assert permissions.missing() == []
    assert len(bus.requests("Start")) == 1


def test_a_second_request_after_success_opens_no_second_dialog():
    bus = FakeBus()
    platform = platform_with([bus])
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
        permissions.request(Permission.REMOTE_CONTROL)
    assert len(bus.requests("Start")) == 1


def test_a_denial_leaves_both_missing_and_a_repeat_request_opens_no_second_dialog():
    bus = FakeBus(responses={"Start": (1, {})})
    platform = platform_with([bus, FakeBus()])
    with platform.permissions() as permissions:
        with pytest.raises(PermissionMissing, match="user cancelled the start request"):
            permissions.request(Permission.SCREEN_SHARING)
        assert permissions.missing() == BOTH
        with pytest.raises(PermissionMissing, match="user cancelled the start request"):
            permissions.request(Permission.REMOTE_CONTROL)
        assert permissions.missing() == BOTH
    assert len(bus.requests("Start")) == 1
    assert bus.bus_closed


def test_a_grant_without_input_devices_tells_the_user_to_allow_remote_interaction():
    bus = FakeBus(devices=0)
    platform = platform_with([bus])
    with platform.permissions() as permissions:
        with pytest.raises(PermissionMissing) as caught:
            permissions.request(Permission.SCREEN_SHARING)
    assert caught.value.missing == tuple(BOTH)
    assert "did not grant both keyboard and pointer control" in caught.value.recovery
    assert "Allow Remote Interaction" in caught.value.recovery


def test_a_stored_token_is_tried_once_on_entry_with_no_request_needed():
    bus = FakeBus(token="second")
    store = MemoryStore("first")
    platform = platform_with([bus], store)
    with platform.permissions() as permissions:
        assert permissions.missing() == []
        permissions.request(Permission.SCREEN_SHARING)
    assert len(bus.requests("Start")) == 1
    assert bus.requests("SelectDevices")[0][3]["restore_token"] == ("s", "first")
    assert store.token == "second"


def test_a_failed_restore_clears_the_token_and_never_asks_again_in_the_same_attempt():
    bus = FakeBus(responses={"Start": (1, {})})
    store = MemoryStore("stale")
    platform = platform_with([bus, FakeBus()], store)
    with platform.permissions() as permissions:
        assert permissions.missing() == BOTH
        with pytest.raises(PermissionMissing, match="cancelled the start request"):
            permissions.request(Permission.SCREEN_SHARING)
        assert permissions.missing() == BOTH
    assert store.token is None
    assert len(bus.requests("Start")) == 1


def test_the_token_chain_works_across_three_sessions():
    store = MemoryStore()
    buses = [FakeBus(token="t1"), FakeBus(token="t2"), FakeBus(token="t3")]
    platform = platform_with(buses, store)
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
    for expected, bus in (("t1", buses[1]), ("t2", buses[2])):
        with platform.permissions() as permissions:
            assert permissions.missing() == []
        assert bus.requests("SelectDevices")[0][3]["restore_token"] == ("s", expected)
    assert store.token == "t3"


def test_a_platform_without_a_store_keeps_the_token_in_memory():
    first, second = FakeBus(token="mem"), FakeBus()
    platform = platform_with([first, second])
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
    with platform.permissions():
        pass
    assert second.requests("SelectDevices")[0][3]["restore_token"] == ("s", "mem")


def test_leaving_the_context_closes_the_session_and_keeps_the_token():
    bus = FakeBus(token="keep")
    store = MemoryStore()
    platform = platform_with([bus], store)
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
    assert bus.names().count("Close") == 1
    assert bus.bus_closed
    assert store.token == "keep"
    assert platform.link is None


def test_an_exception_inside_the_context_still_closes_the_session():
    bus = FakeBus()
    platform = platform_with([bus])

    def fail_inside():
        with platform.permissions() as permissions:
            permissions.request(Permission.SCREEN_SHARING)
            raise KeyError("boom")

    with pytest.raises(KeyError, match="boom"):
        fail_inside()
    assert bus.names().count("Close") == 1


def test_revocation_makes_both_permissions_missing_again_and_clears_the_token():
    bus = FakeBus(token="keep")
    store = MemoryStore()
    platform = platform_with([bus], store)
    with platform.permissions() as permissions:
        permissions.request(Permission.SCREEN_SHARING)
        assert permissions.missing() == []
        bus.revoke()
        assert permissions.missing() == BOTH
        permissions.request(Permission.SCREEN_SHARING)
    assert store.token is None
    assert len(bus.requests("Start")) == 1


def test_an_unsupported_portal_raises_instead_of_reporting_a_missing_grant():
    bus = FakeBus(properties={("org.freedesktop.portal.ScreenCast", "AvailableCursorModes"): 1})
    platform = platform_with([bus])
    with platform.permissions() as permissions:
        with pytest.raises(wl("portal").PortalUnsupported):
            permissions.request(Permission.SCREEN_SHARING)
    assert bus.bus_closed


def test_a_foreign_permission_is_refused():
    platform = platform_with([])
    with platform.permissions() as permissions:
        with pytest.raises(ValueError, match="not a Wayland permission"):
            permissions.request(Permission.ACCESSIBILITY)


def test_tokens_stay_out_of_reprs_and_error_text():
    store = wl("tokens").MemoryTokenStore()
    store.replace("secret-token-value")
    assert "secret-token-value" not in repr(store)
    bus = FakeBus(responses={"Start": (2, {})})
    with pytest.raises(wl("portal").PortalDenied) as caught:
        wl("portal").open_portal(bus, store)
    assert "secret-token-value" not in str(caught.value)


def test_an_empty_token_is_not_stored():
    with pytest.raises(ValueError, match="empty"):
        wl("tokens").MemoryTokenStore().replace("")


def test_the_memory_store_satisfies_the_store_protocol():
    assert isinstance(wl("tokens").MemoryTokenStore(), wl("tokens").RestoreTokenStore)
