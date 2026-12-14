import threading
from contextlib import contextmanager

from fake_desktop import FakeDesktop
from fake_permissions_flow import FakePermissions

from dexter_client.platform import Holder, ScreenBusy
from vla_protocol import Platform as ProtocolPlatform


class LockState:
    def __init__(self) -> None:
        self.held = False
        self.guard = threading.Lock()


class FakeLock:
    def __init__(self, state: LockState, order: list[str]) -> None:
        self.state = state
        self.order = order
        self.mine = False

    def acquire(self) -> None:
        with self.state.guard:
            if self.state.held:
                raise ScreenBusy(Holder(4242, "2026-01-01T00:00:00+00:00"))
            self.state.held = True
        self.mine = True
        self.order.append("lock_acquire")

    def release(self) -> None:
        self.order.append("lock_release")
        if self.mine:
            self.mine = False
            with self.state.guard:
                self.state.held = False


class FakeWatch:
    def __init__(self, callback, on_failure, order: list[str]) -> None:
        self.callback = callback
        self.on_failure = on_failure
        self.order = order
        self.stop_count = 0

    def stop(self) -> None:
        self.order.append("watch_stop")
        self.stop_count += 1

    def fail(self, error: Exception) -> None:
        self.on_failure(error)

    def move(self, start: float, seconds: float, every_s: float = 0.02) -> None:
        for i in range(round(seconds / every_s) + 1):
            self.callback(start + i * every_s)


class FakePlatform:
    name = ProtocolPlatform.MACOS

    def __init__(
        self,
        permissions: FakePermissions | None = None,
        lock_state: LockState | None = None,
        desktop: FakeDesktop | None = None,
        order: list[str] | None = None,
    ) -> None:
        self.order = [] if order is None else order
        self.fake_desktop = FakeDesktop(order=self.order) if desktop is None else desktop
        self.fake_desktop.order = self.order
        self.fake_permissions = FakePermissions(order=self.order) if permissions is None else permissions
        self.fake_permissions.order = self.order
        self.lock_state = LockState() if lock_state is None else lock_state
        self.watches: list[FakeWatch] = []
        self.watch_error: Exception | None = None
        self.permissions_error: Exception | None = None
        self.frame_source = object()
        self.inside_permissions = False
        self.watch_failure: Exception | None = None

    def require_permissions(self, what: str) -> None:
        if not self.inside_permissions:
            raise RuntimeError(f"{what} needs platform.permissions() first")

    def desktop(self):
        self.require_permissions("desktop")
        return self.fake_desktop

    def capture(self):
        self.require_permissions("capture")
        return self.frame_source

    def watch_mouse(self, callback, on_failure) -> FakeWatch:
        self.require_permissions("watch_mouse")
        self.order.append("watch_start")
        if self.watch_error is not None:
            raise self.watch_error
        watch = FakeWatch(callback, on_failure, self.order)
        self.watches.append(watch)
        if self.watch_failure is not None:
            watch.fail(self.watch_failure)
        return watch

    def screen_lock(self) -> FakeLock:
        return FakeLock(self.lock_state, self.order)

    @contextmanager
    def permissions(self):
        self.order.append("permissions_enter")
        if self.permissions_error is not None:
            raise self.permissions_error
        self.inside_permissions = True
        try:
            yield self.fake_permissions
        finally:
            self.inside_permissions = False
            self.order.append("permissions_exit")
