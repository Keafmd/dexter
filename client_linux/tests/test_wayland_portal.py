import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from wayland_fakes import FakeBus, MemoryStore, wl

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Wayland backend needs a POSIX system")


def open_portal(bus, store=None):
    return wl("portal").open_portal(bus, store or MemoryStore())


def test_the_request_sequence_covers_one_session_for_both_portals():
    bus = FakeBus()
    session = open_portal(bus)
    assert bus.names() == [
        "property",
        "property",
        "property",
        "property",
        "CreateSession",
        "watch",
        "SelectDevices",
        "SelectSources",
        "Start",
        "OpenPipeWireRemote",
    ]
    assert session.handle == "/session/one"
    assert session.node == 7


def test_select_sources_asks_for_one_monitor_and_a_separate_cursor_without_persistence():
    bus = FakeBus()
    open_portal(bus)
    ((_, _, leading, options),) = bus.requests("SelectSources")
    assert leading == (("o", "/session/one"),)
    assert options == {"types": ("u", 1), "multiple": ("b", False), "cursor_mode": ("u", 4)}


def test_select_devices_asks_for_keyboard_and_pointer_with_persistence():
    bus = FakeBus()
    open_portal(bus, MemoryStore("old-token"))
    ((_, _, _, options),) = bus.requests("SelectDevices")
    assert options == {"types": ("u", 3), "persist_mode": ("u", 2), "restore_token": ("s", "old-token")}


def test_select_devices_sends_persistence_without_a_token_when_none_is_stored():
    bus = FakeBus()
    open_portal(bus)
    ((_, _, _, options),) = bus.requests("SelectDevices")
    assert options == {"types": ("u", 3), "persist_mode": ("u", 2)}


def test_a_portal_without_persistence_gets_no_persistence_options():
    bus = FakeBus(properties={("org.freedesktop.portal.RemoteDesktop", "version"): 1}, token=None)
    open_portal(bus, MemoryStore("stale"))
    ((_, _, _, options),) = bus.requests("SelectDevices")
    assert options == {"types": ("u", 3)}


def test_start_goes_to_the_remote_desktop_portal_with_no_parent_window():
    bus = FakeBus()
    open_portal(bus)
    ((_, _, leading, _),) = bus.requests("Start")
    assert leading == (("o", "/session/one"), ("s", ""))


def test_the_stream_gives_the_logical_display_rectangle():
    bus = FakeBus(streams=[(9, {"position": (1920, 0), "size": (1536, 864)})])
    session = open_portal(bus)
    assert (session.display.x, session.display.y, session.display.w, session.display.h) == (1920, 0, 1536, 864)


def test_the_new_token_replaces_the_old_one():
    store = MemoryStore("old-token")
    open_portal(FakeBus(token="new-token"), store)
    assert store.log == [("replace", "new-token")]


def test_a_start_without_a_token_leaves_the_store_alone():
    store = MemoryStore("old-token")
    open_portal(FakeBus(token=None), store)
    assert store.log == []


def test_a_cancelled_dialog_closes_the_session_and_clears_the_supplied_token():
    bus = FakeBus(responses={"Start": (1, {})})
    store = MemoryStore("old-token")
    with pytest.raises(wl("portal").PortalDenied):
        open_portal(bus, store)
    assert "Close" in bus.names()
    assert store.log == [("clear",)]
    assert "OpenPipeWireRemote" not in bus.names()


def test_a_cancelled_dialog_with_no_token_clears_nothing():
    bus = FakeBus(responses={"Start": (1, {})})
    store = MemoryStore()
    with pytest.raises(wl("portal").PortalDenied):
        open_portal(bus, store)
    assert store.log == []


@pytest.mark.parametrize("member", ["CreateSession", "SelectDevices", "SelectSources", "Start"])
def test_a_denial_at_any_step_stops_the_flow_and_closes_the_session(member):
    bus = FakeBus(responses={member: (2, {})})
    with pytest.raises(wl("portal").PortalDenied):
        open_portal(bus)
    names = bus.names()
    assert "OpenPipeWireRemote" not in names
    assert ("Close" in names) == (member != "CreateSession")
    assert bus.bus_closed is False


def test_a_missing_keyboard_or_pointer_grant_is_a_denial():
    bus = FakeBus(devices=2)
    with pytest.raises(wl("portal").PortalDenied):
        open_portal(bus)
    assert "Close" in bus.names()


def test_a_portal_without_cursor_metadata_is_refused_before_any_dialog():
    bus = FakeBus(properties={("org.freedesktop.portal.ScreenCast", "AvailableCursorModes"): 3})
    with pytest.raises(wl("portal").PortalUnsupported, match="cursor"):
        open_portal(bus)
    assert bus.requests("CreateSession") == []


def test_a_portal_without_monitor_sources_is_refused():
    bus = FakeBus(properties={("org.freedesktop.portal.ScreenCast", "AvailableSourceTypes"): 2})
    with pytest.raises(wl("portal").PortalUnsupported, match="monitor"):
        open_portal(bus)


def test_a_portal_without_keyboard_and_pointer_is_refused():
    bus = FakeBus(properties={("org.freedesktop.portal.RemoteDesktop", "AvailableDeviceTypes"): 1})
    with pytest.raises(wl("portal").PortalUnsupported, match="pointer"):
        open_portal(bus)


@pytest.mark.parametrize("streams", [[], [(1, {"size": (10, 10)}), (2, {"size": (10, 10)})]])
def test_exactly_one_stream_is_required(streams):
    bus = FakeBus(streams=streams)
    with pytest.raises(wl("portal").PortalUnsupported, match="one"):
        open_portal(bus)
    assert "Close" in bus.names()


def test_a_stream_without_a_size_is_refused():
    bus = FakeBus(streams=[(1, {})])
    with pytest.raises(wl("portal").PortalUnsupported, match="size"):
        open_portal(bus)


def test_a_failure_while_opening_the_remote_closes_the_session():
    class Failing(FakeBus):
        def call(self, path, interface, member, signature, body):
            if member == "OpenPipeWireRemote":
                raise OSError("no remote")
            return super().call(path, interface, member, signature, body)

    bus = Failing()
    with pytest.raises(OSError, match="no remote"):
        open_portal(bus)
    assert "Close" in bus.names()


def test_closing_twice_sends_one_close_and_releases_the_descriptor():
    bus = FakeBus()
    session = open_portal(bus)
    session.close()
    session.close()
    assert bus.names().count("Close") == 1
    with pytest.raises(OSError, match="Bad file descriptor"):
        os.fstat(bus.fd)


def test_notifications_carry_the_session_handle_and_empty_options():
    bus = FakeBus()
    session = open_portal(bus)
    session.notify("NotifyPointerButton", "iu", (272, 1))
    (call,) = bus.notifications()
    assert call[3:] == ("oa{sv}iu", ("/session/one", {}, 272, 1))
    assert call[2] == "/org/freedesktop/portal/desktop"


def test_a_closed_session_refuses_notifications():
    bus = FakeBus()
    session = open_portal(bus)
    session.close()
    with pytest.raises(wl("portal").SessionClosed):
        session.notify("NotifyPointerButton", "iu", (272, 1))


def test_a_closed_signal_marks_the_session_revoked_and_clears_the_token():
    bus = FakeBus()
    store = MemoryStore()
    session = wl("portal").open_portal(bus, store)
    assert not session.revoked.is_set()
    bus.revoke()
    assert session.revoked.is_set()
    assert store.log[-1] == ("clear",)


def test_a_closed_signal_after_our_own_close_is_not_a_revocation():
    bus = FakeBus()
    store = MemoryStore()
    session = wl("portal").open_portal(bus, store)
    session.close()
    store.log.clear()
    bus.revoke()
    assert not session.revoked.is_set()
    assert store.log == []
