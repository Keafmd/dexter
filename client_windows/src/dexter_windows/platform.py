import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from dexter_client.permissions import Permissions
from dexter_client.platform import MouseWatch, ScreenLock
from dexter_windows.config import lock_directory
from dexter_windows.permissions import WindowsPermissions
from vla_client.screen import Desktop, FrameSource
from vla_protocol import Platform as ProtocolPlatform

if sys.platform == "win32":
    from dexter_windows.capture import WgcFrameSource
    from dexter_windows.desktop import WindowsDesktop
    from dexter_windows.lock import WindowsScreenLock
    from dexter_windows.watch import WindowsUserMouse


class WindowsPlatform:
    name = ProtocolPlatform.WINDOWS

    def desktop(self) -> Desktop:
        return WindowsDesktop()

    def capture(self) -> FrameSource:
        return WgcFrameSource()

    def watch_mouse(self, callback: Callable[[float], None]) -> MouseWatch:
        watch = WindowsUserMouse(callback)
        watch.start()
        return watch

    def screen_lock(self) -> ScreenLock:
        return WindowsScreenLock(lock_directory())

    @contextmanager
    def permissions(self) -> Iterator[Permissions]:
        yield WindowsPermissions()
