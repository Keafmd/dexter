from typing import Protocol

from dexter_adapter_linux.wayland.link import Link
from dexter_client.permissions import Permission, PermissionMissing

SHARING = [Permission.SCREEN_SHARING, Permission.REMOTE_CONTROL]


class Access(Protocol):
    link: Link | None
    denial: str | None

    def recovery(self) -> str: ...

    def restorable(self) -> bool: ...

    def attempt(self) -> None: ...


class WaylandPermissions:
    def __init__(self, access: Access) -> None:
        self.access = access
        self.attempted = False

    def restore(self) -> None:
        if self.access.restorable():
            self.run_attempt()

    def missing(self) -> list[Permission]:
        link = self.access.link
        if link is not None and link.granted():
            return []
        return list(SHARING)

    def request(self, permission: Permission) -> None:
        if permission not in SHARING:
            raise ValueError(f"{permission.value} is not a Wayland permission")
        if not self.attempted:
            self.run_attempt()
        if self.access.denial is not None:
            raise PermissionMissing(SHARING, self.access.recovery())

    def run_attempt(self) -> None:
        self.attempted = True
        self.access.attempt()
