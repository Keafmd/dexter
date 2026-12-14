import importlib
from collections.abc import Iterator
from contextlib import contextmanager

from dexter_client.file_lock import FileScreenLock
from dexter_client.permissions import Permissions
from dexter_client.platform import MouseWatch, UserMouseHandler, WatchFailureHandler
from dexter_linux.lock import screen_lock
from vla_client.screen import Desktop, FrameSource
from vla_protocol import Platform as ProtocolPlatform

__all__ = ["X11Platform"]


def backend(module: str):
    return importlib.import_module(f"{__name__}.{module}")


class X11Platform:

    @property
    def name(self) -> ProtocolPlatform:
        return ProtocolPlatform.LINUX

    def desktop(self) -> Desktop:
        return backend("desktop").X11Desktop()

    def capture(self) -> FrameSource:
        return backend("capture").x11_frame_source()

    def watch_mouse(self, callback: UserMouseHandler, on_failure: WatchFailureHandler) -> MouseWatch:
        watch = backend("watch").X11MouseWatch(callback, on_failure)
        watch.start()
        return watch

    def screen_lock(self) -> FileScreenLock:
        return screen_lock()

    @contextmanager
    def permissions(self) -> Iterator[Permissions]:
        yield backend("permissions").X11Permissions()
