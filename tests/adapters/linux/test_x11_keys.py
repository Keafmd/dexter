import importlib

import pytest


def keys():
    return importlib.import_module("dexter_adapter_linux.x11.keys")


def keysyms():
    return importlib.import_module("dexter_adapter_linux.keysyms")


def wayland_keysyms():
    return importlib.import_module("dexter_adapter_linux.wayland.keysyms")


RETURN = 0xFF0D
SHIFT_L = 0xFFE1


def keyboard():
    return keys().KeyMap(
        8,
        [
            (0xFF1B, 0, 0xFF1B, 0),
            (ord("a"), ord("A"), ord("a"), ord("A")),
            (ord("1"), ord("!"), ord("1"), ord("!")),
            (SHIFT_L, 0, SHIFT_L, 0),
            (0, 0, 0, 0),
            (ord("b"), ord("B"), 0, 0),
            (0, 0, 0, 0),
        ],
    )


@pytest.mark.parametrize(
    ("name", "keysym"),
    [
        ("enter", RETURN),
        ("tab", 0xFF09),
        ("esc", 0xFF1B),
        ("space", 0x20),
        ("backspace", 0xFF08),
        ("delete", 0xFFFF),
        ("up", 0xFF52),
        ("page_down", 0xFF56),
        ("shift", SHIFT_L),
        ("ctrl", 0xFFE3),
        ("alt", 0xFFE9),
        ("cmd", 0xFFEB),
        ("f1", 0xFFBE),
        ("f20", 0xFFD1),
        ("a", ord("a")),
        ("A", ord("A")),
        ("é", 0xE9),
        ("€", 0x010020AC),
    ],
)
def test_a_key_name_resolves_to_its_keysym(name, keysym):
    assert keys().resolve_keys([name]) == [keysym]


def test_every_pynput_key_name_resolves():
    names = [*keysyms().NAMED, *keysyms().FUNCTION_KEYS]

    assert len(keys().resolve_keys(names)) == len(names)


def test_the_wayland_keysym_module_shares_the_table():
    assert wayland_keysyms().keysym_for_key is keysyms().keysym_for_key


def test_an_unknown_key_name_is_refused():
    with pytest.raises(ValueError, match="unknown key 'nonsense'; use a key name or one character"):
        keys().resolve_keys(["nonsense"])


def test_no_keys_are_refused():
    with pytest.raises(ValueError, match="no keys given"):
        keys().resolve_keys([])


def test_a_key_on_the_base_level_needs_no_shift():
    assert keyboard().find(ord("a")) == keys().Binding(9, shifted=False)


def test_a_key_on_the_shift_level_needs_shift():
    assert keyboard().find(ord("A")) == keys().Binding(9, shifted=True)
    assert keyboard().find(ord("!")) == keys().Binding(10, shifted=True)


def test_a_keysym_off_the_two_lower_levels_is_not_found():
    assert keyboard().find(0x20AC) is None


def test_the_base_level_wins_over_the_shift_level():
    keymap = keys().KeyMap(8, [(ord("A"), ord("a")), (ord("a"), ord("A"))])

    assert keymap.find(ord("a")) == keys().Binding(9, shifted=False)
    assert keymap.find(ord("A")) == keys().Binding(8, shifted=False)


def test_the_first_empty_keycode_is_spare():
    assert keyboard().spare_keycode() == 12


def test_a_full_keyboard_has_no_spare_keycode():
    assert keys().KeyMap(8, [(ord("a"), 0)]).spare_keycode() is None


def test_a_character_resolves_to_a_keysym_with_its_position_on_failure():
    assert keys().character_keysym("\n", 0) == RETURN
    with pytest.raises(ValueError, match="cannot type '\\\\x07' at position 3; the 3 characters before it were typed"):
        keys().character_keysym("\a", 3)
