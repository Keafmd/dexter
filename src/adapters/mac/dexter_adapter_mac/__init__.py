import importlib

ADAPTERS = {"MacAdapter": "dexter_adapter_mac.adapter"}

__all__ = sorted(ADAPTERS)


def __getattr__(name: str):
    if name not in ADAPTERS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    return getattr(importlib.import_module(ADAPTERS[name]), name)
