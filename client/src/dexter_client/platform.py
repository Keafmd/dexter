from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from dexter_client.permissions import Permissions
from vla_client.screen import Desktop, FrameSource
from vla_protocol import Platform as ProtocolPlatform

UserMouseHandler = Callable[[float], None]
WatchFailureHandler = Callable[[Exception], None]


@dataclass(frozen=True)
class Holder:
    pid: int
    started_at: str


class ScreenBusy(Exception):

    def __init__(self, holder: Holder | None) -> None:
        self.holder = holder
        if holder is None:
            super().__init__("Another VLA session holds the screen. Its holder did not write its process id yet.")
        else:
            super().__init__(
                f"Another VLA session holds the screen: process {holder.pid}, started {holder.started_at}. "
                "Close that session first."
            )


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
