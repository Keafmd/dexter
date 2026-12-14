from dexter_client.file_lock import FileScreenLock


def hold(directory: str, ready, release) -> None:
    lock = FileScreenLock(directory)
    lock.acquire()
    ready.set()
    release.wait(10)
    lock.release()
