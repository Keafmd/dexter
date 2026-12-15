import io
import logging
import math
import threading
import time
from collections.abc import Callable
from typing import Any

import cv2
import numpy as np
from PIL import Image
from windows_capture import WindowsCapture

from dexter_adapter_windows.config import WGC_FIRST_FRAME_TIMEOUT_S
from dexter_adapter_windows.desktop import Layout, Monitor, ensure_per_monitor_dpi, read_layout
from vla_client.config import JPEG_QUALITY, STREAM_FPS
from vla_client.screen import (
    CaptureLost,
    FrameSlot,
    NotStarted,
    PixelFrameSource,
    ScreenStream,
    StreamEndedBySystem,
    StreamFrame,
    crop_pixels,
)
from vla_protocol import Rect

log = logging.getLogger(__name__)


def to_point_pixels(bgra: np.ndarray, size: tuple[int, int]) -> np.ndarray:
    width, height = size
    if bgra.shape[1] != width or bgra.shape[0] != height:
        bgra = cv2.resize(bgra, (width, height), interpolation=cv2.INTER_AREA)
    return cv2.cvtColor(bgra, cv2.COLOR_BGRA2RGB)


def capture_options(fps: float) -> list[dict[str, Any]]:
    interval_ms = max(1, math.floor(1000 / fps))
    return [
        {"draw_border": False, "minimum_update_interval": interval_ms},
        {"draw_border": False},
        {},
    ]


def open_capture(monitor_index: int, options: dict[str, Any]) -> WindowsCapture:
    return WindowsCapture(cursor_capture=True, monitor_index=monitor_index, **options)


class WgcStream(ScreenStream):
    def __init__(
        self,
        fps: float = STREAM_FPS,
        layout: Callable[[], Layout] = read_layout,
        capture: Callable[[int, dict[str, Any]], Any] = open_capture,
        first_frame_timeout_s: float = WGC_FIRST_FRAME_TIMEOUT_S,
    ) -> None:
        self.fps = fps
        self.layout = layout
        self.capture = capture
        self.first_frame_timeout_s = first_frame_timeout_s
        self.lock = threading.Lock()
        self.slot: FrameSlot | NotStarted = NotStarted()
        self.control: Any = None

    def start(self, display: Rect) -> None:
        with self.lock:
            if self.control is not None:
                raise RuntimeError("screen capture is already started")
        ensure_per_monitor_dpi()
        monitor = self.layout().showing(display)
        slot = FrameSlot(display)
        problems: list[str] = []
        for options in capture_options(self.fps):
            try:
                control = self.start_capture(monitor, slot, options)
            except Exception as error:
                problems.append(f"{options or 'defaults'}: {type(error).__name__}: {error}")
                log.warning("Windows.Graphics.Capture did not start with %s", options, exc_info=True)
                slot = FrameSlot(display)
                continue
            with self.lock:
                self.slot, self.control = slot, control
            return
        raise CaptureLost(f"screen capture lost: Windows.Graphics.Capture did not start ({'; '.join(problems)})")

    def start_capture(self, monitor: Monitor, slot: FrameSlot, options: dict[str, Any]) -> Any:
        capture = self.capture(monitor.index, options)
        size = (monitor.points.w, monitor.points.h)
        expected = (monitor.physical.w, monitor.physical.h)

        def on_frame_arrived(frame, control) -> None:
            if (frame.width, frame.height) != expected:
                slot.fail(
                    StreamEndedBySystem(
                        f"the display is now {frame.width}x{frame.height} pixels, not {expected[0]}x{expected[1]}"
                    )
                )
                control.stop()
                return
            try:
                slot.put(to_point_pixels(frame.frame_buffer, size), time.monotonic())
            except Exception as error:
                log.exception("a captured frame could not be converted")
                slot.fail(error)
                control.stop()

        def on_closed() -> None:
            slot.fail(StreamEndedBySystem("Windows closed the screen capture"))

        capture.event(on_frame_arrived)
        capture.event(on_closed)
        control = capture.start_free_threaded()
        try:
            slot.wait_for_first(self.first_frame_timeout_s)
        except BaseException:
            control.stop()
            raise
        return control

    def latest(self) -> StreamFrame:
        with self.lock:
            slot = self.slot
        try:
            return slot.get()
        except RuntimeError as error:
            if isinstance(slot, NotStarted):
                raise
            raise CaptureLost(f"screen capture lost: {error.__cause__ or error}") from error

    def stop(self) -> None:
        with self.lock:
            control, self.control = self.control, None
            self.slot = NotStarted()
        if control is not None:
            control.stop()


def encode_rgb(rgb: np.ndarray, quality: int) -> bytes:
    buffer = io.BytesIO()
    Image.fromarray(rgb).save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


class WgcFrameSource(PixelFrameSource):
    def __init__(
        self, fps: float = STREAM_FPS, quality: int = JPEG_QUALITY, stream: ScreenStream | None = None
    ) -> None:
        super().__init__(WgcStream(fps) if stream is None else stream, quality)

    def newest(self, rect: Rect) -> bytes:
        return encode_rgb(crop_pixels(self.stream.latest(), rect), self.quality)
