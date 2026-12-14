from collections.abc import Callable, Sequence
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


MANUAL_RECOVERY = "Grant the access in the system settings or the desktop prompt, then open the session again."


def ensure_permissions(permissions: Permissions, prompt: Callable[[Permission], bool] | None = None) -> None:
    requested: set[Permission] = set()
    prompted: set[Permission] = set()
    while missing := permissions.missing():
        permission = missing[0]
        if permission not in requested:
            requested.add(permission)
            permissions.request(permission)
        elif prompt is not None and permission not in prompted:
            prompted.add(permission)
            if not prompt(permission):
                raise PermissionMissing(missing, MANUAL_RECOVERY)
        else:
            raise PermissionMissing(missing, MANUAL_RECOVERY)
