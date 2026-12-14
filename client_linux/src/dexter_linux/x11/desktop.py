import threading
from collections.abc import Sequence
from contextlib import ExitStack, closing

from Xlib import error

from dexter_client.mouse import ButtonName, drag_path
from dexter_linux.x11 import windows
from dexter_linux.x11.capture import monitor_rects
from dexter_linux.x11.display import open_display
from dexter_linux.x11.keys import load_pynput, resolve_keys
from vla_client.screen import MouseCommand, ScreenPoint, WindowInfo
from vla_protocol import Rect

MAX_CLICK_COUNT = 3
CLICK_GAP_S = 0.05
DRAG_HOLD_S = 0.1
DRAG_STEP_S = 0.01
VANISHED_WINDOW_ERRORS = (error.BadWindow, error.BadDrawable)


class X11Desktop:

    def __init__(self) -> None:
        open_display().close()
        pynput = load_pynput()
        self.mouse = pynput.mouse.Controller()
        self.keys = pynput.keyboard.Controller()
        self.buttons = {"left": pynput.mouse.Button.left, "right": pynput.mouse.Button.right}
        self.pressed_buttons: set[ButtonName] = set()
        self.held_keys: list = []
        self.held_keys_lock = threading.Lock()

    def display_rects(self) -> tuple[Rect, ...]:
        return monitor_rects()

    def list_windows(self) -> tuple[WindowInfo, ...]:
        with closing(open_display()) as display:
            return windows.list_windows(display, VANISHED_WINDOW_ERRORS)

    def position(self) -> ScreenPoint:
        x, y = self.mouse.position
        return ScreenPoint(x, y)

    def apply(self, command: MouseCommand) -> None:
        self.go_to(command.position)
        self.set_button("left", down=command.left_down)
        self.set_button("right", down=command.right_down)
        if command.scroll_ticks:
            self.mouse.scroll(0, command.scroll_ticks)

    def move(self, to: ScreenPoint, stopped: threading.Event) -> None:
        if stopped.is_set():
            return
        self.go_to(to)

    def click(self, at: ScreenPoint, button: ButtonName, count: int, stopped: threading.Event) -> None:
        if not 1 <= count <= MAX_CLICK_COUNT:
            raise ValueError(f"count must be between 1 and {MAX_CLICK_COUNT}, got {count}")
        pressed = self.button(button)
        self.move(at, stopped)
        for index in range(count):
            if stopped.is_set() or (index > 0 and stopped.wait(CLICK_GAP_S)):
                return
            self.mouse.press(pressed)
            self.mouse.release(pressed)

    def drag(self, start: ScreenPoint, end: ScreenPoint, stopped: threading.Event) -> None:
        pressed = self.button("left")
        self.move(start, stopped)
        if stopped.is_set():
            return
        self.mouse.press(pressed)
        try:
            if stopped.wait(DRAG_HOLD_S):
                return
            for point in drag_path(start, end):
                self.go_to(point)
                if stopped.wait(DRAG_STEP_S):
                    return
        finally:
            self.mouse.release(pressed)

    def release_all(self) -> None:
        for name in list(self.pressed_buttons):
            self.set_button(name, down=False)
        with self.held_keys_lock:
            held = list(self.held_keys)
        self.release_keys(held)

    def type_text(self, text: str, stopped: threading.Event) -> None:
        for index, character in enumerate(text):
            if stopped.is_set():
                return
            try:
                self.keys.type(character)
            except self.keys.InvalidCharacterException as failure:
                raise ValueError(
                    f"cannot type {character!r} at position {index}; the {index} characters before it were typed"
                ) from failure

    def press_keys(self, keys: Sequence[str], stopped: threading.Event) -> None:
        resolved = resolve_keys(keys)
        if stopped.is_set():
            return
        pressed: list = []
        try:
            for key in resolved:
                self.keys.press(key)
                with self.held_keys_lock:
                    self.held_keys.append(key)
                pressed.append(key)
        finally:
            self.release_keys(pressed)

    def go_to(self, point: ScreenPoint) -> None:
        self.mouse.position = (point.x, point.y)

    def button(self, name: ButtonName):
        if name not in self.buttons:
            raise ValueError(f"unknown button {name!r}; use left or right")
        return self.buttons[name]

    def set_button(self, name: ButtonName, *, down: bool) -> None:
        if down == (name in self.pressed_buttons):
            return
        if down:
            self.mouse.press(self.buttons[name])
            self.pressed_buttons.add(name)
        else:
            self.mouse.release(self.buttons[name])
            self.pressed_buttons.discard(name)

    def release_keys(self, keys: list) -> None:
        with ExitStack() as releases:
            for key in keys:
                releases.callback(self.release_key, key)

    def release_key(self, key) -> None:
        self.keys.release(key)
        with self.held_keys_lock:
            if key in self.held_keys:
                self.held_keys.remove(key)
