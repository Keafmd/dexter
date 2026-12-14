import importlib
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from types import ModuleType


@dataclass(frozen=True)
class Pynput:
    keyboard: ModuleType
    mouse: ModuleType


@cache
def load_pynput() -> Pynput:
    return Pynput(importlib.import_module("pynput.keyboard"), importlib.import_module("pynput.mouse"))


def resolve_key(name: str):
    keyboard = load_pynput().keyboard
    if name in keyboard.Key.__members__:
        return keyboard.Key[name]
    if len(name) == 1:
        return keyboard.KeyCode.from_char(name)
    raise ValueError(f"unknown key {name!r}; use a pynput Key name or one character")


def resolve_keys(names: Sequence[str]) -> list:
    if not names:
        raise ValueError("no keys given")
    return [resolve_key(name) for name in names]
