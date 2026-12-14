import importlib
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the Wayland backend needs a POSIX system")


def bus_module():
    pytest.importorskip("jeepney")
    return importlib.import_module("dexter_linux.wayland.bus")


def test_variants_unwrap_to_plain_values():
    unwrap = bus_module().unwrap
    results = {"devices": ("u", 3), "streams": ("a(ua{sv})", [(7, {"size": ("(ii)", (10, 20))})])}
    assert unwrap(results) == {"devices": 3, "streams": [(7, {"size": (10, 20)})]}


def test_a_file_descriptor_unwraps_to_a_raw_descriptor():
    module = bus_module()
    FileDescriptor = importlib.import_module("jeepney.fds").FileDescriptor
    raw = os.open(os.devnull, os.O_RDONLY)
    unwrapped = module.unwrap(FileDescriptor(raw))
    assert isinstance(unwrapped, int)
    os.close(unwrapped)
