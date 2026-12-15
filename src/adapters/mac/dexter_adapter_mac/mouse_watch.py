import os
import threading
import time
from collections.abc import Callable
from functools import reduce

import Quartz

from dexter_adapter_mac.config import MOUSE_WATCH_START_S, MOUSE_WATCH_STOP_S

WATCHED_EVENTS = (
    Quartz.kCGEventMouseMoved,
    Quartz.kCGEventLeftMouseDown,
    Quartz.kCGEventLeftMouseUp,
    Quartz.kCGEventLeftMouseDragged,
    Quartz.kCGEventRightMouseDown,
    Quartz.kCGEventRightMouseUp,
    Quartz.kCGEventRightMouseDragged,
    Quartz.kCGEventOtherMouseDown,
    Quartz.kCGEventOtherMouseUp,
    Quartz.kCGEventOtherMouseDragged,
    Quartz.kCGEventScrollWheel,
)
TAP_DISABLED_EVENTS = (
    Quartz.kCGEventTapDisabledByTimeout,
    Quartz.kCGEventTapDisabledByUserInput,
)


class MacUserMouse:
    def __init__(self, on_user_mouse: Callable[[float], None], on_failure: Callable[[Exception], None]) -> None:
        self.on_user_mouse = on_user_mouse
        self.on_failure = on_failure
        self.failed = False
        self.own_pid = os.getpid()
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.tap = None
        self.loop = None
        self.stopped = False
        self.thread = threading.Thread(target=self.run, name="user-mouse", daemon=True)

    def start(self) -> None:
        self.thread.start()
        if not self.ready.wait(MOUSE_WATCH_START_S):
            raise RuntimeError(f"the mouse watch did not start within {MOUSE_WATCH_START_S:g} s")
        if self.tap is None:
            raise RuntimeError("macOS refused the event tap that tells the user's mouse from the model's")

    def run(self) -> None:
        mask = reduce(lambda bits, event: bits | Quartz.CGEventMaskBit(event), WATCHED_EVENTS, 0)
        tap = Quartz.CGEventTapCreate(
            Quartz.kCGSessionEventTap,
            Quartz.kCGHeadInsertEventTap,
            Quartz.kCGEventTapOptionListenOnly,
            mask,
            self.seen,
            None,
        )
        if tap is None:
            self.ready.set()
            return
        loop = Quartz.CFRunLoopGetCurrent()
        Quartz.CFRunLoopAddSource(
            loop,
            Quartz.CFMachPortCreateRunLoopSource(None, tap, 0),
            Quartz.kCFRunLoopCommonModes,
        )
        Quartz.CGEventTapEnable(tap, True)
        with self.lock:
            self.tap, self.loop = tap, loop
            stopped = self.stopped
        self.ready.set()
        if stopped:
            close_tap(tap, loop)
            return
        try:
            Quartz.CFRunLoopRun()
        except Exception as error:  # noqa: BLE001
            self.fail(error)
            return
        self.fail(RuntimeError("the macOS event tap run loop ended"))

    def fail(self, error: Exception) -> None:
        with self.lock:
            if self.stopped or self.failed:
                return
            self.failed = True
        self.on_failure(error)

    def seen(self, proxy, event_type: int, event, refcon):
        try:
            if event_type in TAP_DISABLED_EVENTS:
                Quartz.CGEventTapEnable(self.tap, True)
            elif Quartz.CGEventGetIntegerValueField(event, Quartz.kCGEventSourceUnixProcessID) != self.own_pid:
                self.on_user_mouse(time.monotonic())
        except Exception as error:  # noqa: BLE001
            self.fail(error)
        return event

    def stop(self) -> None:
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            tap, loop = self.tap, self.loop
        if tap is not None:
            close_tap(tap, loop)
        if self.thread.is_alive():
            self.thread.join(MOUSE_WATCH_STOP_S)
            if self.thread.is_alive():
                raise RuntimeError(f"the mouse watch did not stop within {MOUSE_WATCH_STOP_S:g} s")


def close_tap(tap, loop) -> None:
    Quartz.CGEventTapEnable(tap, False)
    Quartz.CFMachPortInvalidate(tap)
    Quartz.CFRunLoopStop(loop)
