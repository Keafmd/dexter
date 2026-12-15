import ctypes
import threading
import time
from collections.abc import Callable
from ctypes import wintypes

from dexter_adapter_windows import win32
from dexter_adapter_windows.config import INJECTED_MARKER, START_TIMEOUT_S, STOP_JOIN_S


def from_user(extra_info: int) -> bool:
    return extra_info != INJECTED_MARKER


class WindowsUserMouse:
    def __init__(self, on_user_mouse: Callable[[float], None], on_failure: Callable[[Exception], None]) -> None:
        self.on_user_mouse = on_user_mouse
        self.on_failure = on_failure
        self.failed = False
        self.ready = threading.Event()
        self.lock = threading.Lock()
        self.hook: int | None = None
        self.error: str | None = None
        self.thread_id: int | None = None
        self.stopped = False
        self.callback = win32.HOOKPROC(self.seen)
        self.thread = threading.Thread(target=self.run, name="user-mouse", daemon=True)

    def start(self) -> None:
        self.thread.start()
        if not self.ready.wait(START_TIMEOUT_S):
            raise RuntimeError(f"the mouse watch did not start within {START_TIMEOUT_S:g} s")
        if self.hook is None:
            raise RuntimeError(
                f"Windows refused the mouse hook that tells the user's mouse from the model's: {self.error}"
            )

    def run(self) -> None:
        message = wintypes.MSG()
        win32.user32.PeekMessageW(ctypes.byref(message), None, 0, 0, win32.PM_NOREMOVE)
        hook = win32.user32.SetWindowsHookExW(
            win32.WH_MOUSE_LL, self.callback, win32.kernel32.GetModuleHandleW(None), 0
        )
        with self.lock:
            self.thread_id = win32.kernel32.GetCurrentThreadId()
            self.hook = hook or None
            self.error = None if hook else str(win32.last_error("SetWindowsHookExW"))
        self.ready.set()
        if not hook:
            return
        try:
            self.pump(message)
        except Exception as error:  # noqa: BLE001
            self.fail(error)
        finally:
            win32.user32.UnhookWindowsHookEx(hook)

    def pump(self, message: wintypes.MSG) -> None:
        with self.lock:
            stopped = self.stopped
        while not stopped:
            result = win32.user32.GetMessageW(ctypes.byref(message), None, 0, 0)
            if result == -1:
                raise win32.last_error("GetMessageW")
            if result == 0:
                break
        self.fail(RuntimeError("the Windows message loop of the mouse hook ended"))

    def fail(self, error: Exception) -> None:
        with self.lock:
            if self.stopped or self.failed:
                return
            self.failed = True
        self.on_failure(error)

    def seen(self, code: int, kind: int, data: int) -> int:
        try:
            if code == win32.HC_ACTION:
                event = ctypes.cast(data, ctypes.POINTER(win32.MSLLHOOKSTRUCT)).contents
                if from_user(event.dwExtraInfo):
                    self.on_user_mouse(time.monotonic())
        except Exception as error:  # noqa: BLE001
            self.fail(error)
        finally:
            result = win32.user32.CallNextHookEx(None, code, kind, data)
        return result

    def stop(self) -> None:
        with self.lock:
            if self.stopped:
                return
            self.stopped = True
            thread_id = self.thread_id
        if thread_id is not None:
            win32.user32.PostThreadMessageW(thread_id, win32.WM_QUIT, 0, 0)
        if self.thread.is_alive():
            self.thread.join(STOP_JOIN_S)
            if self.thread.is_alive():
                raise RuntimeError(f"the mouse watch did not stop within {STOP_JOIN_S:g} s")
