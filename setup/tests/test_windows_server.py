import ctypes
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest

from dexter_setup import windows
from dexter_setup.local_server import LocalServerError, LocalServerHooks
from dexter_setup.windows import KillOnCloseJob, WindowsHooks

on_windows = pytest.mark.skipif(sys.platform != "win32", reason="the job object exists on Windows only")


class FakeKernel32:
    def __init__(self, fail: str | None = None):
        self.calls: list[tuple] = []
        self.fail = fail
        self.flags: int | None = None
        self.pid: int | None = None

    def record(self, name, *args):
        self.calls.append((name, *args))
        return name != self.fail

    def CreateJobObjectW(self, *args):
        self.calls.append(("CreateJobObjectW",))
        return 0 if self.fail == "CreateJobObjectW" else 11

    def SetInformationJobObject(self, handle, kind, limits, size):
        self.flags = limits._obj.BasicLimitInformation.LimitFlags
        return self.record("SetInformationJobObject", handle)

    def OpenProcess(self, access, inherit, pid):
        self.pid = pid
        self.calls.append(("OpenProcess", pid))
        return 0 if self.fail == "OpenProcess" else 22

    def AssignProcessToJobObject(self, job, process):
        return self.record("AssignProcessToJobObject", job, process)

    def TerminateJobObject(self, job, code):
        return self.record("TerminateJobObject", job)

    def CloseHandle(self, handle):
        return self.record("CloseHandle", handle)

    def CreateToolhelp32Snapshot(self, flags, pid):
        self.calls.append(("CreateToolhelp32Snapshot",))
        return 33

    def Thread32First(self, snapshot, entry):
        entry._obj.th32OwnerProcessID = self.pid
        entry._obj.th32ThreadID = 77
        return True

    def Thread32Next(self, snapshot, entry):
        return False

    def OpenThread(self, access, inherit, thread_id):
        self.calls.append(("OpenThread", thread_id))
        return 44

    def ResumeThread(self, thread):
        self.calls.append(("ResumeThread", thread))
        return 1


class FakeProcess:
    pid = 4321

    def __init__(self, wait_error: BaseException | None = None):
        self.waited: list[float | None] = []
        self.killed = False
        self.wait_error = wait_error

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.waited.append(timeout)
        if self.wait_error is not None and timeout is not None:
            raise self.wait_error


@pytest.fixture
def kernel(monkeypatch):
    fake = FakeKernel32()
    monkeypatch.setattr(windows, "kernel32", lambda: fake)
    monkeypatch.setattr(windows, "last_error", lambda what: OSError(what))
    return fake


def names(fake: FakeKernel32) -> list[str]:
    return [call[0] for call in fake.calls]


def test_the_module_imports_on_every_system():
    assert windows.WindowsHooks is WindowsHooks
    assert isinstance(WindowsHooks(), LocalServerHooks)


def test_the_device_check_raises_off_windows(monkeypatch):
    monkeypatch.setattr(windows.platform, "system", lambda: "Darwin")
    with pytest.raises(LocalServerError, match="Windows"):
        WindowsHooks(cuda=lambda: "cuda:0").device()


def test_the_device_is_the_cuda_card_on_windows(monkeypatch):
    monkeypatch.setattr(windows.platform, "system", lambda: "Windows")
    assert WindowsHooks(cuda=lambda: "cuda:0").device() == "cuda:0"


def test_the_device_check_raises_the_reason_the_card_is_missing(monkeypatch):
    monkeypatch.setattr(windows.platform, "system", lambda: "Windows")

    def missing() -> str:
        raise LocalServerError("nvidia-smi was not found")

    with pytest.raises(LocalServerError, match="nvidia-smi was not found"):
        WindowsHooks(cuda=missing).device()


def test_the_job_ends_its_processes_when_its_last_handle_closes(kernel):
    KillOnCloseJob()
    assert kernel.flags == windows.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE


def test_a_job_that_cannot_be_limited_is_closed_and_raises(monkeypatch):
    fake = FakeKernel32(fail="SetInformationJobObject")
    monkeypatch.setattr(windows, "kernel32", lambda: fake)
    monkeypatch.setattr(windows, "last_error", lambda what: OSError(what))
    with pytest.raises(OSError, match="SetInformationJobObject"):
        KillOnCloseJob()
    assert ("CloseHandle", 11) in fake.calls


def test_a_process_joins_the_job_before_it_runs(kernel, monkeypatch):
    process = FakeProcess()
    started: dict = {}

    def popen(command, **options):
        started.update(options)
        kernel.pid = process.pid
        return process

    monkeypatch.setattr(windows.subprocess, "Popen", popen)
    job = KillOnCloseJob()
    assert job.popen(["server"], creationflags=0x200) is process
    assert started["creationflags"] == 0x200 | windows.CREATE_SUSPENDED
    order = names(kernel)
    assert order.index("AssignProcessToJobObject") < order.index("ResumeThread")


def test_a_process_that_cannot_join_the_job_is_killed_not_left_running(monkeypatch):
    fake = FakeKernel32(fail="AssignProcessToJobObject")
    process = FakeProcess()
    monkeypatch.setattr(windows, "kernel32", lambda: fake)
    monkeypatch.setattr(windows, "last_error", lambda what: OSError(what))
    monkeypatch.setattr(windows.subprocess, "Popen", lambda command, **options: process)
    job = KillOnCloseJob()
    with pytest.raises(OSError, match="AssignProcessToJobObject"):
        job.popen(["server"])
    assert process.killed
    assert "ResumeThread" not in names(fake)


def test_a_server_that_cannot_start_leaves_no_job_open(kernel, monkeypatch, tmp_path):
    def popen(command, **options):
        raise FileNotFoundError(command[0])

    monkeypatch.setattr(windows.subprocess, "Popen", popen)
    hooks = WindowsHooks()
    with open(tmp_path / "log", "wb") as log, pytest.raises(FileNotFoundError):
        hooks.spawn(["missing"], log)
    assert ("CloseHandle", 11) in kernel.calls
    assert hooks.jobs == {}


def spawned(kernel, monkeypatch, tmp_path, process):
    monkeypatch.setattr(windows.subprocess, "Popen", lambda command, **options: process)
    hooks = WindowsHooks(stop_within_s=3.0)
    with open(tmp_path / "log", "wb") as log:
        assert hooks.spawn(["server"], log) is process
    return hooks


def test_stopping_ends_the_job_waits_for_the_process_and_closes_the_handle(kernel, monkeypatch, tmp_path):
    process = FakeProcess()
    hooks = spawned(kernel, monkeypatch, tmp_path, process)
    hooks.stop(process)
    assert names(kernel)[-2:] == ["TerminateJobObject", "CloseHandle"]
    assert process.waited == [3.0]
    assert hooks.jobs == {}


def test_a_process_that_outlives_the_forced_stop_raises_after_the_handle_closes(kernel, monkeypatch, tmp_path):
    process = FakeProcess(wait_error=subprocess.TimeoutExpired("server", 3.0))
    hooks = spawned(kernel, monkeypatch, tmp_path, process)
    with pytest.raises(subprocess.TimeoutExpired):
        hooks.stop(process)
    assert names(kernel)[-1] == "CloseHandle"
    assert hooks.jobs == {}


def test_only_a_server_the_hooks_started_stops(kernel):
    stranger = FakeProcess()
    with pytest.raises(LocalServerError, match=str(stranger.pid)):
        WindowsHooks().stop(stranger)
    assert "TerminateJobObject" not in names(kernel)


SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0
SPAWNER = (
    "import subprocess, sys, time\n"
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    "print(child.pid, flush=True)\n"
    "time.sleep(60)\n"
)
OWNER = (
    "import sys, time\n"
    "from pathlib import Path\n"
    "from dexter_setup.windows import WindowsHooks\n"
    "with open(sys.argv[1], 'wb') as log:\n"
    "    process = WindowsHooks().spawn([sys.executable, '-c', sys.argv[2]], log)\n"
    "print(process.pid, flush=True)\n"
    "time.sleep(60)\n"
)


def ended(pid: int, within_s: float) -> bool:
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not handle:
        return True
    try:
        return kernel32.WaitForSingleObject(handle, round(within_s * 1000)) == WAIT_OBJECT_0
    finally:
        kernel32.CloseHandle(handle)


def started_child(log: Path, within_s: float = 20.0) -> int:
    deadline = time.monotonic() + within_s
    while time.monotonic() < deadline:
        text = log.read_text().strip()
        if text:
            return int(text.splitlines()[0])
        time.sleep(0.05)
    raise AssertionError(f"the server stand-in named no child within {within_s:g} s")


@on_windows
def test_stopping_ends_every_process_the_server_started(tmp_path):
    hooks = WindowsHooks()
    log = tmp_path / "server.log"
    with open(log, "wb") as out:
        process = hooks.spawn([sys.executable, "-c", SPAWNER], out)
    child = started_child(log)
    assert not ended(child, 0)
    hooks.stop(process)
    assert process.poll() is not None
    assert ended(child, 5)


@on_windows
def test_a_server_that_exited_by_itself_stops_cleanly(tmp_path):
    hooks = WindowsHooks()
    with open(tmp_path / "server.log", "wb") as out:
        process = hooks.spawn([sys.executable, "-c", "pass"], out)
    process.wait(20)
    hooks.stop(process)
    assert hooks.jobs == {}


@on_windows
def test_a_command_that_cannot_start_raises_and_tracks_nothing(tmp_path):
    hooks = WindowsHooks()
    with open(tmp_path / "server.log", "wb") as out, pytest.raises(FileNotFoundError):
        hooks.spawn([str(tmp_path / "missing.exe")], out)
    assert hooks.jobs == {}


@on_windows
def test_killing_the_owner_ends_the_server_and_every_process_it_started(tmp_path):
    log = tmp_path / "server.log"
    owner = subprocess.Popen(
        [sys.executable, "-c", OWNER, str(log), SPAWNER], stdout=subprocess.PIPE, text=True
    )
    try:
        server = int(owner.stdout.readline())
        child = started_child(log)
        assert not ended(server, 0)
        assert not ended(child, 0)
    finally:
        owner.kill()
        owner.wait()
        owner.stdout.close()
    assert ended(server, 5)
    assert ended(child, 5)
