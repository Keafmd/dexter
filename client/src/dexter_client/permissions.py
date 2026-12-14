from collections.abc import Sequence
from enum import Enum
from typing import Protocol, runtime_checkable


class Permission(Enum):
    SCREEN_RECORDING = "Screen Recording"
    ACCESSIBILITY = "Accessibility"
    DISPLAY_ACCESS = "Display access"
    X11_EXTENSIONS = "X11 extensions"
    SCREEN_SHARING = "Screen sharing"
    REMOTE_CONTROL = "Remote control"


@runtime_checkable
class Permissions(Protocol):
    def missing(self) -> list[Permission]: ...

    def request(self, permission: Permission) -> None: ...


class PermissionMissing(Exception):

    def __init__(self, missing: Sequence[Permission], recovery: str) -> None:
        if not missing:
            raise ValueError("PermissionMissing needs at least one missing permission")
        self.missing = tuple(missing)
        self.recovery = recovery
        names = " and ".join(permission.value for permission in self.missing)
        super().__init__(f"{names} {'is' if len(self.missing) == 1 else 'are'} missing. {recovery}")
