import ctypes
import sys
from ctypes import wintypes
from threading import Event

import pytest

if sys.platform != "win32":
    pytest.skip("the Windows mouse watch runs on Windows", allow_module_level=True)

from dexter_adapter_windows import win32
from dexter_adapter_windows.config import INJECTED_MARKER
from dexter_adapter_windows.desktop import WindowsDesktop
from dexter_adapter_windows.watch import WindowsUserMouse
from vla_client.screen import ScreenPoint

WM_MOUSEMOVE = 0x0200
USER_EVENT_WAIT_S = 5.0


@pytest.fixture
def failures() -> list[Exception]:
    return []


def hook_event(extra_info: int) -> win32.MSLLHOOKSTRUCT:
    return win32.MSLLHOOKSTRUCT(wintypes.POINT(10, 10), 0, 0, 0, extra_info)


def test_only_mouse_events_without_the_client_marker_are_the_users(failures):
    seen: list[float] = []
    watch = WindowsUserMouse(seen.append, failures.append)
    ours, users = hook_event(INJECTED_MARKER), hook_event(0)
    watch.seen(win32.HC_ACTION, WM_MOUSEMOVE, ctypes.addressof(ours))
    assert seen == []
    watch.seen(win32.HC_ACTION, WM_MOUSEMOVE, ctypes.addressof(users))
    watch.seen(-1, WM_MOUSEMOVE, ctypes.addressof(users))
    assert len(seen) == 1


def test_the_hook_starts_on_its_own_thread_and_stops(failures):
    watch = WindowsUserMouse(lambda _at: None, failures.append)
    watch.start()
    assert watch.hook is not None
    assert watch.thread.is_alive()
    watch.stop()
    assert not watch.thread.is_alive()
    watch.stop()
    assert failures == []


def test_a_watch_stopped_before_it_starts_ends_its_thread(failures):
    watch = WindowsUserMouse(lambda _at: None, failures.append)
    watch.stop()
    watch.thread.start()
    watch.thread.join(5)
    assert not watch.thread.is_alive()


def user_mouse_move() -> win32.INPUT:
    event = win32.INPUT(type=win32.INPUT_MOUSE)
    event.union.mi = win32.MOUSEINPUT(1, 0, 0, win32.MOUSEEVENTF_MOVE, 0, 0)
    return event


def test_a_real_user_move_stops_a_drag_and_lets_go_of_the_button(failures):
    stopped = Event()
    watch = WindowsUserMouse(lambda _at: stopped.set(), failures.append)
    watch.start()

    class Pointer:
        def __init__(self) -> None:
            self.calls: list[tuple] = []

        def move(self, point: ScreenPoint) -> None:
            self.calls.append(("move", point))
            if sum(call[0] == "move" for call in self.calls) == 4:
                win32.send_inputs([user_mouse_move()])
                assert stopped.wait(USER_EVENT_WAIT_S)

        def press(self, point: ScreenPoint, button: str, down: bool) -> None:
            self.calls.append(("press", point, button, down))

    class Keys:
        def release_held(self) -> None:
            pass

    pointer = Pointer()
    try:
        WindowsDesktop(pointer, Keys()).drag(ScreenPoint(0, 0), ScreenPoint(100, 40), stopped)
    finally:
        watch.stop()
    assert stopped.is_set()
    moves = [call for call in pointer.calls if call[0] == "move"]
    assert len(moves) == 4
    assert pointer.calls[-1] == ("press", moves[-1][1], "left", False)


def test_a_message_loop_that_ends_without_a_stop_reports_one_failure(failures):
    watch = WindowsUserMouse(lambda _at: None, failures.append)
    watch.start()
    assert win32.user32.PostThreadMessageW(watch.thread_id, win32.WM_QUIT, 0, 0)
    watch.thread.join(5)
    assert not watch.thread.is_alive()
    assert len(failures) == 1
    assert "message loop" in str(failures[0])
    watch.stop()
    assert len(failures) == 1


def test_a_failing_callback_reports_one_failure_and_the_hook_chain_goes_on(failures):
    boom = ValueError("the callback refused")

    def refuse(_at: float) -> None:
        raise boom

    watch = WindowsUserMouse(refuse, failures.append)
    users = hook_event(0)
    watch.seen(win32.HC_ACTION, WM_MOUSEMOVE, ctypes.addressof(users))
    watch.seen(win32.HC_ACTION, WM_MOUSEMOVE, ctypes.addressof(users))
    assert failures == [boom]


def test_a_callback_failure_after_stop_reports_nothing(failures):
    def refuse(_at: float) -> None:
        raise ValueError("late")

    watch = WindowsUserMouse(refuse, failures.append)
    watch.start()
    watch.stop()
    users = hook_event(0)
    watch.seen(win32.HC_ACTION, WM_MOUSEMOVE, ctypes.addressof(users))
    assert failures == []
