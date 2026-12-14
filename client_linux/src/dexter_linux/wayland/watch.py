import math
import threading
import time
from collections import deque
from collections.abc import Callable
from enum import Enum
from typing import Protocol

from dexter_linux.wayland import config
from dexter_linux.wayland.capture import CURSOR_OFF_DISPLAY, CURSOR_ON_DISPLAY, CURSOR_UNKNOWN, Observation
from vla_client.screen import ScreenPoint


class WatchUnavailable(RuntimeError):
    pass


class TrackingLost(RuntimeError):
    pass


class Verdict(Enum):
    STILL = "still"
    DEXTER = "dexter"
    USER = "user"
    LEFT_DISPLAY = "left the display"
    UNKNOWN = "unknown"


class SentLog:
    def __init__(self) -> None:
        self.entries: deque[tuple[float, ScreenPoint]] = deque()
        self.lock = threading.Lock()

    def record(self, point: ScreenPoint, at: float) -> None:
        with self.lock:
            self.entries.append((at, point))
            while len(self.entries) > 1 and self.entries[1][0] < at - config.SENT_HISTORY_S:
                self.entries.popleft()

    def explains(self, x: float, y: float, at: float) -> bool:
        window_start = at - config.LAG_WINDOW_S
        with self.lock:
            entries = list(self.entries)
        for sent_at, point in reversed(entries):
            if sent_at > at:
                continue
            if math.hypot(point.x - x, point.y - y) <= config.POSITION_TOLERANCE_PX:
                return True
            if sent_at < window_start:
                return False
        return False


class CursorJudge:
    def __init__(self, sent: SentLog) -> None:
        self.sent = sent
        self.anchor: tuple[float, float] | None = None
        self.left = False

    def judge(self, observation: Observation) -> Verdict:
        if observation.state == CURSOR_UNKNOWN:
            return Verdict.UNKNOWN
        if observation.state == CURSOR_OFF_DISPLAY:
            self.anchor = None
            self.left = True
            return Verdict.LEFT_DISPLAY
        if observation.state != CURSOR_ON_DISPLAY:
            raise ValueError(f"unknown cursor state {observation.state}")
        point = (observation.x, observation.y)
        if self.anchor is None:
            self.anchor = point
            if not self.left:
                return Verdict.STILL
            self.left = False
            return self.explained(point, observation.at)
        if math.hypot(point[0] - self.anchor[0], point[1] - self.anchor[1]) <= config.POSITION_TOLERANCE_PX:
            return Verdict.STILL
        self.anchor = point
        return self.explained(point, observation.at)

    def explained(self, point: tuple[float, float], at: float) -> Verdict:
        return Verdict.DEXTER if self.sent.explains(point[0], point[1], at) else Verdict.USER


class CursorSource(Protocol):
    sent: SentLog

    def observe(self) -> Observation: ...

    def fail(self, error: BaseException) -> None: ...


class WaylandWatch:
    def __init__(
        self,
        source: CursorSource,
        callback: Callable[[float], None],
        on_failure: Callable[[Exception], None],
    ) -> None:
        self.source = source
        self.callback = callback
        self.on_failure = on_failure
        self.guard = threading.Lock()
        self.stopped = False
        self.failed = False
        self.judge = CursorJudge(source.sent)
        self.halt = threading.Event()
        self.thread = threading.Thread(target=self.run, name="wayland-cursor-watch", daemon=True)
        self.unknown_since: float | None = None

    def start(self) -> None:
        deadline = time.monotonic() + config.CURSOR_START_WAIT_S
        while True:
            observation = self.source.observe()
            if self.judge.judge(observation) is not Verdict.UNKNOWN:
                break
            if time.monotonic() >= deadline:
                raise WatchUnavailable(
                    "the stream reports no cursor position, so the user's mouse cannot be told from Dexter's input"
                )
            time.sleep(config.CURSOR_POLL_S)
        self.thread.start()

    def run(self) -> None:
        try:
            while not self.halt.wait(config.CURSOR_POLL_S):
                self.step(self.source.observe())
        except Exception as error:  # noqa: BLE001
            lost = TrackingLost(f"cursor tracking stopped: {error}")
            self.source.fail(lost)
            self.report(lost)

    def report(self, error: Exception) -> None:
        with self.guard:
            if self.stopped or self.failed:
                return
            self.failed = True
        self.on_failure(error)

    def step(self, observation: Observation) -> None:
        verdict = self.judge.judge(observation)
        if verdict is Verdict.UNKNOWN:
            if self.unknown_since is None:
                self.unknown_since = observation.at
            elif observation.at - self.unknown_since > config.CURSOR_UNKNOWN_LIMIT_S:
                raise TrackingLost(f"the cursor position was unknown for over {config.CURSOR_UNKNOWN_LIMIT_S:g} s")
            return
        self.unknown_since = None
        if verdict in (Verdict.USER, Verdict.LEFT_DISPLAY):
            self.callback(observation.at)

    def stop(self) -> None:
        with self.guard:
            self.stopped = True
        self.halt.set()
        if self.thread.is_alive():
            self.thread.join(config.CHILD_STOP_WAIT_S)
            if self.thread.is_alive():
                raise RuntimeError("the cursor watch did not stop")
