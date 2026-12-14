import json
import subprocess
import sys
from collections.abc import Callable, Sequence

from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
from Quartz import CGRequestScreenCaptureAccess

from dexter_client.permissions import Permission
from dexter_mac.config import PROBE_MODULE, PS_TIMEOUT_S, PYOBJC_IMPORT_AND_EXIT_S

PANES = {
    Permission.SCREEN_RECORDING: "Privacy_ScreenCapture",
    Permission.ACCESSIBILITY: "Privacy_Accessibility",
}


def pane_url(permission: Permission) -> str:
    if permission not in PANES:
        raise ValueError(f"{permission.value} is not a macOS permission")
    return f"x-apple.systempreferences:com.apple.preference.security?{PANES[permission]}"


def ask_macos(permission: Permission) -> None:
    if permission is Permission.SCREEN_RECORDING:
        CGRequestScreenCaptureAccess()
    else:
        AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})


class MacPermissions:
    def __init__(
        self,
        probe_command: Sequence[str] = (sys.executable, "-m", PROBE_MODULE),
        ask: Callable[[Permission], None] = ask_macos,
    ) -> None:
        self.probe_command = tuple(probe_command)
        self.ask = ask

    def missing(self) -> list[Permission]:
        try:
            done = subprocess.run(
                self.probe_command,
                capture_output=True,
                text=True,
                timeout=PYOBJC_IMPORT_AND_EXIT_S,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"The permission check did not answer within {PYOBJC_IMPORT_AND_EXIT_S:g} s.") from error
        if done.returncode != 0:
            raise RuntimeError(f"The permission check failed with exit code {done.returncode}: {done.stderr.strip()}")
        granted = json.loads(done.stdout)
        return [permission for permission in PANES if not granted[permission.value]]

    def request(self, permission: Permission) -> None:
        url = pane_url(permission)
        self.ask(permission)
        subprocess.run(["open", url], check=True, timeout=PS_TIMEOUT_S)
