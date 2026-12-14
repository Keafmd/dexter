import io
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import x11_support
from PIL import Image
from x11_support import require_display, wait_until, x11

from vla_protocol import Rect

RED = 0xFF0000
BLUE = 0x0000FF
COLOUR_TOLERANCE = 40


@pytest.fixture
def capture():
    require_display()
    return x11("capture")


def centre_colour(jpeg: bytes) -> tuple[int, int, int]:
    image = Image.open(io.BytesIO(jpeg)).convert("RGB")
    return image.getpixel((image.width // 2, image.height // 2))


def close_to(colour: tuple[int, int, int], expected: tuple[int, int, int]) -> bool:
    return all(abs(a - b) <= COLOUR_TOLERANCE for a, b in zip(colour, expected, strict=True))


def test_the_monitor_matches_the_x_screen(capture):
    width, height = x11_support.screen_size()

    assert capture.monitor_rects() == (Rect(0, 0, width, height),)


def test_the_frame_source_returns_the_pixels_on_the_screen(capture):
    source = capture.x11_frame_source()
    source.start(capture.monitor_rects()[0])
    try:
        with x11_support.recorder(50, 60, 200, 100, background=RED):
            frame = source.newest(Rect(50, 60, 200, 100))
    finally:
        source.stop()

    assert close_to(centre_colour(frame), (255, 0, 0))


def test_a_new_frame_shows_what_changed_on_the_screen(capture):
    source = capture.x11_frame_source()
    source.start(capture.monitor_rects()[0])
    try:
        with x11_support.recorder(50, 60, 200, 100, background=RED) as shown:
            red = centre_colour(source.newest(Rect(50, 60, 200, 100)))
            shown.window.change_attributes(background_pixel=BLUE)
            shown.window.clear_area(0, 0, 200, 100)
            shown.display.sync()
            wait_until(
                lambda: close_to(centre_colour(source.newest(Rect(50, 60, 200, 100))), (0, 0, 255)),
                "the screen to show the new colour",
            )
    finally:
        source.stop()

    assert close_to(red, (255, 0, 0))


def test_the_source_checks_and_stops_cleanly(capture):
    source = capture.x11_frame_source()
    source.start(capture.monitor_rects()[0])
    source.check()
    source.stop()

    assert source.restarts() == ()
    with pytest.raises(RuntimeError, match="not started"):
        source.check()


def test_threads_grabbing_and_listing_monitors_together_do_not_crash(capture):
    source = capture.x11_frame_source()
    source.start(capture.monitor_rects()[0])

    def hammer(task) -> None:
        for _ in range(25):
            task()

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            jobs = [pool.submit(hammer, task) for task in (source.check, capture.monitor_rects) for _ in range(3)]
            for job in jobs:
                job.result()
    finally:
        source.stop()
