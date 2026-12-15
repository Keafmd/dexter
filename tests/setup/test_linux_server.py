import os
import signal
import subprocess
import sys
import time

import pytest

from dexter_setup import linux
from dexter_setup.linux import LinuxHooks
from dexter_setup.local_server import LocalServerError, LocalServerHooks

if sys.platform == "win32":
    pytest.skip("the Linux hooks use process groups", allow_module_level=True)

SPAWNER = (
    "import subprocess, sys, time\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "print(child.pid, flush=True)\n"
    "time.sleep(60)\n"
)
IGNORES_TERM = (
    "import signal, time\n"
    "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
    "print('ready', flush=True)\n"
    "time.sleep(60)\n"
)


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def wait_for_text(path, within_s=20.0) -> str:
    deadline = time.monotonic() + within_s
    while time.monotonic() < deadline:
        text = path.read_text().strip()
        if text:
            return text
        time.sleep(0.05)
    raise AssertionError(f"{path} stayed empty for {within_s:g} s")


def wait_gone(pid: int, within_s=5.0) -> bool:
    deadline = time.monotonic() + within_s
    while time.monotonic() < deadline:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return False


def start(hooks, tmp_path, script):
    path = tmp_path / "server.log"
    with open(path, "wb") as log:
        process = hooks.spawn([sys.executable, "-c", script], log)
    return process, path


def test_the_hooks_satisfy_the_local_server_protocol():
    assert isinstance(LinuxHooks(), LocalServerHooks)


def test_the_device_is_the_cuda_card_on_linux(monkeypatch):
    monkeypatch.setattr(linux.platform, "system", lambda: "Linux")
    assert LinuxHooks(cuda=lambda: "cuda:0").device() == "cuda:0"


def test_the_device_check_raises_off_linux(monkeypatch):
    monkeypatch.setattr(linux.platform, "system", lambda: "Darwin")
    with pytest.raises(LocalServerError, match="Linux"):
        LinuxHooks(cuda=lambda: "cuda:0").device()


def test_the_device_check_raises_the_reason_the_card_is_missing(monkeypatch):
    monkeypatch.setattr(linux.platform, "system", lambda: "Linux")

    def missing() -> str:
        raise LocalServerError("nvidia-smi was not found")

    with pytest.raises(LocalServerError, match="nvidia-smi was not found"):
        LinuxHooks(cuda=missing).device()


def test_a_command_that_cannot_start_raises_and_tracks_nothing(tmp_path):
    hooks = LinuxHooks()
    with open(tmp_path / "log", "wb") as log, pytest.raises(FileNotFoundError):
        hooks.spawn([str(tmp_path / "missing")], log)
    assert hooks.processes == {}


def test_stopping_ends_the_server_and_every_process_it_started(tmp_path):
    hooks = LinuxHooks()
    process, log = start(hooks, tmp_path, SPAWNER)
    child = int(wait_for_text(log).splitlines()[0])
    assert alive(child)
    hooks.stop(process)
    assert process.poll() is not None
    assert wait_gone(child)
    assert hooks.processes == {}


def test_a_server_that_ignores_the_stop_signal_is_killed(tmp_path):
    hooks = LinuxHooks(stop_within_s=0.5)
    process, log = start(hooks, tmp_path, IGNORES_TERM)
    assert wait_for_text(log) == "ready"
    hooks.stop(process)
    assert process.returncode == -signal.SIGKILL


def test_a_server_that_already_exited_stops_cleanly(tmp_path):
    hooks = LinuxHooks()
    process, _log = start(hooks, tmp_path, "pass")
    process.wait(20)
    hooks.stop(process)
    assert hooks.processes == {}


def test_only_a_server_the_hooks_started_stops(tmp_path):
    hooks = LinuxHooks()
    stranger = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        with pytest.raises(LocalServerError, match=str(stranger.pid)):
            hooks.stop(stranger)
        assert stranger.poll() is None
    finally:
        stranger.kill()
        stranger.wait()
