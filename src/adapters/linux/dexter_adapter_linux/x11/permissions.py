from contextlib import closing

from dexter_adapter_linux.x11.display import DisplayUnavailable, has_required_xinput, has_xtest, open_display
from dexter_client.permissions import Permission, PermissionMissing

RECOVERY = {
    Permission.DISPLAY_ACCESS: (
        "Start Dexter from a desktop session on X11. Set DISPLAY to that session's display "
        "and let this user connect to it, for example with xauth or xhost."
    ),
    Permission.X11_EXTENSIONS: (
        "Dexter needs the XTEST and XInput 2.2 extensions. Use an X server that offers both, "
        "such as Xorg, or start Xvfb without turning them off."
    ),
}


class X11Permissions:

    def missing(self) -> list[Permission]:
        try:
            display = open_display()
        except DisplayUnavailable:
            return [Permission.DISPLAY_ACCESS]
        with closing(display):
            if has_xtest(display) and has_required_xinput(display):
                return []
        return [Permission.X11_EXTENSIONS]

    def request(self, permission: Permission) -> None:
        if permission not in RECOVERY:
            raise ValueError(f"{permission.value} is not a permission on X11")
        raise PermissionMissing([permission], RECOVERY[permission])
