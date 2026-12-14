from vla_client.screen import WindowInfo, sizeable
from vla_protocol import Rect

ANY_PROPERTY_TYPE = 0
SKIPPED_WINDOW_TYPES = ("_NET_WM_WINDOW_TYPE_DESKTOP", "_NET_WM_WINDOW_TYPE_DOCK")


def list_windows(display, vanished: tuple[type[BaseException], ...]) -> tuple[WindowInfo, ...]:
    root = display.screen().root
    if root.get_full_property(display.intern_atom("_NET_SUPPORTING_WM_CHECK"), ANY_PROPERTY_TYPE) is None:
        raise RuntimeError("no window manager runs on this display")
    client_list = root.get_full_property(display.intern_atom("_NET_CLIENT_LIST"), ANY_PROPERTY_TYPE)
    window_ids = client_list.value if client_list is not None else []
    windows = []
    for window_id in window_ids:
        try:
            info = window_info(display, display.create_resource_object("window", window_id))
        except vanished:
            continue
        if info is not None:
            windows.append(info)
    return sizeable(windows)


def window_info(display, window) -> WindowInfo | None:
    if window_type(display, window) in SKIPPED_WINDOW_TYPES:
        return None
    wm_class = window.get_wm_class()
    return WindowInfo(
        id=window.id,
        owner=wm_class[1] if wm_class else "",
        title=window_title(display, window),
        rect=root_rect(display, window),
    )


def window_type(display, window) -> str | None:
    prop = window.get_full_property(display.intern_atom("_NET_WM_WINDOW_TYPE"), ANY_PROPERTY_TYPE)
    if prop is None or not prop.value:
        return None
    return display.get_atom_name(prop.value[0])


def window_title(display, window) -> str:
    prop = window.get_full_property(display.intern_atom("_NET_WM_NAME"), display.intern_atom("UTF8_STRING"))
    if prop is None:
        return window.get_wm_name() or ""
    value = prop.value
    return value.decode() if isinstance(value, bytes) else str(value)


def root_rect(display, window) -> Rect:
    geometry = window.get_geometry()
    origin = display.screen().root.translate_coords(window, 0, 0)
    return Rect(origin.x, origin.y, geometry.width, geometry.height)
