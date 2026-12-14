from collections.abc import Callable

import Quartz


class Recorder:
    def __init__(self) -> None:
        self.events: list = []
        self.fail_on: int | None = None
        self.attempts = 0
        self.after_post: Callable[[int], None] = lambda number: None

    def post(self, tap: int, event) -> None:
        self.attempts += 1
        if self.attempts == self.fail_on:
            raise RuntimeError("post failed")
        self.events.append(event)
        self.after_post(len(self.events))


def kind_of(event) -> int:
    return Quartz.CGEventGetType(event)


def click_state_of(event) -> int:
    return Quartz.CGEventGetIntegerValueField(event, Quartz.kCGMouseEventClickState)


def point_of(event) -> tuple[int, int]:
    location = Quartz.CGEventGetLocation(event)
    return int(location.x), int(location.y)
