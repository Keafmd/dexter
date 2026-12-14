import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import mss
import numpy as np

from vla_client.screen import FrameSource, PixelFrameSource, ScreenStream, StreamFrame
from vla_protocol import Rect

CAPTURE_BACKEND = "xlib"
X11_CAPTURE_LOCK = threading.Lock()


@contextmanager
def screen_source() -> Iterator[mss.MSS]:
    with X11_CAPTURE_LOCK, mss.MSS(backend=CAPTURE_BACKEND) as source:
        yield source


def monitor_rect(monitor: dict) -> Rect:
    return Rect(monitor["left"], monitor["top"], monitor["width"], monitor["height"])


def monitor_rects() -> tuple[Rect, ...]:
    with screen_source() as source:
        return tuple(monitor_rect(monitor) for monitor in source.monitors[1:])


def grab(display: Rect) -> np.ndarray:
    monitor = {"left": display.x, "top": display.y, "width": display.w, "height": display.h}
    with screen_source() as source:
        return np.array(source.grab(monitor))


class X11ScreenStream(ScreenStream):

    def __init__(self) -> None:
        self.display: Rect | None = None
        self.number = 0
        self.guard = threading.Lock()

    def start(self, display: Rect) -> None:
        if self.display is not None:
            raise RuntimeError("the screen stream is already started")
        grab(display)
        self.display = display

    def latest(self) -> StreamFrame:
        display = self.display
        if display is None:
            raise RuntimeError("the screen stream is not started")
        pixels = grab(display)
        with self.guard:
            self.number += 1
            number = self.number
        return StreamFrame(pixels, time.monotonic(), number, display)

    def stop(self) -> None:
        self.display = None


def x11_frame_source() -> FrameSource:
    return PixelFrameSource(X11ScreenStream())
