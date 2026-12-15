import math
import threading
import time
from collections import deque
from collections.abc import Callable
from enum import Enum
from typing import Protocol

from dexter_adapter_linux.wayland import config
from dexter_adapter_linux.wayland.capture import CURSOR_OFF_DISPLAY, CURSOR_ON_DISPLAY, CURSOR_UNKNOWN, Observation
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

    def latest_at(self, at: float) -> float | None:
        with self.lock:
            entries = list(self.entries)
        for sent_at, _ in reversed(entries):
            if sent_at <= at:
                return sent_at
        return None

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
        self.resting: tuple[float, float] | None = None
        self.off = False
        self.departure_pending = False
        self.accounted = -math.inf

    def judge(self, observation: Observation) -> Verdict:
        if observation.state == CURSOR_UNKNOWN:
            return Verdict.UNKNOWN
        if observation.state == CURSOR_OFF_DISPLAY:
            return self.judge_off(observation.at)
        if observation.state != CURSOR_ON_DISPLAY:
            raise ValueError(f"unknown cursor state {observation.state}")
        point = (observation.x, observation.y)
        if self.off:
            self.off = False
            self.departure_pending = False
            self.anchor = point
            if self.resting is not None and self.near(point, self.resting):
                return Verdict.STILL
            return self.explained(point, observation.at)
        if self.anchor is None:
            self.anchor = point
            return Verdict.STILL
        if self.near(point, self.anchor):
            return Verdict.STILL
        self.anchor = point
        return self.explained(point, observation.at)

    def judge_off(self, at: float) -> Verdict:
        latest = self.sent.latest_at(at)
        if not self.off:
            self.off = True
            self.resting = self.anchor
            self.anchor = None
            if self.resting is None:
                self.accounted = -math.inf if latest is None else latest
            else:
                self.departure_pending = True
        if latest is not None and at - latest <= config.LAG_WINDOW_S:
            return Verdict.STILL
        if self.departure_pending:
            self.departure_pending = False
            self.accounted = -math.inf if latest is None else latest
            return Verdict.LEFT_DISPLAY
        if latest is not None and latest > self.accounted:
            self.accounted = latest
            return Verdict.LEFT_DISPLAY
        return Verdict.STILL

    @staticmethod
    def near(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) <= config.POSITION_TOLERANCE_PX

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
