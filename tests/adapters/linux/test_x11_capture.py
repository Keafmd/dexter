import importlib
import threading
import time

import numpy as np
import pytest

from vla_protocol import Rect


class OverlapRecorder:
    def __init__(self):
        self.lock = threading.Lock()
        self.open_now = 0
        self.most_open = 0

    def enter(self) -> None:
        with self.lock:
            self.open_now += 1
            self.most_open = max(self.most_open, self.open_now)

    def exit(self) -> None:
        with self.lock:
            self.open_now -= 1


SQUARE = {"left": 0, "top": 0, "width": 8, "height": 8}


class RecordingSource:
    def __init__(self, recorder: OverlapRecorder, opened_in: list[str], monitors=(SQUARE, SQUARE)):
        self.recorder = recorder
        self.opened_in = opened_in
        self.monitors = list(monitors)

    def __call__(self, backend: str):
        assert backend == "xlib"
        self.opened_in.append(threading.current_thread().name)
        return self

    def __enter__(self):
        self.recorder.enter()
        return self

    def __exit__(self, *_exc):
        self.recorder.exit()
        return False

    def grab(self, monitor):
        assert self.opened_in[-1] == threading.current_thread().name
        time.sleep(0.02)
        return np.zeros((monitor["height"], monitor["width"], 4), np.uint8)


@pytest.fixture
def capture():
    return importlib.import_module("dexter_adapter_linux.x11.capture")


def test_the_capture_uses_the_xlib_backend_that_reads_xvnc(capture):
    assert capture.CAPTURE_BACKEND == "xlib"


def test_x11_sources_from_two_threads_never_overlap(capture, monkeypatch):
    recorder = OverlapRecorder()
    monkeypatch.setattr(capture.mss, "MSS", RecordingSource(recorder, []))
    stream = capture.X11ScreenStream()
    stream.start(Rect(0, 0, 8, 8))
    work = [stream.latest, capture.monitor_rects, capture.monitor_rects, stream.latest]

    threads = [threading.Thread(target=task) for task in work for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert recorder.most_open == 1
    assert recorder.open_now == 0


def test_frames_grab_from_a_thread_other_than_the_one_that_started_the_stream(capture, monkeypatch):
    opened_in: list[str] = []
    monkeypatch.setattr(capture.mss, "MSS", RecordingSource(OverlapRecorder(), opened_in))
    stream = capture.X11ScreenStream()
    stream.start(Rect(0, 0, 640, 480))
    frames = []

    worker = threading.Thread(target=lambda: frames.append(stream.latest()), name="capture")
    worker.start()
    worker.join()
    stream.stop()

    assert frames[0].pixels.shape == (480, 640, 4)
    assert opened_in[-1] == "capture"


def test_each_frame_is_numbered_and_carries_the_streamed_display(capture, monkeypatch):
    monkeypatch.setattr(capture.mss, "MSS", RecordingSource(OverlapRecorder(), []))
    stream = capture.X11ScreenStream()
    display = Rect(0, 0, 32, 16)
    stream.start(display)

    first, second = stream.latest(), stream.latest()

    assert second.number == first.number + 1
    assert first.display == display


def test_a_stream_that_is_not_started_has_no_frame(capture):
    with pytest.raises(RuntimeError, match="not started"):
        capture.X11ScreenStream().latest()


def test_a_stopped_stream_has_no_frame(capture, monkeypatch):
    monkeypatch.setattr(capture.mss, "MSS", RecordingSource(OverlapRecorder(), []))
    stream = capture.X11ScreenStream()
    stream.start(Rect(0, 0, 8, 8))
    stream.stop()

    with pytest.raises(RuntimeError, match="not started"):
        stream.latest()


def test_a_second_start_is_refused(capture, monkeypatch):
    monkeypatch.setattr(capture.mss, "MSS", RecordingSource(OverlapRecorder(), []))
    stream = capture.X11ScreenStream()
    stream.start(Rect(0, 0, 8, 8))

    with pytest.raises(RuntimeError, match="already started"):
        stream.start(Rect(0, 0, 8, 8))


def test_monitor_rects_skip_the_virtual_screen(capture, monkeypatch):
    monitors = (
        {"left": 0, "top": 0, "width": 30, "height": 10},
        {"left": 0, "top": 0, "width": 10, "height": 10},
        {"left": 10, "top": 0, "width": 20, "height": 10},
    )
    monkeypatch.setattr(capture.mss, "MSS", RecordingSource(OverlapRecorder(), [], monitors))

    assert capture.monitor_rects() == (Rect(0, 0, 10, 10), Rect(10, 0, 20, 10))
