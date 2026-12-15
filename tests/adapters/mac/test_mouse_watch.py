import os
import threading
from types import SimpleNamespace

import pytest
import Quartz

from dexter_adapter_mac import mouse_watch as watch_module
from dexter_adapter_mac.mouse_watch import MacUserMouse

OTHER_PID = os.getpid() + 1


class FakeQuartz:
    def __init__(self, tap: object = "tap") -> None:
        self.tap = tap
        self.log: list = []
        self.running = threading.Event()
        self.stop_loop = threading.Event()
        self.pid = OTHER_PID

    def __getattr__(self, name: str):
        return getattr(Quartz, name)

    def CGEventTapCreate(self, *args):
        self.callback = args[-2]
        return self.tap

    def CFRunLoopGetCurrent(self) -> str:
        return "loop"

    def CFMachPortCreateRunLoopSource(self, *args) -> str:
        return "source"

    def CFRunLoopAddSource(self, *args) -> None:
        return None

    def CGEventTapEnable(self, tap, enabled) -> None:
        self.log.append(("enable", enabled))

    def CFRunLoopRun(self) -> None:
        self.running.set()
        self.stop_loop.wait(5)

    def CFMachPortInvalidate(self, tap) -> None:
        self.log.append("invalidate")

    def CFRunLoopStop(self, loop) -> None:
        self.log.append("stop loop")
        self.stop_loop.set()

    def CGEventGetIntegerValueField(self, event, field) -> int:
        return self.pid


@pytest.fixture
def failures() -> list[Exception]:
    return []


@pytest.fixture
def fake(monkeypatch) -> FakeQuartz:
    quartz = FakeQuartz()
    monkeypatch.setattr(watch_module, "Quartz", quartz)
    return quartz


def test_a_watch_starts_the_tap_and_stops_it_and_its_thread(fake, failures):
    watch = MacUserMouse(lambda at: None, failures.append)
    watch.start()
    assert fake.running.wait(5)
    watch.stop()
    assert not watch.thread.is_alive()
    assert fake.log == [("enable", True), ("enable", False), "invalidate", "stop loop"]


def test_stopping_twice_changes_nothing(fake, failures):
    watch = MacUserMouse(lambda at: None, failures.append)
    watch.start()
    watch.stop()
    watch.stop()
    assert fake.log.count("invalidate") == 1


def test_macos_refusing_the_tap_fails_the_start(monkeypatch, failures):
    monkeypatch.setattr(watch_module, "Quartz", FakeQuartz(tap=None))
    watch = MacUserMouse(lambda at: None, failures.append)
    with pytest.raises(RuntimeError, match="macOS refused the event tap"):
        watch.start()


def test_an_event_from_another_process_reports_the_user_and_our_own_does_not(fake, failures):
    seen: list[float] = []
    watch = MacUserMouse(seen.append, failures.append)
    event = SimpleNamespace()
    watch.seen(None, Quartz.kCGEventMouseMoved, event, None)
    assert len(seen) == 1
    fake.pid = os.getpid()
    watch.seen(None, Quartz.kCGEventMouseMoved, event, None)
    assert len(seen) == 1


def test_a_disabled_tap_is_switched_on_again_and_reports_nothing(fake, failures):
    seen: list[float] = []
    watch = MacUserMouse(seen.append, failures.append)
    watch.tap = "tap"
    watch.seen(None, Quartz.kCGEventTapDisabledByTimeout, SimpleNamespace(), None)
    assert fake.log == [("enable", True)]
    assert seen == []


def test_a_run_loop_that_ends_without_a_stop_reports_one_failure(fake, failures):
    fake.stop_loop.set()
    watch = MacUserMouse(lambda at: None, failures.append)
    watch.start()
    watch.thread.join(5)
    assert not watch.thread.is_alive()
    assert len(failures) == 1
    assert "run loop ended" in str(failures[0])
    watch.stop()
    assert len(failures) == 1


def test_a_run_loop_that_raises_reports_that_error_once(fake, failures, monkeypatch):
    boom = RuntimeError("the loop broke")

    def run() -> None:
        raise boom

    monkeypatch.setattr(fake, "CFRunLoopRun", run)
    watch = MacUserMouse(lambda at: None, failures.append)
    watch.start()
    watch.thread.join(5)
    assert failures == [boom]


def test_a_failing_callback_reports_one_failure_and_the_event_still_passes(fake, failures):
    boom = ValueError("the callback refused")

    def refuse(at: float) -> None:
        raise boom

    watch = MacUserMouse(refuse, failures.append)
    event = SimpleNamespace()
    assert watch.seen(None, Quartz.kCGEventMouseMoved, event, None) is event
    watch.seen(None, Quartz.kCGEventMouseMoved, event, None)
    assert failures == [boom]


def test_a_normal_stop_reports_no_failure(fake, failures):
    watch = MacUserMouse(lambda at: None, failures.append)
    watch.start()
    assert fake.running.wait(5)
    watch.stop()
    assert failures == []


def test_a_callback_failure_after_stop_reports_nothing(fake, failures):
    def refuse(at: float) -> None:
        raise ValueError("late")

    watch = MacUserMouse(refuse, failures.append)
    watch.start()
    watch.stop()
    watch.seen(None, Quartz.kCGEventMouseMoved, SimpleNamespace(), None)
    assert failures == []
