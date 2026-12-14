import importlib

BACKENDS = {
    "X11Platform": "dexter_linux.x11",
    "WaylandPlatform": "dexter_linux.wayland",
}

__all__ = sorted(BACKENDS)


def __getattr__(name: str):
    if name not in BACKENDS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(BACKENDS[name]), name)
