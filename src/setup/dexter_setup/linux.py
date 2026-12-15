import os
import platform
import signal
import subprocess
from collections.abc import Callable
from typing import BinaryIO

from dexter_setup.install import STOP_WITHIN_S, cuda_device
from dexter_setup.local_server import LocalServerError


class LinuxHooks:
    def __init__(self, cuda: Callable[[], str] = cuda_device, stop_within_s: float = STOP_WITHIN_S) -> None:
        self.cuda = cuda
        self.stop_within_s = stop_within_s
        self.processes: dict[int, subprocess.Popen[bytes]] = {}

    def device(self) -> str:
        if platform.system() != "Linux":
            raise LocalServerError("These hooks run the Dexter-1 server on Linux only.")
        return self.cuda()

    def spawn(self, command: list[str], log: BinaryIO) -> subprocess.Popen[bytes]:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.processes[process.pid] = process
        return process

    def stop(self, process: subprocess.Popen[bytes]) -> None:
        if self.processes.get(process.pid) is not process:
            raise LocalServerError(f"Setup did not start process {process.pid}, so it does not stop it.")
        del self.processes[process.pid]
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            process.wait()
            return
        try:
            process.wait(self.stop_within_s)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
