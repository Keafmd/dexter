import os

from Xlib import display as xdisplay
from Xlib import error
from Xlib.ext import xinput

XINPUT_EXTENSION = "XInputExtension"
GENERIC_EVENT_EXTENSION = "Generic Event Extension"
XTEST_EXTENSION = "XTEST"
XINPUT_VERSION = (2, 2)


class DisplayUnavailable(RuntimeError):
    pass


def open_display() -> xdisplay.Display:
    name = os.environ.get("DISPLAY")
    if not name:
        raise DisplayUnavailable("DISPLAY is not set, so there is no X11 display to use")
    try:
        return xdisplay.Display(name)
    except (error.DisplayNameError, error.DisplayConnectionError) as failure:
        raise DisplayUnavailable(f"cannot open the X11 display {name!r}: {failure}") from failure


def xinput_version(display: xdisplay.Display) -> tuple[int, int] | None:
    if not display.has_extension(XINPUT_EXTENSION):
        return None
    try:
        reply = xinput.XIQueryVersion(
            display=display.display,
            opcode=display.display.get_extension_major(xinput.extname),
            major_version=XINPUT_VERSION[0],
            minor_version=XINPUT_VERSION[1],
        )
    except error.BadRequest:
        return None
    return reply.major_version, reply.minor_version


def has_xtest(display: xdisplay.Display) -> bool:
    return bool(display.has_extension(XTEST_EXTENSION))


def has_required_xinput(display: xdisplay.Display) -> bool:
    if not display.has_extension(GENERIC_EVENT_EXTENSION):
        return False
    version = xinput_version(display)
    return version is not None and version >= XINPUT_VERSION
