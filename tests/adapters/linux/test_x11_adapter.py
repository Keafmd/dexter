import os
import subprocess
import sys

import pytest

from dexter_client.adapter import Adapter
from vla_protocol import Platform

PROBE = """
import sys
import dexter_adapter_linux
from dexter_adapter_linux import X11Adapter
adapter = X11Adapter()
print(adapter.name.value)
print(adapter.screen_lock().path)
loaded = sorted(name for name in ("Xlib", "mss") if name in sys.modules)
print(",".join(loaded))
"""


def probe(environment: dict[str, str]) -> list[str]:
    result = subprocess.run(
        [sys.executable, "-I", "-c", PROBE], env=environment, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.splitlines()


def clean_environment(runtime_dir: str) -> dict[str, str]:
    kept = {key: value for key, value in os.environ.items() if key not in ("DISPLAY", "WAYLAND_DISPLAY")}
    return {**kept, "XDG_RUNTIME_DIR": runtime_dir}


def test_the_adapter_builds_with_no_display_and_loads_no_native_library(tmp_path):
    name, lock_path, loaded = probe(clean_environment(str(tmp_path)))

    assert name == "linux"
    assert lock_path == str(tmp_path / "dexter" / "screen.lock")
    assert loaded == ""


@pytest.fixture
def adapter():
    module = pytest.importorskip("dexter_adapter_linux.x11")
    return module.X11Adapter()


def test_the_adapter_declares_linux_in_the_handshake(adapter):
    assert adapter.name is Platform.LINUX


def test_the_adapter_satisfies_the_client_contract(adapter):
    assert isinstance(adapter, Adapter)


def test_the_adapter_takes_the_shared_linux_lock(adapter, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))

    assert adapter.screen_lock().path == tmp_path / "dexter" / "screen.lock"
