import threading
import time

from dexter_adapter_linux.wayland import config
from dexter_adapter_linux.wayland.capture import (
    KIND_CURSOR,
    KIND_FRAME,
    CaptureChild,
    CaptureFailed,
    Observation,
    Reply,
    observe,
)
from dexter_adapter_linux.wayland.portal import Bus, PortalSession, SessionClosed
from dexter_adapter_linux.wayland.tokens import RestoreTokenStore
from dexter_adapter_linux.wayland.watch import SentLog
from dexter_client.permissions import Permission, PermissionMissing
from vla_protocol import Rect

RECOVERY = "Start a new session and approve screen sharing and remote control in the desktop prompt."
SHARING_MISSING = (Permission.SCREEN_SHARING, Permission.REMOTE_CONTROL)


class Link:
    def __init__(self, portal: PortalSession, bus: Bus, tokens: RestoreTokenStore, child_command: list[str]) -> None:
        self.portal = portal
        self.bus = bus
        self.tokens = tokens
        self.child_command = child_command
        self.sent = SentLog()
        self.child: CaptureChild | None = None
        self.guard = threading.Lock()
        self.failure: BaseException | None = None
        self.closed = False

    @property
    def display(self) -> Rect:
        return self.portal.display

    def granted(self) -> bool:
        return not (self.portal.revoked.is_set() or self.portal.closed)

    def require_alive(self) -> None:
        if not self.granted():
            raise PermissionMissing(SHARING_MISSING, RECOVERY)
        if self.failure is not None:
            raise RuntimeError(f"Wayland capture stopped: {self.failure}") from self.failure

    def fail(self, error: BaseException) -> None:
        with self.guard:
            if self.failure is None:
                self.failure = error

    def ensure_child(self) -> CaptureChild:
        with self.guard:
            if self.child is None:
                child = CaptureChild(self.child_command, self.portal.pipewire_fd, self.portal.node)
                child.start()
                self.child = child
            return self.child

    def request(self, kind: int, wait_s: float) -> Reply:
        self.require_alive()
        try:
            return self.ensure_child().request(kind, wait_s)
        except CaptureFailed as error:
            self.fail(error)
            raise

    def frame(self, wait_s: float) -> Reply:
        return self.request(KIND_FRAME, wait_s)

    def observe(self) -> Observation:
        reply = self.request(KIND_CURSOR, config.REPLY_WAIT_S)
        try:
            return observe(reply, self.display, time.monotonic())
        except CaptureFailed as error:
            self.fail(error)
            raise

    def notify(self, member: str, signature: str, body: tuple, *, releasing: bool = False) -> None:
        if releasing:
            if not self.granted():
                raise PermissionMissing(SHARING_MISSING, RECOVERY)
        else:
            self.require_alive()
        try:
            self.portal.notify(member, signature, body)
        except SessionClosed as error:
            raise PermissionMissing(SHARING_MISSING, RECOVERY) from error

    def close(self) -> None:
        with self.guard:
            if self.closed:
                return
            self.closed = True
            child = self.child
        try:
            if child is not None:
                child.stop()
        finally:
            try:
                self.portal.close()
            finally:
                self.bus.close()
