import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from x11_support import BUTTON_MASK, pointer_mask, recorder, require_display, wait_until, x11

from vla_client.screen import ScreenPoint

DOUBLE_CLICK_MS = 400
LEFT = 1
RIGHT = 3
START = ScreenPoint(150, 150)
END = ScreenPoint(350, 300)


@pytest.fixture
def desktop():
    require_display()
    return x11("desktop").X11Desktop()


def test_a_left_click_presses_and_releases_at_the_point(desktop):
    with recorder() as shown:
        desktop.click(ScreenPoint(240, 210), "left", 1, threading.Event())
        wait_until(lambda: shown.of_kind("up"), "the button release")

    assert [(e[0], e[1], e[2], e[3]) for e in shown.snapshot() if e[0] != "motion"] == [
        ("down", 240, 210, LEFT),
        ("up", 240, 210, LEFT),
    ]


def test_a_right_click_uses_the_right_button(desktop):
    with recorder() as shown:
        desktop.click(ScreenPoint(240, 210), "right", 1, threading.Event())
        wait_until(lambda: shown.of_kind("up"), "the button release")

    assert [e[3] for e in shown.of_kind("down")] == [RIGHT]


@pytest.mark.parametrize("count", [2, 3])
def test_a_click_count_sends_separate_clicks_inside_the_double_click_interval(desktop, count):
    with recorder() as shown:
        desktop.click(ScreenPoint(240, 210), "left", count, threading.Event())
        wait_until(lambda: len(shown.of_kind("up")) >= count, "the last release")

    downs, ups = shown.of_kind("down"), shown.of_kind("up")
    assert len(downs) == len(ups) == count
    assert ups[-1][4] - downs[0][4] < DOUBLE_CLICK_MS
    assert all(up[4] <= next_down[4] for up, next_down in zip(ups, downs[1:], strict=False))


@pytest.mark.parametrize("count", [0, 4, -1])
def test_a_click_count_outside_one_to_three_is_refused(desktop, count):
    with pytest.raises(ValueError, match="count"):
        desktop.click(ScreenPoint(240, 210), "left", count, threading.Event())


def test_an_unknown_button_is_refused(desktop):
    with pytest.raises(ValueError, match="button"):
        desktop.click(ScreenPoint(240, 210), "middle", 1, threading.Event())


def test_a_click_after_a_stop_sends_nothing(desktop):
    stopped = threading.Event()
    stopped.set()
    with recorder() as shown:
        desktop.click(ScreenPoint(240, 210), "left", 3, stopped)
        shown.display.sync()
        events = shown.snapshot()

    assert events == []


class StopAfterWaits(threading.Event):

    def __init__(self, waits: int) -> None:
        super().__init__()
        self.waits_left = waits

    def wait(self, timeout=None) -> bool:
        self.waits_left -= 1
        if self.waits_left <= 0:
            self.set()
        return super().wait(0)


def test_a_stop_between_clicks_never_leaves_a_button_down(desktop):
    with recorder() as shown:
        desktop.click(ScreenPoint(240, 210), "left", 3, StopAfterWaits(1))
        wait_until(lambda: shown.of_kind("up"), "the release")
        downs, ups = shown.of_kind("down"), shown.of_kind("up")

    assert len(downs) == len(ups) == 1
    assert pointer_mask() & BUTTON_MASK == 0


def test_a_drag_presses_at_the_start_moves_along_the_path_and_releases_at_the_end(desktop):
    with recorder() as shown:
        desktop.drag(START, END, threading.Event())
        wait_until(lambda: shown.of_kind("up"), "the button release")
        events = shown.snapshot()

    kinds = [e[0] for e in events]
    assert kinds[0] == "motion" or kinds[0] == "down"
    assert kinds.count("down") == 1
    assert kinds[-1] == "up"
    assert shown.of_kind("down")[0][1:3] == (START.x, START.y)
    assert shown.of_kind("up")[0][1:3] == (END.x, END.y)
    moves = [(e[1], e[2]) for e in shown.of_kind("motion") if kinds.index("down") < events.index(e)]
    assert moves == sorted(moves)
    assert len(moves) >= 10


def test_a_stopped_drag_releases_the_button_where_it_stopped(desktop):
    with recorder() as shown:
        desktop.drag(START, END, StopAfterWaits(5))
        wait_until(lambda: shown.of_kind("up"), "the button release")
        release = shown.of_kind("up")

    assert len(release) == 1
    assert release[0][1:3] != (END.x, END.y)
    assert release[0][1:3] != (START.x, START.y)
    assert pointer_mask() & BUTTON_MASK == 0
