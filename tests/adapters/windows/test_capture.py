import io
import sys

import numpy as np
import pytest
from PIL import Image

if sys.platform != "win32":
    pytest.skip("the Windows capture runs on Windows", allow_module_level=True)

from dexter_adapter_windows.capture import WgcFrameSource, WgcStream, to_point_pixels
from dexter_adapter_windows.desktop import Layout, Monitor
from vla_client.screen import CaptureLost
from vla_protocol import Rect


def padded_bgra(width: int, height: int, bgr: tuple[int, int, int], pad: int = 16) -> np.ndarray:
    rows = np.zeros((height, width * 4 + pad), dtype=np.uint8)
    view = rows[:, : width * 4].reshape(height, width, 4)
    view[:, :, :3] = bgr
    view[:, :, 3] = 255
    return view


def test_a_padded_physical_frame_becomes_rgb_points():
    frame = padded_bgra(64, 48, (10, 20, 30))
    assert not frame.flags.c_contiguous
    pixels = to_point_pixels(frame, (32, 24))
    assert pixels.shape == (24, 32, 3)
    assert tuple(pixels[5, 5]) == (30, 20, 10)
    same = to_point_pixels(padded_bgra(32, 24, (1, 2, 3)), (32, 24))
    assert tuple(same[0, 0]) == (3, 2, 1)


class FakeFrame:
    def __init__(self, width: int, height: int, bgr=(10, 20, 30)) -> None:
        self.width, self.height = width, height
        self.frame_buffer = padded_bgra(width, height, bgr)


class FakeControl:
    def __init__(self) -> None:
        self.stopped = 0

    def stop(self) -> None:
        self.stopped += 1


class FakeCapture:
    def __init__(self, frames: list[FakeFrame], fail: Exception | None = None, close: bool = False) -> None:
        self.frames = frames
        self.fail = fail
        self.close = close
        self.handlers: dict[str, object] = {}
        self.control = FakeControl()

    def event(self, handler):
        self.handlers[handler.__name__] = handler
        return handler

    def start_free_threaded(self) -> FakeControl:
        if self.fail is not None:
            raise self.fail
        for frame in self.frames:
            self.arrive(frame)
        if self.close:
            self.handlers["on_closed"]()
        return self.control

    def arrive(self, frame: FakeFrame) -> FakeControl:
        control = FakeControl()
        self.handlers["on_frame_arrived"](frame, control)
        return control


MONITOR = Monitor(1, Rect(0, 0, 64, 48), 2.0, True)
SMALL = Layout((MONITOR,))


def stream_with(*captures: FakeCapture) -> tuple[WgcStream, list[dict]]:
    tried: list[dict] = []
    queue = list(captures)

    def open_capture(index: int, options: dict):
        assert index == MONITOR.index
        tried.append(options)
        return queue.pop(0)

    return WgcStream(30.0, lambda: SMALL, open_capture, first_frame_timeout_s=0.2), tried


def test_the_stream_holds_the_newest_frame_in_points():
    capture = FakeCapture([FakeFrame(64, 48, (1, 1, 1)), FakeFrame(64, 48, (10, 20, 30))])
    stream, tried = stream_with(capture)
    stream.start(MONITOR.points)
    frame = stream.latest()
    assert frame.pixels.shape == (24, 32, 3)
    assert frame.number == 2
    assert tuple(frame.pixels[0, 0]) == (30, 20, 10)
    assert tried[0] == {"draw_border": False, "minimum_update_interval": 33}
    stream.stop()
    assert capture.control.stopped == 1
    with pytest.raises(RuntimeError, match="not started"):
        stream.latest()


def test_the_stream_drops_options_this_windows_refuses():
    refused = FakeCapture([], fail=RuntimeError("Failed to set border"))
    working = FakeCapture([FakeFrame(64, 48)])
    stream, tried = stream_with(refused, working)
    stream.start(MONITOR.points)
    assert tried == [{"draw_border": False, "minimum_update_interval": 33}, {"draw_border": False}]
    assert stream.latest().number == 1


def test_a_stream_that_never_sends_a_frame_is_lost():
    stream, _ = stream_with(FakeCapture([]), FakeCapture([]), FakeCapture([]))
    with pytest.raises(CaptureLost, match="did not start"):
        stream.start(MONITOR.points)


def test_a_display_that_changes_size_loses_the_capture_and_stops_it():
    capture = FakeCapture([FakeFrame(64, 48)])
    stream, _ = stream_with(capture)
    stream.start(MONITOR.points)
    assert stream.latest().number == 1
    control = capture.arrive(FakeFrame(128, 96))
    assert control.stopped == 1
    with pytest.raises(CaptureLost, match="128x96"):
        stream.latest()


def test_a_capture_windows_closes_is_lost():
    capture = FakeCapture([FakeFrame(64, 48)])
    stream, _ = stream_with(capture)
    stream.start(MONITOR.points)
    capture.handlers["on_closed"]()
    with pytest.raises(CaptureLost, match="Windows closed the screen capture"):
        stream.latest()


def test_a_capture_that_fails_while_starting_is_tried_with_fewer_options():
    stream, tried = stream_with(FakeCapture([FakeFrame(64, 48)], close=True), FakeCapture([FakeFrame(64, 48)]))
    stream.start(MONITOR.points)
    assert len(tried) == 2
    assert stream.latest().number == 1


def test_a_display_that_is_gone_cannot_start():
    stream, _ = stream_with()
    with pytest.raises(CaptureLost, match="no display is"):
        stream.start(Rect(0, 0, 10, 10))


def test_the_frame_source_encodes_the_crop_in_true_colors():
    stream, _ = stream_with(FakeCapture([FakeFrame(64, 48, (200, 100, 50))]))
    source = WgcFrameSource(stream=stream, quality=95)
    source.start(MONITOR.points)
    jpeg = source.newest(Rect(4, 4, 16, 8))
    source.stop()
    with Image.open(io.BytesIO(jpeg)) as image:
        assert image.size == (16, 8)
        red, green, blue = image.convert("RGB").getpixel((8, 4))
    assert (abs(red - 50), abs(green - 100), abs(blue - 200)) < (4, 4, 4)


def test_capture_opens_the_monitor_input_reports_as_that_display():
    primary = Monitor(1, Rect(0, 0, 3840, 2560), 2.0, True)
    left = Monitor(2, Rect(-1920, 0, 1920, 1080), 1.0, False)
    layout = Layout((primary, left))
    opened: list[int] = []
    frames = {1: FakeFrame(3840, 2560), 2: FakeFrame(1920, 1080)}

    def open_capture(index: int, options: dict):
        opened.append(index)
        return FakeCapture([frames[index]])

    for display, monitor in zip(layout.displays, layout.monitors, strict=True):
        stream = WgcStream(30.0, lambda: layout, open_capture, first_frame_timeout_s=0.2)
        stream.start(display)
        assert stream.latest().pixels.shape == (monitor.points.h, monitor.points.w, 3)
        stream.stop()
    assert opened == [1, 2]
