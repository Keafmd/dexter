from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from dexter_client.errors import ScreenBusy
from dexter_client.permissions import Permissions
from vla_client.screen import Desktop, FrameSource
from vla_protocol import Platform as ProtocolPlatform

__all__ = [
    "Holder",
    "MouseWatch",
    "Platform",
    "ScreenBusy",
    "ScreenLock",
    "UserMouseHandler",
    "WatchFailureHandler",
]

UserMouseHandler = Callable[[float], None]
WatchFailureHandler = Callable[[Exception], None]


@dataclass(frozen=True)
class Holder:
    pid: int
    started_at: str


class MouseWatch(Protocol):
    def stop(self) -> None: ...


class ScreenLock(Protocol):
    def acquire(self) -> None: ...

    def release(self) -> None: ...


@runtime_checkable
class Platform(Protocol):

    @property
    def name(self) -> ProtocolPlatform: ...

    def desktop(self) -> Desktop: ...

    def capture(self) -> FrameSource: ...

    def watch_mouse(self, callback: UserMouseHandler, on_failure: WatchFailureHandler) -> MouseWatch: ...

    def screen_lock(self) -> ScreenLock: ...

    def permissions(self) -> AbstractContextManager[Permissions]: ...
