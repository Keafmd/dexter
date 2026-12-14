import importlib

PLATFORMS = {"MacPlatform": "dexter_mac.platform"}

__all__ = sorted(PLATFORMS)


def __getattr__(name: str):
    if name not in PLATFORMS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(PLATFORMS[name]), name)
