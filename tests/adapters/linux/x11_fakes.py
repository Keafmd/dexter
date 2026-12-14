from dataclasses import dataclass, field
from types import SimpleNamespace

from vla_protocol import Rect

ATOMS = {
    "_NET_CLIENT_LIST": 1,
    "_NET_SUPPORTING_WM_CHECK": 5,
    "_NET_WM_WINDOW_TYPE": 2,
    "_NET_WM_NAME": 3,
    "UTF8_STRING": 4,
    "_NET_WM_WINDOW_TYPE_NORMAL": 10,
    "_NET_WM_WINDOW_TYPE_DESKTOP": 11,
    "_NET_WM_WINDOW_TYPE_DOCK": 12,
}


class WindowGone(Exception):
    pass


@dataclass
class FakeWindow:
    id: int
    wm_class: tuple[str, str]
    title: str | None
    window_type: str
    rect: Rect
    gone: bool = False
    properties: dict = field(init=False)

    def __post_init__(self):
        self.properties = {
            ATOMS["_NET_WM_WINDOW_TYPE"]: SimpleNamespace(value=[ATOMS[self.window_type]]),
        }
        if self.title is not None:
            self.properties[ATOMS["_NET_WM_NAME"]] = SimpleNamespace(value=self.title.encode())

    def get_full_property(self, atom, _type):
        if self.gone:
            raise WindowGone
        return self.properties.get(atom)

    def get_wm_class(self):
        return self.wm_class

    def get_wm_name(self):
        return None

    def get_geometry(self):
        if self.gone:
            raise WindowGone
        return SimpleNamespace(width=self.rect.w, height=self.rect.h)


class FakeRoot:
    def __init__(self, windows: list[FakeWindow], *, window_manager: bool):
        self.windows = windows
        self.window_manager = window_manager

    def get_full_property(self, atom, _type):
        if atom == ATOMS["_NET_SUPPORTING_WM_CHECK"]:
            return SimpleNamespace(value=[99]) if self.window_manager else None
        assert atom == ATOMS["_NET_CLIENT_LIST"]
        if not self.windows:
            return None
        return SimpleNamespace(value=[window.id for window in self.windows])

    def translate_coords(self, window, _x, _y):
        if window.gone:
            raise WindowGone
        return SimpleNamespace(x=window.rect.x, y=window.rect.y)


class FakeDisplay:
    def __init__(self, windows: list[FakeWindow], *, window_manager: bool = True):
        self.root = FakeRoot(windows, window_manager=window_manager)
        self.by_id = {window.id: window for window in windows}

    def screen(self):
        return SimpleNamespace(root=self.root)

    def intern_atom(self, name):
        return ATOMS[name]

    def get_atom_name(self, atom):
        return next(name for name, value in ATOMS.items() if value == atom)

    def create_resource_object(self, _kind, window_id):
        return self.by_id[window_id]
