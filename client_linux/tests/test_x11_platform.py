import os
import subprocess
import sys

import pytest

from dexter_client.platform import Platform
from vla_protocol import Platform as ProtocolPlatform

PROBE = """
import sys
import dexter_linux
from dexter_linux import X11Platform
platform = X11Platform()
print(platform.name.value)
print(platform.screen_lock().path)
loaded = sorted(name for name in ("Xlib", "pynput", "mss") if name in sys.modules)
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


def test_the_platform_builds_with_no_display_and_loads_no_native_library(tmp_path):
    name, lock_path, loaded = probe(clean_environment(str(tmp_path)))

    assert name == "linux"
    assert lock_path == str(tmp_path / "dexter" / "screen.lock")
    assert loaded == ""


@pytest.fixture
def platform():
    module = pytest.importorskip("dexter_linux.x11")
    return module.X11Platform()


def test_the_platform_declares_linux_in_the_handshake(platform):
    assert platform.name is ProtocolPlatform.LINUX


def test_the_platform_satisfies_the_client_contract(platform):
    assert isinstance(platform, Platform)


def test_the_platform_takes_the_shared_linux_lock(platform, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))

    assert platform.screen_lock().path == tmp_path / "dexter" / "screen.lock"
