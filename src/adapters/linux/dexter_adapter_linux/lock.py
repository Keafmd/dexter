import os
from pathlib import Path

from dexter_client.file_lock import FileScreenLock

RUNTIME_DIR_VARIABLE = "XDG_RUNTIME_DIR"
LOCK_DIRECTORY = "dexter"


def lock_directory() -> Path:
    runtime_dir = os.environ.get(RUNTIME_DIR_VARIABLE)
    if not runtime_dir:
        raise RuntimeError(f"{RUNTIME_DIR_VARIABLE} is not set, so the screen lock has no place to live")
    return Path(runtime_dir) / LOCK_DIRECTORY


def screen_lock() -> FileScreenLock:
    return FileScreenLock(lock_directory())
