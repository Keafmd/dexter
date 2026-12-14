# Public Python client for Dexter

Status: validating
Branch: public-client-api
Worktree: .worktrees/public-client-api
Goal: Python apps and plugin users can run gestures and batches with local inference on Mac, Windows and Linux under X11 or Wayland.
Mode: hands-off

## Context

A Python app needs to control a window without loading the plugin. A Windows user needs to install the plugin and run Dexter locally without setting up Python or a server by hand.

Useless if: the client works only in the checkout, the plugin bypasses takeover, Windows requires a manual server install, Wayland works only through XWayland or only fake desktops pass.

## Design

### One gesture

An app already knows the window it wants to control. It asks Dexter to move a slider, then checks the value itself.

```python
from dexter_client import connect
from dexter_mac import MacPlatform

with connect(MacPlatform(), address) as session:
    result = session.pointer("Move the slider to 100%", window_id)
```

The call blocks until the gesture ends. The returned `PointerEnd` tells the app how the gesture ended. A mouse release does not prove that the slider reached the requested value.

Dexter sends frames to the configured inference server. The app gets no screenshots or window titles unless it requests them. To keep screen content on the computer, the app must use a local inference server.

### A batch

An app that knows the next steps can submit them together.

```python
from dexter_client import Pointer, connect
from dexter_mac import MacPlatform

with connect(MacPlatform(), address) as session:
    batch = session.submit([
        Pointer("Click Save", window_id),
        Pointer("Click Confirm", window_id),
    ])
    result = batch.wait()
```

The client runs one action at a time. Both examples use the same execution code and takeover rules. A single gesture requires no queue management.

Each batch step has an identifier. The client assigns one unless the caller supplies it. The caller can inspect progress and edit pending steps by identifier.

If a step fails, the client pauses the batch at that step. `batch.wait()` returns the failure and the pending steps. The caller can replace the failed step, remove it or cancel the batch. The batch never retries a failed step on its own.

### Package boundaries

| Package | Owns |
| --- | --- |
| `dexter_client` | Server discovery, credential checks, connection retries, sessions, permissions, actions, batches, takeover and frames |
| `dexter_mac` | Mac capture, input, permissions, user movement detection and screen lock |
| `dexter_windows` | Windows capture, input, user movement detection and screen lock |
| `dexter_linux` | Separate X11 and Wayland implementations with a shared Linux screen lock |
| `dexter_setup` | Saved settings, credential storage, local server installation, startup and shutdown |
| `dexter_mcp` | Tool definitions, argument translation, forms, replies and the waitlist |
| `interfaces` | Server protocol, `ThinSession`, `Desktop` and `FrameSource` |

A Python app installs the client and its platform package. They bring in `interfaces` as a dependency. Setup and the plugin are optional.

The app selects a platform and passes it to the client. The client defines the `Platform` contract. It never imports a platform implementation, setup or the plugin. It never checks `sys.platform`.

Mac, Windows and Linux ship in this task. Python callers pass `X11Platform()` or `WaylandPlatform()` from `dexter_linux`. Both use the same session, batches and takeover rules.

On X11 an app can target a window by its system identifier. On Wayland the user selects a display on first use. Dexter restores that choice when the desktop allows it. The app passes a rectangle within that display or uses `session.displays()[0]` for the whole display. The plugin offers the same choices.

A Windows user installs Dexter from the plugin marketplace, restarts the host and selects local inference in setup. The setup package installs the server and model for that user. A remote server remains an option.

### First use and repeat use

Open the playground once per plugin installation. On later launches, start quietly. Keep the existing waitlist offer on close.

Show setup on the first action that needs configuration. Reuse saved settings, credentials and installed files across sessions and upgrades. A temporary connection failure leaves those settings intact. If a key expires, ask for that key alone. Changing servers remains available through `setup`.

Start the local server only when needed. Report progress during a download, server startup or a wait for a worker. Allow cancellation without discarding verified downloads. Never hold the screen lock during installation.

### Inside the client

| Component | Responsibility |
| --- | --- |
| `DexterSession` | Own the screen lock, permission lifetime, movement detection and connection. |
| Actions | Execute pointer instructions, direct mouse input, scrolling and keyboard input. |
| `Player` | Run actions in order, apply queue edits and pause on failure. |
| Takeover | Detect sustained user mouse movement and end the session. |
| Events | Report session changes, step progress, results and errors as data. |

`DexterSession` is the only public route to input. It prevents a direct action from running alongside a batch. Callers never need to construct a `Player` or manage a `ThinSession`.

#### Opening a session

Both entry points take a platform and a server address. The caller can set the readiness timeout and takeover duration explicitly. The client reads no saved settings or environment variables.

- `open_session()` returns a session while the server connection is opening.
- `connect()` calls `open_session()` and waits for readiness.

Both acquire the screen lock before requesting access. The client verifies access and starts `watch_mouse` before opening `ThinSession`. A second session on the same screen fails with `ScreenBusy` across processes.

A caller can submit a batch while the connection opens. Execution starts when the server is ready. If opening fails, the client reports which steps never ran and releases acquired resources in reverse order. A readiness timeout in `connect()` also closes the session.

#### Public operations

| Purpose | Operations |
| --- | --- |
| Run one instruction | `pointer(instruction, view)` with optional timeout and end rule |
| Send direct input | `move()`, `click()`, `drag()`, `scroll()`, `type_text()`, `press_keys()` |
| Manage a batch | Submit steps, edit the queue, inspect progress, wait for results and cancel |
| Inspect the screen | `displays()`, `windows()`, `frame(view)` |
| Manage the session | `state()`, `keepalive()`, `stop()`, `close()` |

A view is a window identifier or a screen rectangle. On Mac, the identifier is the system window number. The app can obtain it from `windows()` or supply its own.

Session errors include `PermissionMissing`, `ScreenBusy`, `SessionBusy`, `KeyRefused`, `NotReady`, `SessionEnded` and `UserTookControl`. Callers can handle each error without parsing text.

#### Stopping input

| Trigger | Active action | Pending steps | Session |
| --- | --- | --- | --- |
| `stop()` | Cancel | Discard | Stays open |
| User takeover | Cancel | Discard | Ends with `UserTookControl` |
| `close()` or context exit | Cancel | Discard | Closes |

The client monitors user mouse movement during a single action and across an active batch, including gaps between steps. Continuous movement for `takeover_s` triggers takeover.

Cancellation interrupts direct input as well as model predictions. A cancelled drag releases the mouse button at its last position. The client releases any held keys and waits for input to stop before releasing the screen lock. A new session can then open normally.

### Platform contract

Each platform declares its name for the server handshake and provides five operations.

| Operation | Purpose |
| --- | --- |
| `desktop()` | Read screen geometry and send all input. |
| `capture()` | Supply a frame source. |
| `watch_mouse(callback)` | Report user mouse movement separately from Dexter input. |
| `screen_lock()` | Give one process exclusive control of the screen. |
| `permissions()` | Provide the native permission checks and requests for one session. |

Extend `Desktop` to support click counts and interruptible drags. Fold `MacMouse` into `MacDesktop` and remove `RawMouse`. Move `MacDesktop` and `SckFrameSource` from `vla_client.mac` into `dexter_mac`. Remove the `mac` extra from `interfaces`.

### Permissions

The client owns the permission flow. Each platform implements the same interface.

```python
class Permissions(Protocol):
    def missing(self) -> list[Permission]: ...
    def request(self, permission: Permission) -> None: ...
```

The platform restores existing grants before the client calls `missing()`. Request only missing access. Recheck after each native response because one grant can cover several permissions.

A successful native prompt completes the step. Never ask the user to confirm the same grant in a plugin form. For a manual settings change, show the required action once through the optional `prompt(permission)` callback. Check the actual permission again on return.

On denial or unresolved access, raise `PermissionMissing` with the missing permission and recovery steps. Without a callback, return that error when a manual step remains. Do not repeat a denied prompt automatically.

The platform owns native access for the session. The client closes the platform’s permission context on failed opening and normal exit. If access is revoked, stop execution, discard queued actions and report `PermissionMissing` before releasing the screen lock.

| Platform | Native behavior |
| --- | --- |
| Mac | Check screen recording and accessibility for the calling app. Open System Settings only for missing grants. |
| Windows | Report blocked operations when Windows denies access. |
| X11 | Check display access and required extensions. Report unavailable extensions as missing prerequisites. |
| Wayland | Restore sharing and control together. Close the live stream on exit and retain any grant the desktop allows. |

### Frontend boundary

A Python app can configure a server, run actions and close a session without importing `dexter_mcp`. The plugin defines the tools, translates arguments, presents forms and formats replies. The launcher installs and starts the plugin.

| Tool | Plugin | Public package behavior |
| --- | --- | --- |
| `act` | Translate the request and format the returned events and images. | The client opens or reuses the session, validates actions, edits the batch and waits for events. |
| `setup` | Display the available choices and return the answers. | The client discovers servers, validates credentials and handles connection retries. Setup saves the chosen settings. |
| `close` | Format the result and decide whether to offer the waitlist. | The client stops input, releases resources and returns the session result. |

The plugin requests displays and windows for the opening reply. It requests frames with the agent’s image limits. The client returns the resized image with its screen rectangle and pixel dimensions. The plugin keeps the last frame it sent and passes it back for actions that use image coordinates. The client checks bounds and converts points using that frame.

The plugin owns the waitlist form, eligibility rules, local counter and submission. Only the plugin reads or writes `usage.json`. The client and setup never contact the waitlist.

## Plan

Use Kevin Gosse’s [windows-port branch](https://github.com/kevingosse/dexter/tree/bd708d3131f19b56e979705e7b1dbe1d91ad8a98) to check the platform contract before moving the Mac code. Verify the Windows client against a running server before testing the complete local installation.

Start from upstream `main` at `959f53a` or later. Source ranges refer to `959f53a`. Kevin’s branch references use `bd708d3`. Paths name files where they are at `959f53a`. After phase 1, files under `client_mac/src/dexter_client/` live under `client/src/dexter_client/legacy/` and their tests under `client/tests/legacy/`. Later phases copy code out of `legacy` and change only its import lines, so the plugin keeps working until phase 5 deletes `legacy`. Write the failing tests first in each phase. Commit each phase separately.

### 1. Define the platform contract

- Add `client/src/dexter_client/platform.py` with the five operations above and a handshake name.
- Define `Permission`, `PermissionMissing` and `Permissions` in `client/src/dexter_client/permissions.py`.
- Make `Platform.permissions()` return a context manager for one session’s `Permissions` implementation.
- Extend `Desktop` in `interfaces/src/vla_client/screen.py:150-164` with direct input and cancellation.
- Pass the same cancellation signal through keyboard and scroll calls in `interfaces/src/vla_client/session.py:1681-1691`.
- Move only `ButtonName` and `drag_path` from `client_mac/src/dexter_client/mouse.py:1-45` into the client.
- Move `ServerAddress` from `client_mac/src/dexter_client/setup.py` into `client/src/dexter_client/address.py`.
- Move the existing `dexter-client` distribution to `client/`, with its modules under `legacy/`. Until phase 5, `client/pyproject.toml` keeps the Mac dependencies that `legacy` needs, marked for macOS only.
- Move the flock lock from `client_mac/src/dexter_client/session.py:66-108` into `client/src/dexter_client/file_lock.py`. The Mac and Linux platforms import it with their own lock path. The client core never imports it.
- Add `client_linux/src/dexter_linux/lock.py` with the Linux lock path from phase 8.
- Add the `WINDOWS` protocol name from phase 6.

Create the packages before any lane starts, so lanes never edit shared workspace files.

- Create `client_mac` for `dexter_mac`, `client_windows`, `client_linux` and `setup`. Each gets a `pyproject.toml`, `src/<package>/__init__.py` and `tests/`.
- List every dependency the later phases name in each package's `pyproject.toml`. Declare the hatch build hook `client_linux/hatch_build.py` that phase 8 writes.
- Make `dexter_linux/__init__.py` export `X11Platform` and `WaylandPlatform` through a module `__getattr__`, so importing the package loads neither backend.
- Register all packages in `pyproject.toml:7-86` as workspace members, dev dependencies, test paths, import paths, first-party names and import-linter root packages. Replace `dexter-interfaces[mac]` in the dev group with `dexter-mac`.
- Add the package boundary contracts: the client imports no platform, setup or plugin package. Platforms import neither setup nor the plugin. Setup never imports the plugin. Exempt `dexter_client.legacy` until phase 5.
- Skip Windows and Linux tests on other systems, so the macOS CI job stays green.
- Regenerate `uv.lock` once.

Use these signatures for the new desktop operations. All platforms must check cancellation between input events and release held input on failure.

```python
def move(self, to: ScreenPoint, stopped: Event) -> None: ...
def click(self, at: ScreenPoint, button: ButtonName, count: int, stopped: Event) -> None: ...
def drag(self, start: ScreenPoint, end: ScreenPoint, stopped: Event) -> None: ...
```

Check the contract with a fake desktop in `client/tests/test_platform.py`. Cover click counts, cancellation after button down and failure halfway through typing. Use Kevin’s mixed display scaling and mouse event tests to check which details must stay inside the platform.

### 2. Extract the Mac implementation and optional setup

Register the Mac and setup packages in the workspace. Keep one distribution per package. Update imports in the same commit as each move.

| Source | Destination and change |
| --- | --- |
| `interfaces/src/vla_client/mac/__init__.py:1-515` and `capture.py:1-264` | Move `MacDesktop`, `SckFrameSource` and the capture child into `client_mac/src/dexter_mac/`. |
| `interfaces/src/vla_client/config.py:43` | Move the child module path with the capture code and update the child imports. |
| `client_mac/src/dexter_client/mouse.py:46-76` | Fold `MacMouse` into `MacDesktop` and make drag waits interruptible. |
| `client_mac/src/dexter_client/session.py:66-108,149-228,360-388` and `permissions.py:1-139` | Build `MacPlatform` from the lock, movement detection, permission checks and desktop factories. |
| `client_mac/src/dexter_client/setup.py:47-244` and `config.py:1-118` | Keep `ServerAddress` in the client. Move saved settings, credential storage and local server startup to `setup/src/dexter_setup/`. Move `Usage` and agent text to the plugin. |

Move configuration loading from `mcp/src/dexter_mcp/__main__.py:41-84` into `setup/src/dexter_setup/flow.py`. Preserve the precedence of explicit environment settings over saved settings. Return structured choices and validation errors. Keep the existing configuration when the user cancels.

Move local server ownership from `mcp/src/dexter_mcp/server.py:120-179` into `setup/src/dexter_setup/local_server.py`. Adapt Kevin’s `LocalServer` from `client_mac/src/dexter_client/setup.py:155-298` there. Define a `LocalServerHooks` protocol for the device check, server command and process ownership. Implement the Mac hooks in `mac.py`. Phase 9 implements the Windows and Linux hooks. Start the server on demand. Stop only a server that setup started.

Add a Wayland restore token store to `setup/src/dexter_setup/tokens.py`. It implements `RestoreTokenStore` from phase 8 on the per-user credential store, without importing `dexter_linux`.

Keep the existing Mac lock path across installations. The platform must resolve it without importing setup. Move the capture tests and `interfaces/tests/fake_capture_child.py` with the child. Test a real child launch and restart from the installed package.

Remove the `mac` extra from `interfaces/pyproject.toml:19-28`. Phase 1 already lists these dependencies in `client_mac/pyproject.toml`. Update the manifest list in `mcp/tests/test_install.py:16`.

### 3. Give the session exclusive control of input

Extract the session logic from `SessionHost` and `LiveBackend` in `client_mac/src/dexter_client/session.py:231-388` into `DexterSession` in `client/src/dexter_client/session.py`. Reuse the asynchronous opening in `ThinSession.open` at `interfaces/src/vla_client/session.py:1334-1347`. Export both entry points from `dexter_client/__init__.py`.

```python
def open_session(platform: Platform, address: ServerAddress, *, prompt: Callable[[Permission], bool] | None = None, takeover_s: float = DEFAULT_TAKEOVER_S) -> DexterSession: ...
def connect(platform: Platform, address: ServerAddress, *, prompt: Callable[[Permission], bool] | None = None, takeover_s: float = DEFAULT_TAKEOVER_S, ready_within_s: float = DEFAULT_READY_WITHIN_S) -> DexterSession: ...
```

Use the existing one second takeover threshold. Default `ready_within_s` to `QUEUE_WAIT_S` from `interfaces/src/vla_client/config.py:26`. This gives the hosted worker queue its existing 15 minute allowance. Keep local server startup separate from session readiness. Test a shorter caller deadline with a fake clock.

Expose server discovery and credential checks from `dexter_client`. Reuse `probe_server` from `interfaces/src/vla_client/session.py:328`. Move the connection decisions from `mcp/src/dexter_mcp/setup.py:165-267` into the client. Return a structured refusal when a key fails. Request a replacement through the caller before trying again.

Move session reuse, opening state checks and activity keepalives from `mcp/src/dexter_mcp/tools.py:280-314` into the public client. Serialize concurrent opens so two callers cannot create competing sessions. Return the final state, close reason and completed pointer count on close. Do not send periodic keepalives while idle. The hosted service ends a session after 300 seconds without activity by default. State that limit in the client section of `README.md`, so a planner that thinks longer calls `keepalive()`. Surface server disconnects through session state. Preserve the single reconnect attempt in `ThinSession.require_replay` only before any input was sent.

Move the check, request and recheck logic from `mcp/src/dexter_mcp/setup.py:78-113` into `client/src/dexter_client/permissions.py`. Call it once during session opening. Route permission loss through the same cancellation and cleanup path as takeover. Preserve the reason for cancellation.

Move takeover detection from `player.py:461-476` into the session. The callback from `watch_mouse` reports movement. The session signals cancellation. Release held input, stop watching, close session access and unlock the screen in that order.

Extend `client_mac/tests/test_host.py:1-328` in `client/tests/test_session.py`. Inject failures at each opening step. Cover timeout racing with readiness, refused credentials, repeated close, disconnect during input and reopening after takeover. Check the release order and the reported error.

### 4. Share execution and expose batches

Split `client_mac/src/dexter_client/player.py:138-589` into `actions.py`, `player.py` and `events.py` under `client/src/dexter_client/`. Keep the existing queue merge rules. Move all text formatting out of the action methods.

```python
def pointer(self, instruction: str, view: View, *, timeout_s: float = DEFAULT_POINTER_TIMEOUT_S, end: EndRule = EndRule.RELEASE) -> PointerEnd: ...
def submit(self, actions: Sequence[Action]) -> Batch: ...
def edit(self, change: Change, *, stop: bool = False) -> EditResult: ...
def wait(self) -> BatchResult: ...
def report(self, wait_s: float) -> Report: ...
```

Move `FramePlace.point` and image fitting from `client_mac/src/dexter_client/player.py:45-117` into `client/src/dexter_client/frame.py`. Expose `session.frame(view, *, limits=None)` and `frame.point(x, y)`. Keep agent-specific image limits in the plugin. Reject points outside the frame and frames from a previous session.

Define action defaults, allowed ranges and validation in `dexter_client/actions.py`. Use those definitions in the tool schemas at `mcp/src/dexter_mcp/tools.py:66-180`. Validate the whole request before changing the queue or sending input.

Keep the current 15 second pointer timeout. Reject a second submission or direct input during a running or paused batch with `SessionBusy`. The session owns `pointer`, `submit` and `report`. The batch owns `edit` and `wait`. Apply stop and replacement steps in one queue edit. Include the active step, pending identifiers, held step and new events in each report. A report never captures a screenshot.

Move `client_mac/tests/test_player.py:1-346` to `client/tests/test_player.py`. Compare the input trace for one gesture with the same gesture in a batch. Test edits during opening, duplicate identifiers, failure followed by replacement, takeover between steps and concurrent direct input. Verify that every waiting caller receives a result when execution ends.

### 5. Rebuild the plugin and verify the Mac client

Keep the waitlist in `mcp/src/dexter_mcp/waitlist.py`. Combine `Usage` from `client_mac/src/dexter_client/setup.py:104-135` with the existing form and submission logic in `mcp/src/dexter_mcp/setup.py:112-159`. Preserve the offer rules in `mcp/src/dexter_mcp/server.py:138-225`. Count each session once across close, reconfiguration and shutdown. Send only the form fields after the user opts in.

Replace `PermissionGuide.run` and `wait_for` with a form callback. Remove the separate permission check from `mcp/src/dexter_mcp/server.py:107-134`. The plugin passes the callback to `open_session`. Keep app detection and System Settings in `dexter_mac`.

- Select `MacPlatform` in `mcp/src/dexter_mcp/__main__.py:41-84` and pass explicit settings from setup.
- Remove `SessionHost` and `LiveBackend` and replace direct access to the player in `mcp/src/dexter_mcp/tools.py:273-314` with session and batch calls.
- Replace frame calculations in the tool handlers with calls to the public frame methods.
- Update `mcp/src/dexter_mcp/server.py:1-299` and `setup.py:1-267` to use the extracted setup package.
- Keep the existing opening reply, queue reports, close counts and setup behavior in `mcp/tests/test_tools.py:1-405` and `mcp/tests/test_setup.py`.

Delete `client/src/dexter_client/legacy/` and `client/tests/legacy/`. Remove the Mac dependencies from `client/pyproject.toml` and the `legacy` exemption from the import-linter contracts.

Add `mcp/src/dexter_mcp/platforms.py`. It selects `MacPlatform`, `WindowsPlatform` or a Linux backend by the rules in phase 8, and imports each platform only when selected. List the Windows and Linux packages in `mcp/pyproject.toml` with system markers. Carry the Windows tool wording from Kevin’s branch into the plugin. Pass the setup token store to `WaylandPlatform` and add the change-display action to the setup form.

Run `uv run pytest`, `uv run lint-imports` and the server tests from `server/`. Run the installation tests explicitly with `uv run pytest -m integration`. Add a separate clean install of just the client and Mac package in `mcp/tests/test_install.py`. Run both examples outside the checkout and document the verified install command in `README.md`.

Complete the Mac checks above before release. A passing plugin suite alone cannot prove that a Python app can install the client, interrupt input or use it without setup.

### 6. Prepare the server for Windows

Add `WINDOWS = "windows"` to the protocol enum in `interfaces/src/vla_protocol/messages.py:55-58`. The parser at line 119 rejects unknown names. Test all three platform names and rejection of an unknown name in `interfaces/tests/test_protocol.py`.

Verify a Windows handshake against the updated server before releasing the Windows client. Older servers need the updated protocol package. Keep the existing Mac and Linux wire values unchanged.

### 7. Port Kevin’s Windows client

Create `client_windows/src/dexter_windows/` and expose `WindowsPlatform`. Reuse the following parts of Kevin’s branch and retain his authorship in the port history.

| Branch source | Destination and change |
| --- | --- |
| `interfaces/src/vla_client/windows/__init__.py:57-211,285-387` | Keep monitor scaling, window handles and coordinate conversion in `desktop.py`. Check display scaling before sending input. |
| `interfaces/src/vla_client/windows/__init__.py:213-284,388-428` and `client_mac/src/dexter_client/windows.py:24-50` | Fold `WindowsMouse` into `WindowsDesktop`. Preserve atomic double clicks and interruptible drags. |
| `interfaces/src/vla_client/windows/__init__.py:429-546` | Move `WgcStream` and `WgcFrameSource` into `capture.py`. Use the same display geometry for capture and input. |
| `interfaces/src/vla_client/windows/keyboard.py:1-137` and `win32.py:1-248` | Keep native input and Unicode handling inside the Windows package. Bring the key resolver from `interfaces/src/vla_client/keyboard.py:1-20` with it. |
| `client_mac/src/dexter_client/windows.py:51-125` | Move `WindowsUserMouse` into `watch.py`. Preserve the marker that excludes Dexter’s own input from takeover. |
| `client_mac/src/dexter_client/session.py:95-176` | Extract the Windows byte lock into `lock.py`. Keep owner details readable during contention. Report unexpected lock errors separately. |

Replace the branch’s `DesktopKit` and platform switches with `WindowsPlatform`. Keep Windows permission checks local. Surface capture and input failures even when no permission prompt exists. Put the branch’s Windows dependencies in `client_windows/pyproject.toml`. Phase 5 selects the platform at plugin startup. Run the Windows tests on a Windows runner in `.github/workflows/windows.yml`.

Port `interfaces/tests/test_windows.py:1-372` and the client cases from `client_mac/tests/test_windows_client.py:1-195`. Run the same session and batch tests unchanged. On Windows, run both callers against the updated server. Check mixed display scales, window targeting, Unicode input, double clicks, takeover during drag and lock recovery after process exit.

### 8. Add Linux support for X11 and Wayland

Expose `X11Platform` and `WaylandPlatform` from `client_linux/src/dexter_linux/`. Both send `linux` in the handshake and take the same file lock at `$XDG_RUNTIME_DIR/dexter/screen.lock`. Keep native imports inside the selected backend. Importing the package must work without an active display.

Phase 5 selects the backend in `mcp/src/dexter_mcp/platforms.py`. Use `XDG_SESSION_TYPE` to select it. If it is unset, prefer `WAYLAND_DISPLAY` over `DISPLAY`. Refuse a missing or unsupported session with a clear error. Never switch to X11 after the user denies Wayland access.

#### X11

Adapt [the harness desktop](https://github.com/Steelman-Labs/vla-harness/blob/32e905dc07fbced5f18bc1b3cb23361b4b54bd24/src/harness/os/desktop.py) under `dexter_linux/x11/`. Keep the library independent of the harness application.

| Harness source | Destination and change |
| --- | --- |
| `src/harness/os/desktop.py:567-692` | Move the Xlib display, window listing and window geometry into `desktop.py`. Drop overlay, hotkey, recording and screenshot code. |
| `src/harness/os/desktop.py:61-65,205-236,570-590,754-766` | Build an mss capture with the Xlib backend into a `FrameSource` in `capture.py`. Hold the harness capture lock from opening each Xlib connection through closing it. Port the two-thread regression test at `tests/harness/test_linux.py:493`. |
| `src/harness/os/desktop.py:238-320,729-753` | Move pynput mouse and keyboard input and the key resolver into `desktop.py`. Send a click count as separate clicks inside the double-click interval. |

The harness does not distinguish user movement from Dexter input. Write `watch.py` on XInput2 raw motion events. Ignore events from the XTEST pointer device, because Dexter's own input arrives through it.

The X11 implementation requires an X11 session with the XTEST and XInput2 extensions. Put `python-xlib`, `mss` and `pynput` in `client_linux/pyproject.toml`.

Port the window tests from `tests/harness/test_linux.py:95-149`. Run capture, input and click tests under Xvfb with a window manager in `.github/workflows/linux.yml`. Test real physical mouse takeover separately.

#### Wayland

Use the [RemoteDesktop portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html) for input and the [ScreenCast portal](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.ScreenCast.html) for capture in one consent session. Keep the implementation under `dexter_linux/wayland/`.

| File | Responsibility |
| --- | --- |
| `portal.py` | Request one monitor, keyboard and pointer access. Close the portal session on every exit path. |
| `capture.py` | Launch the capture child and read its frame and cursor records. Map pixels to the selected display’s logical coordinates before cropping. |
| `desktop.py` | Send absolute motion, buttons, scroll and keys through the authorized stream. Report the observed cursor position. |
| `watch.py` | Implement `watch_mouse` for physical mouse and touchpad movement. Exclude Dexter input. |

Adapt button tracking, drag cleanup and crop tests from [pull request 5](https://github.com/Steelman-Labs/dexter/pull/5) at `a35ec0f`. Use `client_wayland/src/dexter_wayland/desktop.py:341-403` and `frames.py:77-98` as references. Keep the shared session and plugin. Discard the cached cursor position and per-frame screenshot commands.

Return an empty window list for a shared monitor. Reject window identifiers with an error that explains how to pass a rectangle. Stop the session if sharing ends, cursor tracking fails or movement detection fails. Reject opening if the desktop cannot provide the required access. Never grant broad input permissions or run the plugin as root.

#### Wayland capture child

Ship a small native capture child linked to `libpipewire-0.3.so.0`. Use the same process boundary as Mac capture. The plugin keeps its managed Python. The child needs neither a Python interpreter nor a compiler on the user’s machine.

Ubuntu 24.04 ships [PipeWire 1.0.5](https://packages.ubuntu.com/search?keywords=libpipewire-0.3&searchon=names&suite=noble). Its [GStreamer source](https://github.com/PipeWire/pipewire/blob/1.0.5/src/gst/gstpipewiresrc.c#L1050-L1065) requests frame headers, crop and transform data. Dexter also needs [cursor metadata](https://docs.pipewire.org/devel/structspa__meta__cursor.html) to measure where the pointer landed.

- Keep consent and the portal session in `wayland/portal.py`. Request a separate cursor and pass the authorized PipeWire file descriptor and stream node identifier to the child.
- Implement `client_linux/native/wayland_capture.c` with `libpipewire-0.3`. Request `SPA_META_Cursor` and memory that the child can read directly.
- Adapt the request and reply protocol from `interfaces/src/vla_client/mac/__init__.py:224-342` in `wayland/capture.py`. Return the latest frame, sequence number, monotonic timestamp and observed cursor position. Handle cursor updates while the image stays still.
- Reject missing cursor support, malformed records and child exit before sending more input. Close the pipes and reap the child on cancellation, permission loss and session close.
- Add `.github/workflows/release.yml`. It builds the child with `libpipewire-0.3-dev` on every pull request that changes `client_linux`. On a release tag it also builds `dexter_linux` wheels for x86_64 and aarch64 and attaches them to the GitHub release.
- Bundle the child through the build hook in `client_linux/hatch_build.py`. Compile only when the release workflow asks for it, so a source install needs no compiler. A source install without the child fails when a Wayland session opens and names the missing executable.
- The launcher keeps installing `dexter-mcp` from git and replaces `dexter-linux` with the release wheel through `uv tool run --overrides`. Pin each wheel URL with its sha256. A uv test confirmed that an override wheel replaces a git workspace member and that the wheel’s dependencies resolve from the same git source.
- Standalone Python apps install the same wheel by its release URL.
- Check for the executable and runtime library during setup. On Ubuntu 24.04, identify `libpipewire-0.3-0t64` in the error if the runtime is missing.

#### Wayland access and takeover

Implement `Permissions` in `wayland/permissions.py`. Share one portal session between capture and input. Close the live session on denial, cancellation or exit. Never keep capture running to avoid a prompt.

Use [RemoteDesktop session persistence](https://flatpak.github.io/xdg-desktop-portal/docs/doc-org.freedesktop.portal.RemoteDesktop.html#session-persistence) when the portal supports version 2. Set `persist_mode=2` on `SelectDevices` and supply the last `restore_token` if available. Leave persistence options off `ScreenCast.SelectSources` for this combined session.

Each `Start` returns the token to use next time. GNOME 46 returns the same token again, and other portals may return a new one. Replace the stored token atomically with the one `Start` returns. Never log tokens. Define the `RestoreTokenStore` protocol in `wayland/tokens.py`. The plugin supplies a per-user credential store through `dexter_setup`. Python callers can supply their own store. Keep the token in memory on the platform instance when no store is supplied.

Let the desktop handle any necessary prompt when restoration fails or persistence is unavailable. Never open a second dialog for the same attempt. Clear stale access on revocation and stop all input. Only a new user request can start another attempt. Provide a change-display action in setup that clears the saved selection.

Detect takeover from the cursor position that the capture child reports. The desktop records each position Dexter sends. Compare observed and sent positions in the logical coordinates of the crop, so fractional scaling causes no false takeover. Movement that differs from Dexter’s input for `takeover_s` is takeover. Between steps, any movement counts. Allow for the delay between a sent motion and the next cursor record.

Check how the stream reports a cursor that leaves the shared display. Treat that state as `UserTookControl`, not as a tracking failure.

`watch_mouse` depends on the capture child. The Wayland platform starts the child when `watch_mouse` starts, and `capture()` reads frames from the same child. Opening runs in this order: permissions, capture child and watcher, then `ThinSession`.

Prove takeover separately from screen sharing. Start with a small test in `client_linux/tests/test_wayland_watch.py`. Compare physical mouse movement, touchpad movement and Dexter input during the same drag. Measure the delay between a sent motion and its cursor record. Run it under a regular desktop account.

Keep the implementation inside `watch_mouse`. If it cannot distinguish the user’s movement from Dexter input, refuse to start and report the missing capability. A refusal verifies safe failure. Wayland support still requires successful takeover in a working session.

#### Linux installation

Use the existing `dexter@dexter` entry for both Linux sessions. Add checked downloads of the Linux x86_64 and aarch64 builds of `uv` in `plugin/bin/run-dexter-mcp.sh:19-31`. Use `xdg-open` for the one-time playground launch described in phase 10. Package the Linux dependencies in `client_linux/pyproject.toml` and select them in `mcp/pyproject.toml` on Linux only.

Use the existing Linux server with the shared `LocalServer` in phase 9. Verify graphics acceleration with a real prediction before reporting local setup as working. Keep remote inference available. Document portal, PipeWire and pointer access requirements in `README.md`.

### 9. Install and manage the existing Windows server

[Pull request 12](https://github.com/Steelman-Labs/dexter/pull/12) shipped Windows checkpoint staging, temporary file handling, fast weight loading and shutdown signal handling. Keep those implementations and their tests. The remaining work is to automate the [Windows installation documented on main](https://github.com/Steelman-Labs/dexter/blob/959f53a545d23359ad28ee374ba9b7fcd1718692/README.md#gpu-on-windows) and manage the server process.

- Follow [Pirog’s installer](https://github.com/Pirog17000/dexter-windows/blob/9bb49333fa2be8f089859dabdd3e549161187e53/install.ps1#L61-L124) for environment creation, model download and the startup check.
- Pin Windows builds of `torch==2.10.0` and `torchvision==0.25.0` to the explicit `cu128` index in `server/pyproject.toml:11-38`.
- Regenerate `server/uv.lock` and test that a frozen sync installs both graphics builds without a manual reinstall.
- Keep the existing Linux and Mac dependency selections and attention implementations.
- Remove the `mac` extra from the server dev group at `server/pyproject.toml:33` and keep `dexter-interfaces`.
- In `setup/src/dexter_setup/windows.py`, port `KillOnCloseJob` from Kevin’s `client_mac/src/dexter_client/windows.py:126-206` to own the local server process tree.
- In the same file, implement `LocalServerHooks` from phase 2 with Kevin’s `local_device` and `server_command`. Implement the Linux hooks in `setup/src/dexter_setup/linux.py`.
- Put the installation checks of phase 10 steps 6 to 8 in `setup/src/dexter_setup/install.py`.

Start the server on loopback. Check that the selected graphics card can run a prediction with the installed build. Finding `nvidia-smi` alone is insufficient. Report the failed step and log path if startup fails. Keep remote setup available.

Port the server lifecycle tests from Kevin’s `client_mac/tests/test_windows_client.py`. Check startup failure, timeout, normal exit and forced plugin termination. Verify that only the server started by the plugin stops. Run a real gesture on Windows without developer tools or administrator privileges.

### 10. Install through the plugin marketplace

Pirog’s installer requires a manual clone and can register a tool directly with Claude Code. The marketplace already handles registration. Adapt the installer’s environment setup, download and startup checks to run inside the installed plugin.

Keep `dexter@dexter` for Mac and Linux. Add `dexter-windows@dexter` to `.claude-plugin/marketplace.json` with source `./plugin-windows`. Both entries share the same Python packages, skill content and release version. Each manifest names its launcher directly.

Use the first launcher invocation after installation as the installation event. Ship `playground.html` in both plugin folders. Before opening the browser, create `playground-opened` exclusively in the persistent plugin data folder. Respect the existing Mac marker. Only the process that creates the marker may open the page. Keep the marker across updates.

If opening the browser fails, report the page path once and continue starting Dexter. Leave the marker in place. Never retry automatically on later launches. Update `tests/test_release.py:148-181` to cover success, failure, simultaneous launches and version upgrades.

Windows users run the commands for their host once the new entry ships.

Claude Code

```powershell
claude plugin marketplace add Steelman-Labs/dexter
claude plugin install dexter-windows@dexter
```

Codex

```powershell
codex plugin marketplace add Steelman-Labs/dexter
codex plugin add dexter-windows@dexter
```

Restart the host and select local inference in setup.

1. Add `plugin-windows/.claude-plugin/plugin.json` and `plugin-windows/plugin.json` with the name `dexter-windows`.
2. Configure `plugin-windows/.mcp.json` and `plugin-windows/mcp.json` to run `powershell.exe` with `-NoProfile -NonInteractive -File` and the installed path to `bin/run-dexter-mcp.ps1`.
3. Download a pinned Windows build of `uv` into the plugin data folder and verify its checksum before execution.
4. Use managed Python 3.13 to install the matching client and plugin release in a per-user environment.
5. Start the plugin with only protocol messages on standard output and send installation diagnostics to a log.
6. Have `dexter_setup` check local support, free space and the size of missing downloads.
7. Show the download size in the local inference choice and label the action clearly as installation.
8. Install after the user selects that action. Skip installation when the required files are ready. Keep the working version until an upgrade succeeds.

Pass the plugin root and writable data directory as separate arguments. Use `CLAUDE_PLUGIN_ROOT` and `CLAUDE_PLUGIN_DATA` for Claude Code. Use `PLUGIN_ROOT` and `PLUGIN_DATA` for Codex. Sign the release script for standard Windows execution policies. Keep the installation inside the user account.

Use the same release tag for the plugin and server. Install the server from the release source tree with its sibling `interfaces` package and frozen lockfile. Keep the server environment and model cache separate from the plugin environment. Remote setup skips both downloads.

Update `README.md` with both command sequences and remove the Mac-only client statement. Keep the manual server commands for standalone users in sync with the frozen install.

### 11. Verify the complete installation

Replace the single marketplace entry assertion with checks for both names, folders, versions and launcher paths. Extend `tests/test_release.py:22-220` and `mcp/tests/test_install.py` with Windows launch tests. Cover spaces in paths, interrupted downloads, bad checksums, low disk space, upgrades and a second start with cached files.

On a clean Windows user account, test Claude Code and Codex separately. Start with the host installed and no separate Python, `uv` or Unix shell on the search path.

- Install from the marketplace and restart the host.
- Choose local inference and verify that the server runs on the selected graphics card.
- Run a gesture in a known window and verify the visible result.
- Interrupt a drag and verify that no further queued input runs.
- Exit the host and check that its server process tree ends.
- Restart and run another gesture without repeating the installation.
- Repeat with a remote endpoint and confirm that local inference files are absent in a clean data folder.

### Release order and rollback

Phases 1 to 5 establish the shared client and Mac behavior. Phase 6 enables Windows handshakes. Phase 7 supplies the Windows client and phase 8 the Linux client. Phase 9 supplies the local server for the installers. Phase 10 packages the launchers. Phase 11 tests the released layout from a staging marketplace.

Release only after Mac, Windows, X11 and Wayland pass the live checks. Keep the previous launcher and matching package set available for rollback. Preserve user settings and cached model files across upgrades.

### Execution lanes

Work happens on branch `public-client-api` in `.worktrees/public-client-api`. Each lane below runs in its own worktree under `.worktrees/`, branches from `public-client-api` and merges back into it. A lane edits only the paths it owns. Three waves follow from the blocking interfaces: four lanes start at once, seven start after PH1 merges, then the plugin and the docs.

Lanes commit dependency changes to their own `pyproject.toml` only. After each merge, run `uv lock` on the integration branch and commit `uv.lock`. Never merge lockfiles by hand. Only PH13 edits `README.md`. It collects the README items that phases 3, 5, 8 and 10 name.

Every implementer brief carries the goal and the "Useless if" line from the top of this file. Kevin’s branch is fetched as `kevin/windows-port` and pull request 5 as `origin/pr-5`. Read the harness with `git -C ~/Steelman/vla_harness show 32e905d:<path>`.

#### PH1: Contract and scaffold

Phase 1 and phase 6. It is the only lane that edits the root workspace files and the shared parts of `interfaces`.

#### PH2: Mac platform

Phase 2 without the setup rows. It builds `MacPlatform` in `dexter_mac`, moves the capture child out of `interfaces` and updates import lines in `legacy` and `mcp`.

#### PH3: Setup core

The setup rows of phase 2: saved settings, credentials, the configuration flow, `LocalServer` with its hooks, the Mac hooks and the Wayland token store.

#### PH4: Session and batches

Phases 3 and 4 against the fake platform. They stay in one lane because both write `session.py`.

#### PH5: Windows client

Phase 7 without the plugin wiring, which PH12 does.

#### PH6: X11

The X11 part of phase 8.

#### PH7: Wayland platform

The Wayland portal, desktop, capture reader, permissions, watcher and token protocol of phase 8.

#### PH8: Wayland capture child

The native child, its build hook and the release workflow of phase 8. It needs no Python package, so it starts at once.

#### PH9: Server pins

The `server/` bullets of phase 9. It starts at once.

#### PH10: Launchers and marketplace

Phase 10 steps 1 to 5, the playground marker rules, the Linux `uv` downloads and `xdg-open` of phase 8 and the Linux wheel override. It starts at once. Release wheel hashes are pinned when PH13 cuts the release candidate.

#### PH11: Local servers and installation

The setup bullets of phase 9 and phase 10 steps 6 to 8.

#### PH12: Plugin rebuild

Phase 5, including platform selection for all three systems and the removal of `legacy`.

#### PH13: Docs and release candidate

`README.md`, phase 11 tests and a release candidate in the staging marketplace. It runs after every other lane merges.

#### Live checks

- Mac: we run it after PH12 merges.
- Linux X11 and Wayland: we run it after PH6, PH7, PH8, PH10 and PH12 merge. The stock Ubuntu capture test needs the release candidate from PH13.
- Windows: a colleague runs the checks of phases 7, 9 and 11 on a machine with an NVIDIA card after PH5, PH9, PH10, PH11 and PH12 merge.

### Order & dependencies

- PH1, PH8, PH9 and PH10 start at once.
- PH2 to PH7 and PH11 start when PH1 merges.
- PH12 starts when PH2, PH3 and PH4 merge.
- PH13 starts when every other lane merges.

### Risks / rollback

- RK1: The Wayland cursor record may lag Dexter’s motion too much to separate it from the user’s. The PH7 watcher test measures the lag first. If the lag makes the two inputs inseparable, Wayland refuses to open and its release waits.
- RK2: Code copied out of `legacy` can drift if someone fixes a bug in `legacy` during execution. Leave `legacy` frozen except for import lines until PH12 deletes it.
- RK3: The Linux wheels carry the glibc version of the build image. Build on Ubuntu 24.04 and state the oldest supported distribution in `README.md`.

### Interfaces

- IF1 [blocks]: The package layout, `Platform`, `Permission`, `Permissions`, `PermissionMissing`, `ServerAddress`, the extended `Desktop`, `file_lock` and the Linux lock path from phase 1. Lanes need these files on disk to import and run tests.
- IF2 [blocks]: `open_session`, `connect`, the `DexterSession` operations, `Batch`, `Frame` and the session errors from phases 3 and 4. The plugin tests must run against the real session and player.
- IF3 [blocks]: `MacPlatform()` in `dexter_mac`. The existing plugin tests and the Mac live check need the real platform.
- IF4 [blocks]: The setup flow, saved settings, credential store and `LocalServer` that the plugin calls. The plugin moves onto them and deletes its own copies.
- IF5: `LocalServerHooks` in `setup/src/dexter_setup/local_server.py` with `device() -> str`, `spawn(command: list[str], log: BinaryIO) -> subprocess.Popen[bytes]` and `stop(process: subprocess.Popen[bytes]) -> None`. `device()` raises `LocalServerError` with the reason when this computer has no supported device. `spawn` starts the process tree that `stop` ends. `LocalServer(hooks, command, logs, probe, url)` owns waiting, logs and errors.
- IF6: `WindowsPlatform()` in `dexter_windows`.
- IF7: `X11Platform()` in `dexter_linux`.
- IF8: `WaylandPlatform(token_store: RestoreTokenStore | None)` and `RestoreTokenStore` with `load() -> str | None`, `replace(token: str) -> None` and `clear() -> None`.
- IF9: The capture child protocol. The child takes the PipeWire file descriptor and node identifier as arguments. Each request line on standard input is `frame` or `cursor`. Each reply is a fixed little-endian header with sequence number, monotonic timestamp, width, height, stride, pixel format, cursor x, cursor y and cursor state, followed by the pixels for a `frame` request. The cursor state is on the display, off the display or unknown. The sequence number grows only with a new image. The child reports errors on standard error and exits with a nonzero code. The executable is `dexter_linux/wayland/dexter-wayland-capture` inside the installed package. The header is the struct `<4sIIQQIIIIddIQ`: magic `DXWC`, protocol version 1, reply kind 1 for frame or 2 for cursor, sequence, monotonic nanoseconds, width, height, stride, SPA video format, cursor x, cursor y in stream pixels, cursor state 0 unknown, 1 on the display or 2 off the display, and payload length.
- IF10: The release wheels at `https://github.com/Steelman-Labs/dexter/releases/download/v<version>/` with standard wheel names for x86_64 and aarch64.
- IF11 [blocks]: The integrated plugin from phase 5. The docs and the release candidate describe and ship it.

### Interface graph

- PH1 -> IF1 @ client/**, interfaces/src/vla_client/screen.py, interfaces/src/vla_client/session.py, interfaces/src/vla_protocol/messages.py, interfaces/tests/test_protocol.py, pyproject.toml, uv.lock, client_mac/pyproject.toml, client_mac/src/dexter_mac/__init__.py, client_windows/pyproject.toml, client_windows/src/dexter_windows/__init__.py, client_linux/pyproject.toml, client_linux/src/dexter_linux/__init__.py, client_linux/src/dexter_linux/lock.py, setup/pyproject.toml, setup/src/dexter_setup/__init__.py
- PH2 IF1 -> IF3 @ client_mac/src/dexter_mac/**, client_mac/tests/**, interfaces/src/vla_client/mac/**, interfaces/src/vla_client/config.py, interfaces/pyproject.toml, interfaces/tests/test_screen.py, interfaces/tests/fake_capture_child.py, client/src/dexter_client/legacy/**, mcp/src/dexter_mcp/**, mcp/tests/test_install.py
- PH3 IF1, IF8 -> IF4, IF5 @ setup/src/dexter_setup/settings.py, setup/src/dexter_setup/credentials.py, setup/src/dexter_setup/flow.py, setup/src/dexter_setup/local_server.py, setup/src/dexter_setup/mac.py, setup/src/dexter_setup/tokens.py, setup/tests/test_settings.py, setup/tests/test_flow.py, setup/tests/test_local_server.py, setup/tests/test_tokens.py
- PH4 IF1 -> IF2 @ client/src/dexter_client/*.py, client/tests/test_session.py, client/tests/test_player.py, client/tests/test_frame.py, client/tests/test_discovery.py
- PH5 IF1 -> IF6 @ client_windows/**, .github/workflows/windows.yml
- PH6 IF1 -> IF7 @ client_linux/src/dexter_linux/x11/**, client_linux/tests/test_x11_*.py, .github/workflows/linux.yml
- PH7 IF1, IF9 -> IF8 @ client_linux/src/dexter_linux/wayland/**, client_linux/tests/test_wayland_*.py
- PH8 -> IF9, IF10 @ client_linux/native/**, client_linux/hatch_build.py, .github/workflows/release.yml
- PH9 -> @ server/pyproject.toml, server/uv.lock
- PH10 IF10 -> @ plugin/bin/**, plugin/.mcp.json, plugin/mcp.json, plugin/plugin.json, plugin/.claude-plugin/**, plugin/playground.html, plugin-windows/**, .claude-plugin/marketplace.json, tests/test_release.py
- PH11 IF1, IF5 -> @ setup/src/dexter_setup/windows.py, setup/src/dexter_setup/linux.py, setup/src/dexter_setup/install.py, setup/tests/test_windows_server.py, setup/tests/test_linux_server.py, setup/tests/test_install.py
- PH12 IF2, IF3, IF4, IF6, IF7, IF8 -> IF11 @ mcp/**, client/src/dexter_client/legacy/**, client/tests/legacy/**, client/pyproject.toml, pyproject.toml, uv.lock
- PH13 IF11 -> @ README.md, tests/test_release.py, mcp/tests/test_install.py

## Verify

### Automated tests

- Run the same action alone and in a batch against a fake platform.
- Test existing grants, partial grants, denial and retry through both public entry points.
- Verify that one grant covering several permissions produces one native prompt and no confirmation form.
- Restart with valid settings and confirm that no setup form, download or browser launch occurs.
- Simulate an expired key and verify that the server choice and other settings survive.
- Check that two concurrent launches open the playground only once.
- Simulate a browser failure and verify that the next launch stays quiet.
- Confirm that a positive form response cannot bypass a failed permission check.
- Revoke access during a drag and verify cleanup, cancellation and the reported reason.
- Verify that a gesture result contains no screenshot or window list.
- Fail each opening step and check that all acquired resources are released.
- Test queue edits while opening and after a step fails.
- Interrupt a drag and verify that the button is released before the screen lock.
- Verify that takeover prevents all remaining steps from running.
- Enforce package boundaries with import-linter and check that importing the client leaves Quartz unloaded.
- Run the existing plugin behavior tests against the public interface.
- Run the same setup, action and close sequence from Python without installing the plugin.
- Compare input events and validation errors from Python and the plugin for the same request.
- Check coordinate conversion on a resized crop with a nonzero screen origin.
- Verify that repeated close calls add the session’s pointer count only once.
- Test the plugin offer below and at 15 pointer actions, after dismissal and on hosted sessions.
- Verify that the plugin sends a waitlist request only after consent.
- Run the client and setup without the plugin and check that neither touches `usage.json` or the waitlist endpoint.
- Verify that remote setup never installs or starts a local server.

### On a Mac with a running server

- Install the client and Mac package in a clean Python project outside the repository.
- Run both examples and check the visible outcome separately from the reported gesture result.
- Verify that each caller gets `ScreenBusy` while the other holds the screen.
- Take control during a gesture and confirm that Dexter stops moving the mouse.
- Open a new session after takeover and run another gesture.

### On a Linux X11 desktop with a running server

- Run both examples and the plugin, and check the visible outcome.
- Take control during a drag and confirm that the button is released and Dexter stops.
- Test scaled displays, window movement, Unicode typing and lock recovery after process exit.

### Stock Ubuntu capture test

Run this test before integrating Wayland input. Use a fresh Ubuntu Desktop 24.04 installation with its default GNOME Wayland session. Use a regular account. Record the Ubuntu point release, PipeWire version and installed packages before the test.

1. Install the release candidate from the staging marketplace without installing development packages or changing system Python.
2. Run `client_linux/tests/test_wayland_capture_live.py` against the installed package in the plugin environment.
3. Share one display and capture a native window that alternates between two known colors.
4. Check the frame sequence, timestamps and sampled colors across a change.
5. Move the physical pointer over a static image and verify that the reported cursor coordinates change without Dexter sending input.
6. Revoke sharing and verify that capture stops and the child exits.
7. Reopen capture, terminate the child and check that the caller receives an error and releases the session.
8. Repeat with the standalone wheel in a clean Python environment.

Record a failed clean install before adding any missing dependency. Repeat from a clean image after fixing packaging. A test that only passes on a developer machine does not satisfy this check.

### On a native Wayland desktop

- Install the plugin from the staging marketplace and run a batch against a native Wayland app with XWayland also present.
- Run the Python example with a rectangle on a shared display at fractional scaling.
- Check that rejected sharing requests leave no stream, queued input or screen lock.
- Take control during a drag with a physical mouse and repeat with a touchpad.
- Revoke sharing during a batch and verify that no later step runs.
- Run the same permission flow through Python and the plugin.
- On a desktop that grants persistence, open three sessions across a plugin restart and verify that only the first needs approval.
- Test revocation, a disconnected display and a portal without persistence. Count native prompts separately from plugin forms.
- Confirm that a saved grant leaves no active capture stream between sessions.
- Deny each prompt separately and confirm that no input occurs.
- Retry after authorization and confirm that takeover works without restarting the plugin.
- Close the caller and verify that the portal session ends.

Run both Linux backends with local and remote inference. Test contention between the plugin and a separate Python process. Verify that restarting either caller releases all capture and input resources.

### Windows

Record the results of the clean installation and live gesture checks from phase 11 for each host. Include the release version, graphics card, selected server and evidence of process cleanup.

### Live results

All live runs use the local MLX server on the Mac with the model dexter-1-0.8b. Scripts and logs are in the integration worktree's `tmp/`.

- Mac, public API with `MacPlatform`, script `tmp/live_mac.py`: pass. A model pointer clicked "Beta" in an osascript dialog, and the dialog returned Beta. A pointer click, `type_text` and Enter filled a text field with "dexter live". A second process moving the mouse for 3 s during a pointer step ended the batch with `UserTookControl`, and the next gesture raised `UserTookControl`.
- Mac clean install: the interfaces, client and Mac wheels installed with `uv pip` into a fresh venv outside the workspace. A session opened, returned a 1512x982 frame from dexter-1-0.8b and closed. Importing `dexter_client` alone leaves Quartz unloaded.
- Mac, same process after takeover: a new `connect` and a model pointer clicked South in a fresh dialog.
- Mac, script `tmp/live_mac_busy.py`: a second process got `ScreenBusy` with the holder's process id while the first session was open, and opened once the first closed.
- Mac: osascript dialogs sit on window layer 8, and the window list keeps layer 0 only, so the check watches a screen area around the dialog.
- Linux X11 in Docker, Xephyr inside Xvfb with openbox, wheels installed with `uv pip`, script `tmp/x11live/live_x11.py`: the model pointer clicked "Beta" in xmessage, which printed Beta. A second pointer moving through Xvfb outside XTEST ended the batch with `UserTookControl`.
- Linux X11 typing failed: `type_text("dexter live")` and Enter reached an xterm as an empty line. pynput dropped every character and raised nothing.
- Linux install failed on stock Ubuntu 24.04: `dexter-linux` depends on pynput, pynput depends on evdev, and evdev builds from source with gcc and kernel headers. The X11 runs above exclude evdev with a uv override until the fix lands.
- After lane `pca/xtest`, Linux X11 passes in full: the three wheels install with `uv pip` into an image with no compiler, the model pointer clicks Beta, `type_text` and Enter put "dexter live" into the xterm, and the second pointer ends the batch with `UserTookControl`. Log `tmp/x11live/run5.log`.
- Windows launcher, without Windows: PowerShell 7.4 on arm64 Linux parses `run-dexter-mcp.ps1`. A copy with test pins, a local wheel server and a shim in place of `uv.exe` downloads and hash-checks the six wheels, writes the overrides file, passes the arguments and passes standard input through `Start-Process -NoNewWindow`. Linux paths give empty wheel URLs there, so the check feeds Windows paths to `[Uri]`, which gives `file:///C:/Users/Kevin%20Gosse/...`. uv installs from such percent-encoded file URLs with `#sha256` fragments. Standard input and output passthrough on real Windows is still unproven.
- Linux launcher on stock Ubuntu 24.04 arm64 with only wget and ca-certificates, no gcc and no curl, script `tmp/launcher_check.py`: the pinned launcher downloaded uv, Python 3.13 and the seven wheels over HTTP, installed 50 packages, and `dexter-mcp` answered an MCP client with the tools act, close and setup.
- Mac plugin through an MCP stdio client with `DEXTER_SERVER_URL` set, script `tmp/live_mcp_mac.py`: the first act opened the session with dexter-1-0.8b, a pointer action clicked Blue in an osascript dialog, the dialog returned Blue, and close ended the session.
- Wayland on headless GNOME 46 in Docker with the real portal, mutter 46.2, xdg-desktop-portal-gnome 46.2 and PipeWire 1.0.5, harness `tmp/waylandlive/all.sh`. Consent passes through accessibility actions on the real dialog. A model pointer clicked Beta in a GTK app. The capture child returned 1280x800 frames. With a stored token the second session opened in 0.14 s with no dialog. Motion from a second mutter RemoteDesktop session ended a pointer step with `UserTookControl` about 1.2 s after it started. A positive scroll of 3 notches moved the list up, as on X11 and Mac.
- Wayland lag from Dexter's sent position to the cursor record over 25 moves: p50 0.02 s, p95 at most 0.036 s, max 0.045 s. The first move after connect took 0.241 s and one model motion took 0.265 s.
- Wayland failed in two ways. A still cursor that was hidden or on another monitor ended the session with `UserTookControl`, because the capture child reports invalid cursor metadata as off the display and the watcher counts every off-display record as motion. `type_text` dropped é without an error, because mutter drops keysyms missing from the active layout and the portal reports success. Lanes `pca/wlwatch` and `pca/wltype` fix them.
- Wayland: clicking Share without Allow Remote Interaction grants no devices, and the caller got a bare `PermissionMissing` with no reason. Lane `pca/wltype` carries the reason.
- Wayland after both fix lanes, all harness cases on the integrated branch with no cursor workaround: the model clicked Beta. A positive scroll moved the list up and a negative one moved it back. The first session started with the cursor off the display for 129 records and ended with no takeover. With the cursor parked still on a second monitor, a 3 s wait batch completed. Foreign motion still ended a pointer step with `UserTookControl`. Lag over 25 moves had p50 0.02 s and a max of 0.043 s, inside the 0.5 s window. Logs are in `tmp/waylandlive/out/`.
- Wayland typing after the fix: after one warm-up key, "Dexter live 42, A-Z ~!@#" arrived exactly. `type_text` with é raised a `ValueError` that names é and position 12, and the entry stayed empty. On the first keys of a fresh headless session mutter drops input until the virtual seat gets its keyboard, so the first word was lost once. A real desktop seat always has a keyboard.
- Windows install resolution from the Mac with `uv pip install --python-platform --only-binary :all:`, using the launcher's override lines: on x86_64 Windows all 114 packages of the plugin install from binary wheels, including windows-capture 2.0.1, opencv-python and pynput. On ARM64 Windows it fails, because windows-capture has no ARM64 wheel, so the launcher now refuses ARM64 by name before any download. The server lock carries `torch-2.10.0+cu128` for cp313 win_amd64.
- Windows installs the Mac package too, because an override line without a marker drops the `sys_platform == 'darwin'` condition of its requirement. It is a pure wheel whose native dependencies are Mac-only, so nothing else comes with it.
- Windows launcher tests under PowerShell 7.4 in Docker: 9 passed. They cover a data folder with a space and é in its name, bad and changed checksums, an HTTP 500 and a cut download, a second start from cache, an empty pin, the playground marker and an upgrade. The real uv install test runs only on Windows and is wired into `windows.yml`. The tests found the empty wheel URL that `[Uri]` gives for a non-Windows path. The launcher now builds it with `[UriKind]::Absolute`.

## Conclusion

### Hands-off decisions

- uplan: plan auto-approved after the user asked to prepare execution.
- uplan: `jeepney` is the D-Bus library for the Wayland portal, because it is pure Python and passes file descriptors.
- uexecute: each lane runs in its own worktree `.worktrees/pca-<phase>` on branch `pca/<phase>` and merges into `public-client-api` without fast-forward.

- uexecute: Windows and Linux launchers install every Dexter package from pinned release wheels through `uv tool run --overrides`, because stock Windows and Ubuntu lack `git`. The Mac launcher keeps its git source. A local test installed all seven packages from wheels without git.
- uexecute: the Windows MCP configs pass `-ExecutionPolicy Bypass` to `powershell.exe`, because the stock Restricted policy blocks even signed scripts. It applies to that process only. This replaces signing in phase 10.

### Deviations from plan

- PH1: `ScreenBusy`, `Holder`, `MouseWatch` and `ScreenLock` live in `dexter_client/platform.py`, so the session core names them without importing `file_lock`.
- PH1: `ButtonName` lives in `vla_client/screen.py`, because `Desktop` needs it and `interfaces` cannot import the client.
- PH1: workspace packages carry no system markers in the dev group. Their native dependencies carry the markers, so import-linter can import every package on the Linux lint job.
- PH1: `Permission` has members for X11 and Wayland besides the two Mac permissions.
- PH1: the keyboard and scroll stop signal reached `MacDesktop`, `interfaces/tests/fakes.py`, `server/tests/test_serve.py` and the legacy call sites, because the signature change breaks them otherwise.
- PH9: the server lock routes Windows torch and torchvision to the cu128 index through `[tool.uv.sources]` markers. Linux and Mac keep the same versions.
- PH10: the Codex Mac entry runs the launcher directly, so `run-dexter-mcp-in-data-folder.sh` is gone.

- PH3: `server_command(source, device)` lives in `local_server.py`, because IF5 has no command method. `LocalServer` also takes `poll_s` for tests.
- PH11: the Windows and Linux hooks run the server with `uv run --frozen --no-sync` from the installed release tree, because `uv tool run --from git+...` ignores the lockfile and needs `git`. The local check runs one real forward pass in the server environment before setup reports working.
- PH11 risk: the free-space check counts an unpacked environment as twice its wheel size. The factor is an estimate until a Windows install measures it.
- PH11 risk: a killed plugin leaves the Linux and Mac local servers running. Only the Windows job object ends the tree.

- PH4: one teardown order serves close, takeover, permission loss and failed opening: release held input, stop the watch, close `ThinSession`, close permissions, unlock the screen. The watch stops before `ThinSession` closes, as the takeover rule requires.
- PH4: `Pointer` requires a view. The plugin maps an omitted view to the first display. `SessionHolder` owns reuse, serialized opens and keepalives.
- PH4 gap: a `ws://` server that refuses the key ends as `SessionEnded`, because `ThinSession` turns the close code into text. Fixed on the integration branch before review.
- PH5: Windows code is ported from Kevin's branch with fail-fast changes: an unset `LOCALAPPDATA`, a failed wheel-lines query and unexpected lock errors raise.
- PH7: the real GNOME portal in a headless container answered `CreateSession`, `SelectDevices` and `SelectSources`. `Start` waited for the consent dialog. The takeover lag window of 0.3 seconds is unmeasured until a live run.
- Added lane `pca/watch`: a mouse watch that dies ends the session with `TakeoverLost`, a `SessionError`. `Platform.watch_mouse` takes `on_failure`. Without it a dead watcher let Dexter play on with no takeover check.
- Added lane `pca/xtest`: `dexter-linux` drops pynput and drives X11 input through python-xlib XTEST, because pynput pulls evdev, which needs a compiler and kernel headers, and pynput's X11 typing dropped characters in the live run.

- Review: an independent reviewer found no critical issue and five important ones, all fixed on lanes `pca/core-review` and `pca/release-review`. Every public client error is now a `SessionError`. A watch that fails during `start()` makes `connect` raise its reason, with nothing left held. A Wayland call outside `permissions()` raises a `RuntimeError` naming the order. The release workflow refuses to replace an asset and opens a pull request that pins the launchers to the uploaded wheels and the tag commit, through `scripts/pin_release.py`. X11 keymap restores run outside the lock with a sync first, and `KEYMAP_IDLE_S` is 0.1 s, 5 times the lowest value that passed on Xvfb.
- Final checks on the integration branch: 877 passed and 30 skipped on the Mac, ruff, import contracts and the lock check pass. In Docker, 129 X11 CI tests pass with no compiler and 9 Windows launcher tests pass under PowerShell 7.4. The Mac and X11 live checks pass against dexter-1-0.8b. The Wayland harness passes on GNOME 46.
- Open concerns: Xephyr ignores keymap changes made after it starts, so a character that needs a spare keycode is lost in a nested X server. The 0.1 s keymap restore is measured on xterm under Xvfb only. On MLX, the first model call after a long idle took 11 s and failed a pointer step with "the model gave no answer for 10 s".

### Deferred (needs user input)

- Release: cut a release tag and push, so `release.yml` builds and uploads the wheels and opens the pin pull request. The Windows and Linux launchers refuse to start until those pins merge. Needs your approval to push.
- Windows live checks: run phase 11 on a Windows machine with an NVIDIA card, or push the branch so `windows.yml` runs the real uv install test. Nothing has run on real Windows, including stdio passthrough through `Start-Process` under Windows PowerShell 5.1 and the frozen CUDA server sync.
- Physical input: take control with a real mouse and a touchpad on Mac, X11 and a native Wayland desktop. The checks so far used a second process, a second X pointer and a second mutter RemoteDesktop session.
- Stock Ubuntu Desktop capture test from the Verify section: needs the release candidate.

- Wayland typing: `type_text` refuses any character outside printable ASCII, newline and tab, because the portal gives no keyboard layout and mutter drops unknown keysyms without an error. Full layout support needs a keymap source, such as libei through the RemoteDesktop `ConnectToEIS` call, which sends the XKB keymap. Decide whether the release ships with the ASCII limit.

