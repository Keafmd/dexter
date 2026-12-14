import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import x11_support
from x11_support import pointer_mask, recorder, require_display, wait_until, x11

from vla_client.screen import MouseCommand, ScreenPoint

CONTROL_L = 0xFFE3
LEFT_BUTTON = 1
RIGHT_BUTTON = 3
SCROLL_UP = 4
SCROLL_DOWN = 5


@pytest.fixture
def desktop():
    require_display()
    return x11("desktop").X11Desktop()


def command(x: int, y: int, *, left=False, right=False, scroll=0) -> MouseCommand:
    return MouseCommand(ScreenPoint(x, y), left, right, scroll)


def test_a_move_puts_the_pointer_on_the_point(desktop):
    desktop.move(ScreenPoint(300, 250), threading.Event())

    assert desktop.position() == ScreenPoint(300, 250)


def test_a_move_after_a_stop_does_nothing(desktop):
    desktop.move(ScreenPoint(10, 10), threading.Event())
    stopped = threading.Event()
    stopped.set()

    desktop.move(ScreenPoint(300, 250), stopped)

    assert desktop.position() == ScreenPoint(10, 10)


def test_a_command_moves_presses_and_releases_the_left_button(desktop):
    with recorder() as shown:
        desktop.apply(command(200, 180, left=True))
        desktop.apply(command(220, 190, left=True))
        desktop.apply(command(220, 190))
        wait_until(lambda: shown.of_kind("up"), "the button release")

    assert [(e[0], e[3]) for e in shown.snapshot() if e[0] != "motion"] == [("down", LEFT_BUTTON), ("up", LEFT_BUTTON)]
    assert shown.of_kind("down")[0][1:3] == (200, 180)
    assert shown.of_kind("up")[0][1:3] == (220, 190)


def test_a_command_presses_the_right_button(desktop):
    with recorder() as shown:
        desktop.apply(command(200, 180, right=True))
        desktop.apply(command(200, 180))
        wait_until(lambda: shown.of_kind("up"), "the button release")

    assert [e[3] for e in shown.of_kind("down")] == [RIGHT_BUTTON]


def test_a_command_holds_a_button_only_once_across_repeated_commands(desktop):
    with recorder() as shown:
        for _ in range(3):
            desktop.apply(command(200, 180, left=True))
        desktop.apply(command(200, 180))
        wait_until(lambda: shown.of_kind("up"), "the button release")

    assert len(shown.of_kind("down")) == 1
    assert len(shown.of_kind("up")) == 1


@pytest.mark.parametrize(("ticks", "button", "presses"), [(2, SCROLL_UP, 2), (-3, SCROLL_DOWN, 3)])
def test_scroll_ticks_press_the_wheel_buttons(desktop, ticks, button, presses):
    with recorder() as shown:
        desktop.apply(command(200, 180, scroll=ticks))
        wait_until(lambda: len(shown.of_kind("up")) >= presses, "the wheel releases")

    assert [e[3] for e in shown.of_kind("down")] == [button] * presses


def test_release_all_lets_go_of_a_held_button(desktop):
    with recorder() as shown:
        desktop.apply(command(200, 180, left=True))
        desktop.release_all()
        wait_until(lambda: shown.of_kind("up"), "the button release")

    assert pointer_mask() & x11_support.BUTTON_MASK == 0


def test_typed_text_reaches_the_focused_window(desktop):
    with recorder() as shown:
        shown.focus()
        desktop.type_text("ab", threading.Event())
        wait_until(lambda: len(shown.of_kind("key_up")) >= 2, "the typed keys")

    assert [e[1] for e in shown.of_kind("key_down")] == [ord("a"), ord("b")]


def test_a_capital_letter_is_typed_with_shift_held(desktop):
    with recorder() as shown:
        shown.focus()
        desktop.type_text("A", threading.Event())
        wait_until(lambda: shown.of_kind("key_up"), "the typed key")

    assert [e[1] for e in shown.of_kind("key_down")] == [ord("A")]


def test_typing_stops_when_asked_to(desktop):
    stopped = threading.Event()
    stopped.set()
    with recorder() as shown:
        shown.focus()
        desktop.type_text("abc", stopped)
        shown.display.sync()
        shown.display.flush()
        events = shown.snapshot()

    assert events == []


class RefusingKeyboard:

    class InvalidCharacterException(Exception):
        pass

    def __init__(self, refuses: str) -> None:
        self.refuses = refuses
        self.typed = []

    def type(self, character: str) -> None:
        if character == self.refuses:
            raise self.InvalidCharacterException(0, character)
        self.typed.append(character)


def test_a_character_the_keyboard_cannot_type_names_its_position(desktop):
    desktop.keys = RefusingKeyboard("c")

    with pytest.raises(ValueError, match="cannot type 'c' at position 2"):
        desktop.type_text("abc", threading.Event())

    assert desktop.keys.typed == ["a", "b"]


def test_keys_go_down_in_order_and_up_in_reverse(desktop):
    with recorder() as shown:
        shown.focus()
        desktop.press_keys(["ctrl", "a"], threading.Event())
        wait_until(lambda: len(shown.of_kind("key_up")) >= 2, "the key releases")

    assert [(e[0], e[1]) for e in shown.snapshot()] == [
        ("key_down", CONTROL_L),
        ("key_down", ord("a")),
        ("key_up", ord("a")),
        ("key_up", CONTROL_L),
    ]


def test_an_unknown_key_name_is_refused(desktop):
    with pytest.raises(ValueError, match="unknown key"):
        desktop.press_keys(["ctrl", "nonsense"], threading.Event())


def test_no_keys_are_refused(desktop):
    with pytest.raises(ValueError, match="no keys"):
        desktop.press_keys([], threading.Event())


def test_keys_after_a_stop_are_not_pressed(desktop):
    stopped = threading.Event()
    stopped.set()
    with recorder() as shown:
        shown.focus()
        desktop.press_keys(["a"], stopped)
        shown.display.sync()
        events = shown.snapshot()

    assert events == []
