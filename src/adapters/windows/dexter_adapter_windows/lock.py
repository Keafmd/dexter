import errno
import msvcrt
import os
import threading
from datetime import UTC, datetime
from pathlib import Path

from dexter_adapter_windows.config import HOLDER_READ_BYTES, HOLDER_SEPARATOR, LOCK_BYTE_OFFSET, LOCK_FILE_NAME
from dexter_client.adapter import Holder, ScreenBusy

BUSY_ERRNOS = frozenset({errno.EACCES, errno.EDEADLOCK})


def read_holder(fd: int) -> Holder | None:
    os.lseek(fd, 0, os.SEEK_SET)
    text = os.read(fd, HOLDER_READ_BYTES).decode(errors="replace").strip()
    pid, _, started_at = text.partition(HOLDER_SEPARATOR)
    if not pid.isdigit() or not started_at:
        return None
    return Holder(int(pid), started_at)


def try_lock(fd: int) -> bool:
    os.lseek(fd, LOCK_BYTE_OFFSET, os.SEEK_SET)
    try:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    except OSError as error:
        if error.errno in BUSY_ERRNOS:
            return False
        raise
    return True


def unlock(fd: int) -> None:
    os.lseek(fd, LOCK_BYTE_OFFSET, os.SEEK_SET)
    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)


class WindowsScreenLock:
    def __init__(self, directory: Path | str) -> None:
        self.path = Path(directory) / LOCK_FILE_NAME
        self.fd: int | None = None
        self.guard = threading.Lock()

    def acquire(self) -> None:
        if self.fd is not None:
            raise RuntimeError("this process already holds the screen lock")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_BINARY, 0o600)
        try:
            locked = try_lock(fd)
        except OSError as error:
            os.close(fd)
            raise OSError(error.errno, f"cannot take the screen lock at {self.path}: {error.strerror}") from error
        except BaseException:
            os.close(fd)
            raise
        if not locked:
            holder = read_holder(fd)
            os.close(fd)
            raise ScreenBusy(holder)
        self.fd = fd
        self.write_holder(fd)

    def write_holder(self, fd: int) -> None:
        started_at = datetime.now(UTC).isoformat(timespec="seconds")
        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, f"{os.getpid()}{HOLDER_SEPARATOR}{started_at}".encode())

    def release(self) -> None:
        with self.guard:
            fd, self.fd = self.fd, None
        if fd is not None:
            try:
                os.ftruncate(fd, 0)
                unlock(fd)
            finally:
                os.close(fd)
