import os
import platform
import signal
import subprocess
from typing import BinaryIO

from dexter_setup.local_server import LocalServerError

MLX_DEVICE = "mlx"
MLX_MIN_MACOS = 14
STOP_WITHIN_S = 10.0


def runs_mlx() -> bool:
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        return False
    return int(platform.mac_ver()[0].split(".")[0]) >= MLX_MIN_MACOS


class MacHooks:
    def __init__(self, stop_within_s: float = STOP_WITHIN_S) -> None:
        self.stop_within_s = stop_within_s

    def device(self) -> str:
        if not runs_mlx():
            raise LocalServerError(
                f"Local inference needs a Mac with Apple silicon and macOS {MLX_MIN_MACOS} or newer."
            )
        return MLX_DEVICE

    def spawn(self, command: list[str], log: BinaryIO) -> subprocess.Popen[bytes]:
        return subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    def stop(self, process: subprocess.Popen[bytes]) -> None:
        if process.poll() is not None:
            return
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(self.stop_within_s)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
