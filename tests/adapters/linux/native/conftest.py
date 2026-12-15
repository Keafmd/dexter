import importlib
import sys
from pathlib import Path

import pytest

from tests.adapters.linux.native.native_support import LINUX_PACKAGE, NATIVE

sys.path.insert(0, str(LINUX_PACKAGE))


@pytest.fixture(scope="session")
def child(tmp_path_factory) -> Path:
    output = tmp_path_factory.mktemp("child") / "dexter-wayland-capture"
    importlib.import_module("hatch_build").compile_child(NATIVE / "wayland_capture.c", output)
    return output
