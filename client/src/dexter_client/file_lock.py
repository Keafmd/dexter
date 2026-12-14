import fcntl
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from dexter_client.platform import Holder, ScreenBusy

LOCK_FILE_NAME = "screen.lock"
HOLDER_SEPARATOR = " "
HOLDER_READ_BYTES = 256


def read_holder(fd: int) -> Holder | None:
    text = os.pread(fd, HOLDER_READ_BYTES, 0).decode(errors="replace").strip()
    pid, _, started_at = text.partition(HOLDER_SEPARATOR)
    if not pid.isdigit() or not started_at:
        return None
    return Holder(int(pid), started_at)


class FileScreenLock:

    def __init__(self, directory: Path | str) -> None:
        self.path = Path(directory) / LOCK_FILE_NAME
        self.fd: int | None = None
        self.guard = threading.Lock()

    def acquire(self) -> None:
        if self.fd is not None:
            raise RuntimeError("this process already holds the screen lock")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            holder = read_holder(fd)
            os.close(fd)
            raise ScreenBusy(holder) from None
        except BaseException:
            os.close(fd)
            raise
        self.fd = fd
        self.write_holder(fd)

    def write_holder(self, fd: int) -> None:
        started_at = datetime.now(UTC).isoformat(timespec="seconds")
        os.ftruncate(fd, 0)
        os.pwrite(fd, f"{os.getpid()}{HOLDER_SEPARATOR}{started_at}".encode(), 0)

    def release(self) -> None:
        with self.guard:
            fd, self.fd = self.fd, None
        if fd is not None:
            os.ftruncate(fd, 0)
            os.close(fd)
