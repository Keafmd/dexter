import subprocess
from pathlib import Path
from typing import BinaryIO

from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from dexter_setup.local_server import LocalServerError
from vla_client.session import ProbeOutcome, ProbeResult


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.items:
            raise PasswordDeleteError(username)
        del self.items[(service, username)]


class FakeProcess:
    def __init__(self, pid: int = 4242) -> None:
        self.pid = pid
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def exit(self, code: int) -> None:
        self.returncode = code


class FakeHooks:
    def __init__(self, device: str | None = "fake") -> None:
        self.device_name = device
        self.spawned: list[tuple[list[str], FakeProcess]] = []
        self.stopped: list[FakeProcess] = []
        self.log_was_open: list[bool] = []

    def device(self) -> str:
        if self.device_name is None:
            raise LocalServerError("This computer has no supported device.")
        return self.device_name

    def spawn(self, command: list[str], log: BinaryIO) -> subprocess.Popen[bytes]:
        process = FakeProcess()
        log.write(b"server output\n")
        self.spawned.append((command, process))
        self.log_was_open.append(not log.closed)
        return process

    def stop(self, process: subprocess.Popen[bytes]) -> None:
        assert isinstance(process, FakeProcess)
        self.stopped.append(process)
        process.exit(-15)


class Probes:
    def __init__(self, *answers: ProbeOutcome) -> None:
        self.answers = list(answers)
        self.last = answers[-1]
        self.calls: list[tuple[str, str | None]] = []

    def __call__(self, url: str, key: str | None) -> ProbeResult:
        self.calls.append((url, key))
        outcome = self.answers.pop(0) if self.answers else self.last
        return ProbeResult(outcome, outcome.value)


def log_files(folder: Path) -> list[Path]:
    return sorted(folder.glob("dexter-server-*.log"))
