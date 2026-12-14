import importlib.util
import json
import sys
from pathlib import Path

import dexter_adapter_mac
import dexter_client
from dexter_adapter_mac import MacAdapter
from dexter_adapter_mac.desktop import MacDesktop
from dexter_adapter_mac.permissions import MacPermissions
from dexter_client import PermissionMissing, Pointer, ServerAddress, connect

spec = importlib.util.spec_from_file_location("fake_server", sys.argv[1])
fakes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fakes)

PREFIX = Path(sys.prefix).resolve()
for module in (dexter_client, dexter_adapter_mac):
    assert Path(module.__file__).resolve().is_relative_to(PREFIX), module.__file__


def say(answer: dict) -> None:
    sys.stdout.write(json.dumps(answer) + "\n")


class RecordingDesktop(MacDesktop):
    def __init__(self) -> None:
        super().__init__()
        self.applied = []

    def apply(self, command) -> None:
        self.applied.append(command)

    def release_all(self) -> None:
        pass


class QuietWatch:
    def stop(self) -> None:
        pass


class RecordingMac(MacAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.mac_desktop = RecordingDesktop()

    def watch_mouse(self, callback, on_failure) -> QuietWatch:
        return QuietWatch()


def release_once_per_instruction():
    state = {"armed": False}

    def on_message(conn, message) -> None:
        if isinstance(message, fakes.InstructionMessage):
            state["armed"] = True
        if isinstance(message, fakes.ObsMessage) and message.jpeg is not None and state["armed"]:
            state["armed"] = False
            rows = [[0.5, 0.5, 0.0, 0.0, 0.0]] * 2 + [[0.5, 0.5, 1.0, 0.0, 0.0]] * 2 + [[0.5, 0.5, 0.0, 0.0, 0.0]] * 4
            conn.send(
                fakes.ActionsMessage(
                    message.session_id,
                    tuple(tuple(row) for row in rows),
                    message.frame_id + 2,
                    message.frame_id,
                    5.0,
                    fakes.StepStatus.NONE,
                )
            )

    return on_message


def main() -> None:
    try:
        missing = MacPermissions().missing()
    except (PermissionMissing, RuntimeError) as error:
        say({"skipped": f"the permission check failed: {error}"})
        return
    if missing:
        say({"skipped": f"missing: {[permission.value for permission in missing]}"})
        return
    answer = {"package": dexter_client.__file__}
    with fakes.FakeSessionServer(on_message=release_once_per_instruction()) as server:
        address = ServerAddress(server.url, None)
        adapter = RecordingMac()
        with connect(adapter, address) as session:
            windows = session.windows()
            if not windows:
                say({"skipped": "no visible window to target"})
                return
            window_id = windows[0].id
            result = session.pointer("Move the slider to 100%", window_id)
            answer["gesture"] = result.how.value
        before = len(adapter.mac_desktop.applied)
        with connect(adapter, address) as session:
            batch = session.submit(
                [
                    Pointer("Click Save", window_id),
                    Pointer("Click Confirm", window_id),
                ]
            )
            outcome = batch.wait()
        answer["batch"] = outcome.status.value
        answer["batch_pointers"] = [step.value.how.value for step in outcome.results]
        answer["recorded_input"] = [before, len(adapter.mac_desktop.applied)]
    say(answer)


main()
