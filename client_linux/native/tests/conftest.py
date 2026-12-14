import importlib
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS.parent.parent))

NATIVE = importlib.import_module("native_support").NATIVE


@pytest.fixture(scope="session")
def child(tmp_path_factory) -> Path:
    output = tmp_path_factory.mktemp("child") / "dexter-wayland-capture"
    importlib.import_module("hatch_build").compile_child(NATIVE / "wayland_capture.c", output)
    return output
