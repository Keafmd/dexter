import importlib
import os
import struct
import sys
from pathlib import Path

HEADER = struct.Struct("<4sIIQQIIIIddIQ")
FAKE_CHILD = Path(__file__).with_name("wayland_fake_child.py")
BGRX = 8
RGBA = 11

DEFAULT_PROPERTIES = {
    ("org.freedesktop.portal.RemoteDesktop", "version"): 2,
    ("org.freedesktop.portal.RemoteDesktop", "AvailableDeviceTypes"): 3,
    ("org.freedesktop.portal.ScreenCast", "AvailableSourceTypes"): 3,
    ("org.freedesktop.portal.ScreenCast", "AvailableCursorModes"): 7,
}


def wl(name: str):
    return importlib.import_module(f"dexter_adapter_linux.wayland.{name}")


def header(kind, sequence=1, at_ns=1, width=4, height=2, stride=None, fmt=BGRX, x=0.0, y=0.0, state=1, payload=b""):
    stride = width * 4 if stride is None else stride
    return (
        HEADER.pack(b"DXWC", 1, kind, sequence, at_ns, width, height, stride, fmt, x, y, state, len(payload)) + payload
    )


class FakeBus:
    def __init__(self, *, responses=None, properties=None, streams=None, token="next-token", devices=3, fd=None):
        self.properties = {**DEFAULT_PROPERTIES, **(properties or {})}
        self.responses = responses or {}
        self.streams = streams if streams is not None else [(7, {"position": (0, 0), "size": (1280, 800)})]
        self.token = token
        self.devices = devices
        self.fd = fd if fd is not None else os.open(os.devnull, os.O_RDONLY)
        self.calls: list[tuple] = []
        self.closed_callbacks: dict[str, object] = {}
        self.bus_closed = False

    def property(self, interface, name):
        self.calls.append(("property", name))
        return self.properties[(interface, name)]

    def request(self, interface, member, leading, options):
        self.calls.append(("request", member, leading, options))
        if member in self.responses:
            return self.responses[member]
        if member == "CreateSession":
            return 0, {"session_handle": "/session/one"}
        if member == "Start":
            results = {"devices": self.devices, "streams": self.streams}
            if self.token is not None:
                results["restore_token"] = self.token
            return 0, results
        return 0, {}

    def call(self, path, interface, member, signature, body):
        self.calls.append(("call", member, path, signature, body))
        if member == "OpenPipeWireRemote":
            return (self.fd,)
        return ()

    def on_session_closed(self, handle, callback):
        self.calls.append(("watch", handle))
        self.closed_callbacks[handle] = callback

    def close(self):
        self.calls.append(("bus_close",))
        self.bus_closed = True

    def names(self):
        return [call[1] if call[0] in ("request", "call") else call[0] for call in self.calls]

    def requests(self, member):
        return [call for call in self.calls if call[0] == "request" and call[1] == member]

    def notifications(self, member=None):
        return [
            call
            for call in self.calls
            if call[0] == "call" and call[1].startswith("Notify") and (member is None or call[1] == member)
        ]

    def revoke(self, handle="/session/one"):
        self.closed_callbacks[handle]()


class MemoryStore:
    def __init__(self, token=None):
        self.token = token
        self.log: list[tuple] = []

    def load(self):
        return self.token

    def replace(self, token):
        self.log.append(("replace", token))
        self.token = token

    def clear(self):
        self.log.append(("clear",))
        self.token = None


def child_command(script_args=()):
    return [sys.executable, str(FAKE_CHILD), *script_args]
