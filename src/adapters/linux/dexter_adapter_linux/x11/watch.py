import logging
import os
import select
import threading
import time

from Xlib import display as xdisplay
from Xlib import error
from Xlib.ext import ge, xinput
from Xlib.protocol import rq

from dexter_adapter_linux.x11.display import XINPUT_EXTENSION, XINPUT_VERSION, has_required_xinput, open_display
from dexter_client.adapter import UserMouseHandler, WatchFailureHandler

log = logging.getLogger(__name__)

STOP_JOIN_S = 2.0
XTEST_POINTER_SUFFIX = "XTEST pointer"
RAW_EVENTS = (xinput.RawMotion, xinput.RawButtonPress, xinput.RawButtonRelease)
RAW_MASK = xinput.RawMotionMask | xinput.RawButtonPressMask | xinput.RawButtonReleaseMask
RawEventData = rq.Struct(
    rq.Card16("deviceid"),
    rq.Card32("time"),
    rq.Card32("detail"),
    rq.Card16("sourceid"),
    rq.Card16("valuators_len"),
    rq.Card32("flags"),
)


def xtest_pointer_ids(display: xdisplay.Display) -> frozenset[int]:
    devices = display.xinput_query_device(xinput.AllDevices).devices
    ids = frozenset(
        device.deviceid
        for device in devices
        if device.use == xinput.SlavePointer and str(device.name).endswith(XTEST_POINTER_SUFFIX)
    )
    if not ids:
        raise RuntimeError("the X server has no XTEST pointer device, so Dexter's own mouse cannot be told apart")
    return ids


def select_raw_events(display: xdisplay.Display) -> None:
    catcher = error.CatchError()
    xinput.XISelectEvents(
        display=display.display,
        onerror=catcher,
        opcode=display.display.get_extension_major(xinput.extname),
        window=display.screen().root,
        masks=[(xinput.AllMasterDevices, RAW_MASK)],
    )
    display.sync()
    failure = catcher.get_error()
    if failure is not None:
        raise RuntimeError(f"the X server refused the raw mouse events: {failure}")


class X11MouseWatch:

    def __init__(self, callback: UserMouseHandler, on_failure: WatchFailureHandler) -> None:
        self.callback = callback
        self.on_failure = on_failure
        self.display: xdisplay.Display | None = None
        self.xtest_ids: frozenset[int] = frozenset()
        self.thread: threading.Thread | None = None
        self.wake_read = -1
        self.wake_write = -1
        self.failure: Exception | None = None
        self.stopped = False
        self.guard = threading.Lock()

    def start(self) -> None:
        if self.thread is not None:
            raise RuntimeError("the mouse watch is already started")
        display = open_display()
        try:
            self.prepare(display)
        except BaseException:
            display.close()
            raise
        self.display = display
        self.wake_read, self.wake_write = os.pipe()
        self.thread = threading.Thread(target=self.run, name="x11-user-mouse", daemon=True)
        self.thread.start()

    def prepare(self, display: xdisplay.Display) -> None:
        if not has_required_xinput(display):
            raise RuntimeError(
                f"the X server has no {XINPUT_EXTENSION} version {XINPUT_VERSION[0]}.{XINPUT_VERSION[1]}, "
                "which tells the user's mouse from Dexter's"
            )
        for event in RAW_EVENTS:
            display.ge_add_event_data(display.display.get_extension_major(xinput.extname), event, RawEventData)
        self.xtest_ids = xtest_pointer_ids(display)
        select_raw_events(display)

    def run(self) -> None:
        try:
            self.watch()
        except Exception as failure:
            log.exception("the mouse watch failed")
            self.fail(failure)

    def fail(self, failure: Exception) -> None:
        with self.guard:
            if self.stopped or self.failure is not None:
                return
            self.failure = failure
        self.on_failure(failure)

    def watch(self) -> None:
        display = self.display
        while True:
            ready, _, _ = select.select([display.fileno(), self.wake_read], [], [])
            if self.wake_read in ready:
                return
            for _ in range(display.pending_events()):
                self.handle(display.next_event())

    def handle(self, event) -> None:
        if event.type != ge.GenericEventCode or event.evtype not in RAW_EVENTS:
            return
        if event.data["sourceid"] in self.xtest_ids:
            return
        self.callback(time.monotonic())

    def stop(self) -> None:
        with self.guard:
            if self.stopped or self.thread is None:
                return
            self.stopped = True
        os.write(self.wake_write, b"x")
        self.thread.join(STOP_JOIN_S)
        if self.thread.is_alive():
            raise RuntimeError(f"the mouse watch did not stop within {STOP_JOIN_S:g} s")
        self.display.close()
        os.close(self.wake_read)
        os.close(self.wake_write)
