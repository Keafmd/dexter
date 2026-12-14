import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

from x11_support import SETTLE_S, nested_display, recorder, require_display, serve, wait_until, x11

from vla_client.screen import MouseCommand, ScreenPoint

pytestmark = pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")

INSIDE = ScreenPoint(300, 200)
ELSEWHERE = ScreenPoint(420, 330)


class Hand:

    def __init__(self, nested) -> None:
        self.desktop = nested.outer_desktop
        self.origin = nested.outer_origin

    def move(self, to: ScreenPoint) -> None:
        self.desktop.move(ScreenPoint(self.origin[0] + to.x, self.origin[1] + to.y), threading.Event())

    def press(self, to: ScreenPoint) -> None:
        self.desktop.click(ScreenPoint(self.origin[0] + to.x, self.origin[1] + to.y), "left", 1, threading.Event())


@pytest.fixture
def nested():
    with nested_display() as made:
        yield made


@pytest.fixture
def user(nested):
    return Hand(nested)


@pytest.fixture
def dexter(nested, monkeypatch):
    monkeypatch.setenv("DISPLAY", nested.inner)
    return x11("desktop").X11Desktop()


@pytest.fixture
def seen():
    return []


@pytest.fixture
def failures():
    return []


@pytest.fixture
def watch(nested, dexter, seen, failures):
    started = x11("watch").X11MouseWatch(seen.append, failures.append)
    started.start()
    yield started
    started.stop()


def test_dexter_input_does_not_reach_the_watcher(watch, dexter, seen):
    stopped = threading.Event()
    dexter.move(INSIDE, stopped)
    dexter.click(ELSEWHERE, "left", 2, stopped)
    dexter.click(INSIDE, "right", 1, stopped)
    dexter.drag(INSIDE, ELSEWHERE, stopped)
    dexter.apply(MouseCommand(INSIDE, False, False, 3))
    time.sleep(SETTLE_S)

    assert seen == []


def test_a_second_pointer_that_is_not_xtest_reaches_the_watcher(watch, user, seen):
    user.move(INSIDE)
    user.move(ELSEWHERE)
    wait_until(lambda: seen, "the second pointer to be seen")

    assert all(isinstance(at, float) for at in seen)
    assert seen == sorted(seen)


def test_a_click_of_the_second_pointer_reaches_the_watcher(watch, user, seen):
    user.press(INSIDE)
    wait_until(lambda: seen, "the second pointer click to be seen")


def test_the_watcher_stamps_events_with_the_monotonic_clock(watch, user, seen):
    before = time.monotonic()
    user.move(INSIDE)
    user.move(ELSEWHERE)
    wait_until(lambda: seen, "the second pointer to be seen")

    assert before <= seen[0] <= time.monotonic()


def test_the_second_pointer_is_seen_while_dexter_holds_a_button_over_a_window(watch, dexter, user, seen):
    with recorder():
        dexter.apply(MouseCommand(ScreenPoint(200, 200), True, False, 0))
        time.sleep(SETTLE_S)
        assert seen == []
        user.move(INSIDE)
        user.move(ELSEWHERE)
        wait_until(lambda: seen, "the second pointer to be seen during the drag")
        dexter.release_all()


def test_after_stop_nothing_is_reported(nested, dexter, user, seen, failures):
    watch = x11("watch").X11MouseWatch(seen.append, failures.append)
    watch.start()
    watch.stop()
    user.move(INSIDE)
    user.move(ELSEWHERE)
    time.sleep(SETTLE_S)

    assert seen == []


def test_stop_may_be_called_twice(nested, dexter, seen, failures):
    watch = x11("watch").X11MouseWatch(seen.append, failures.append)
    watch.start()
    watch.stop()
    watch.stop()


def test_a_failing_callback_reports_one_failure_and_stop_stays_quiet(nested, dexter, user, failures):
    refusal = ValueError("the callback refused")

    def refuse(_at: float) -> None:
        raise refusal

    watch = x11("watch").X11MouseWatch(refuse, failures.append)
    watch.start()
    user.move(INSIDE)
    user.move(ELSEWHERE)
    wait_until(lambda: failures, "the watch thread to fail")
    user.move(INSIDE)
    time.sleep(SETTLE_S)
    watch.stop()

    assert failures == [refusal]


def test_a_normal_stop_reports_no_failure(watch, user, seen, failures):
    user.move(INSIDE)
    user.move(ELSEWHERE)
    wait_until(lambda: seen, "the second pointer to be seen")
    watch.stop()

    assert failures == []


def test_a_failure_after_stop_reports_nothing(nested, dexter, failures):
    watch = x11("watch").X11MouseWatch(lambda _at: None, failures.append)
    watch.start()
    watch.stop()
    watch.fail(RuntimeError("late"))

    assert failures == []


def test_a_server_without_the_required_xinput_fails_to_start(monkeypatch, failures):
    require_display()
    with serve("Xvfb", "-screen", "0", "640x480x24", "-extension", "Generic Event Extension") as name:
        monkeypatch.setenv("DISPLAY", name)
        watch = x11("watch").X11MouseWatch(lambda _at: None, failures.append)

        with pytest.raises(RuntimeError, match="XInput"):
            watch.start()


def test_without_a_display_the_watch_fails_to_start(monkeypatch, failures):
    require_display()
    monkeypatch.delenv("DISPLAY")

    with pytest.raises(RuntimeError, match="DISPLAY"):
        x11("watch").X11MouseWatch(lambda _at: None, failures.append).start()
