from threading import Event

import pytest

from dexter_client.actions import (
    DEFAULT_POINTER_TIMEOUT_S,
    MAX_CLICK_COUNT,
    MAX_POINTER_TIMEOUT_S,
    MAX_WAIT_S,
    Change,
    Click,
    Controls,
    Drag,
    Key,
    Move,
    Pointer,
    Scroll,
    Type,
    Wait,
)
from tests.client.fake_desktop import FakeDesktop
from tests.client.fake_thin import FakeThin
from vla_client.screen import ScreenPoint
from vla_client.session import EndRule, Phase, PointerHow, SessionState
from vla_protocol import Rect


@pytest.fixture
def controls():
    desktop = FakeDesktop()
    thin = FakeThin(desktop, [])
    thin.set_state(SessionState(Phase.READY))
    return Controls(thin, desktop)


def test_the_pointer_defaults_match_the_tool_contract():
    pointer = Pointer("Click Save", 7)
    assert pointer.timeout_s == DEFAULT_POINTER_TIMEOUT_S == 15.0
    assert pointer.end is EndRule.RELEASE
    assert pointer.id is None
    assert Pointer("Click Save", Rect(0, 0, 10, 10), id="save").id == "save"


@pytest.mark.parametrize("timeout_s", [0, -1, MAX_POINTER_TIMEOUT_S + 1])
def test_a_pointer_timeout_outside_the_range_is_refused(timeout_s):
    with pytest.raises(ValueError, match="timeout_s"):
        Pointer("Click", 1, timeout_s)


def test_the_pointer_timeout_range_includes_its_upper_end():
    assert Pointer("Click", 1, MAX_POINTER_TIMEOUT_S).timeout_s == MAX_POINTER_TIMEOUT_S


@pytest.mark.parametrize("instruction", ["", "   "])
def test_an_empty_instruction_is_refused(instruction):
    with pytest.raises(ValueError, match="instruction"):
        Pointer(instruction, 1)


@pytest.mark.parametrize("view", [None, "7", 1.5, True])
def test_a_view_is_a_window_number_or_a_rectangle(view):
    with pytest.raises(TypeError, match="view"):
        Pointer("Click", view)


@pytest.mark.parametrize("count", [0, MAX_CLICK_COUNT + 1])
def test_a_click_count_outside_the_range_is_refused(count):
    with pytest.raises(ValueError, match="count"):
        Click(ScreenPoint(1, 1), "left", count)


def test_a_click_button_must_be_left_or_right():
    with pytest.raises(ValueError, match="button"):
        Click(ScreenPoint(1, 1), "middle")


@pytest.mark.parametrize("seconds", [-0.1, MAX_WAIT_S + 0.1])
def test_a_wait_outside_the_range_is_refused(seconds):
    with pytest.raises(ValueError, match="seconds"):
        Wait(seconds)


@pytest.mark.parametrize("keys", [[], [""], "enter"])
def test_keys_are_a_nonempty_list_of_names(keys):
    with pytest.raises((ValueError, TypeError), match="keys"):
        Key(keys)


def test_keys_become_a_tuple_so_the_action_stays_hashable():
    assert Key(["cmd", "a"]).keys == ("cmd", "a")
    hash(Key(["cmd", "a"]))


@pytest.mark.parametrize("id_", ["", 5])
def test_an_id_is_a_nonempty_string(id_):
    with pytest.raises((ValueError, TypeError), match="id"):
        Type("a", id=id_)


def test_a_change_needs_an_id_on_every_action_it_sets():
    with pytest.raises(ValueError, match="id"):
        Change(set=(Type("a"),))
    assert Change(set=(Type("a", id="s1"),)).set[0].id == "s1"
    assert not Change()
    assert Change(remove=("s1",))


def test_a_change_refuses_two_actions_with_one_id():
    with pytest.raises(ValueError, match="same id"):
        Change(set=(Type("a", id="s1"), Type("b", id="s1")))


def test_a_pointer_plays_through_the_session_with_its_timeout_and_end_rule(controls):
    end = Pointer("Click Save", 7, 9, EndRule.STATUS).run(controls, Event())
    assert end.how is PointerHow.RELEASED
    assert controls.session.calls == ["pointer:Click Save:7:9"]
    assert controls.session.end_rules == [EndRule.STATUS]


def test_raw_actions_play_through_the_desktop_with_the_stop_signal(controls):
    stopped = Event()
    Click(ScreenPoint(10, 20), "right", 2).run(controls, stopped)
    Move(ScreenPoint(5, 6)).run(controls, stopped)
    Drag(ScreenPoint(0, 0), ScreenPoint(10, 0)).run(controls, stopped)
    events = controls.desktop.events
    assert ("down", "right", 2) in events
    assert ("move", ScreenPoint(5, 6)) in events
    assert events[-1] == ("up", "left", ScreenPoint(10, 0))
    assert controls.desktop.held_buttons == []


def test_keys_text_and_scroll_play_through_the_session(controls):
    stopped = Event()
    Key(["cmd", "a"]).run(controls, stopped)
    Type("hi").run(controls, stopped)
    Scroll(ScreenPoint(3, 4), -2).run(controls, stopped)
    assert controls.session.calls == ["keys:cmd+a", "type:hi", "scroll:-2 at (3, 4)"]


def test_a_wait_ends_early_when_stopped(controls):
    stopped = Event()
    stopped.set()
    assert Wait(10).run(controls, stopped) is None
