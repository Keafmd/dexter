import json
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ApplicationServices import AXIsProcessTrusted, AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
from Quartz import CGRequestScreenCaptureAccess

from dexter_adapter_mac.config import PROBE_MODULE, PS_TIMEOUT_S, PYOBJC_IMPORT_AND_EXIT_S
from dexter_client.permissions import Permission, PermissionMissing

APP_SUFFIX = ".app"
STALE_TRUST_TEXT = (
    "Accessibility is on, but this process started before it was on and cannot post input yet. "
    "Restart the program that runs it, then open the session again."
)

PANES = {
    Permission.SCREEN_RECORDING: "Privacy_ScreenCapture",
    Permission.ACCESSIBILITY: "Privacy_Accessibility",
}


def pane_url(permission: Permission) -> str:
    if permission not in PANES:
        raise ValueError(f"{permission.value} is not a macOS permission")
    return f"x-apple.systempreferences:com.apple.preference.security?{PANES[permission]}"


@dataclass(frozen=True)
class ProcessInfo:
    parent_pid: int
    command: str


ProcessLookup = Callable[[int], ProcessInfo]


def lookup_process(pid: int) -> ProcessInfo:
    out = subprocess.run(
        ["ps", "-o", "ppid=,command=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=True,
        timeout=PS_TIMEOUT_S,
    ).stdout.strip()
    parent, _, command = out.partition(" ")
    return ProcessInfo(int(parent), command.strip())


def app_name_of(command: str) -> str | None:
    for part in command.split("/"):
        if part.endswith(APP_SUFFIX):
            return part.removesuffix(APP_SUFFIX)
    return None


def find_launcher_app(pid: int, lookup: ProcessLookup = lookup_process) -> str | None:
    while pid > 1:
        info = lookup(pid)
        name = app_name_of(info.command)
        if name is not None:
            return name
        pid = info.parent_pid
    return None


def process_is_trusted() -> bool:
    return bool(AXIsProcessTrusted())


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
        trusted: Callable[[], bool] = process_is_trusted,
    ) -> None:
        self.probe_command = tuple(probe_command)
        self.ask = ask
        self.trusted = trusted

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
        missing = [permission for permission in PANES if not granted[permission.value]]
        if Permission.ACCESSIBILITY not in missing and not self.trusted():
            raise PermissionMissing([Permission.ACCESSIBILITY], STALE_TRUST_TEXT)
        return missing

    def request(self, permission: Permission) -> None:
        url = pane_url(permission)
        self.ask(permission)
        subprocess.run(["open", url], check=True, timeout=PS_TIMEOUT_S)
