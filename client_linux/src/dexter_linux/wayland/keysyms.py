NAMED = {
    "alt": 0xFFE9,
    "alt_l": 0xFFE9,
    "alt_r": 0xFFEA,
    "alt_gr": 0xFE03,
    "backspace": 0xFF08,
    "caps_lock": 0xFFE5,
    "cmd": 0xFFEB,
    "cmd_l": 0xFFEB,
    "cmd_r": 0xFFEC,
    "ctrl": 0xFFE3,
    "ctrl_l": 0xFFE3,
    "ctrl_r": 0xFFE4,
    "delete": 0xFFFF,
    "down": 0xFF54,
    "end": 0xFF57,
    "enter": 0xFF0D,
    "esc": 0xFF1B,
    "home": 0xFF50,
    "insert": 0xFF63,
    "left": 0xFF51,
    "menu": 0xFF67,
    "page_down": 0xFF56,
    "page_up": 0xFF55,
    "right": 0xFF53,
    "shift": 0xFFE1,
    "shift_l": 0xFFE1,
    "shift_r": 0xFFE2,
    "space": 0x20,
    "tab": 0xFF09,
    "up": 0xFF52,
}
FUNCTION_KEYS = {f"f{number}": 0xFFBD + number for number in range(1, 21)}
CHARACTER_NAMED = {"\n": 0xFF0D, "\t": 0xFF09}
UNICODE_KEYSYM_BASE = 0x01000000
FIRST_PRINTABLE = 0x20
LAST_ASCII_PRINTABLE = 0x7E
FIRST_LATIN1_PRINTABLE = 0xA0
LAST_LATIN1 = 0xFF


def keysym_for_character(character: str) -> int:
    if len(character) != 1:
        raise ValueError(f"expected one character, got {character!r}")
    if character in CHARACTER_NAMED:
        return CHARACTER_NAMED[character]
    code = ord(character)
    if code < FIRST_PRINTABLE or LAST_ASCII_PRINTABLE < code < FIRST_LATIN1_PRINTABLE:
        raise ValueError(f"cannot type control character {code:#x}")
    if code <= LAST_ASCII_PRINTABLE or code <= LAST_LATIN1:
        return code
    return UNICODE_KEYSYM_BASE + code


def keysym_for_key(name: str) -> int:
    if name in NAMED:
        return NAMED[name]
    if name in FUNCTION_KEYS:
        return FUNCTION_KEYS[name]
    if len(name) == 1:
        return keysym_for_character(name)
    raise ValueError(f"unknown key {name!r}; use a pynput Key name or one character")
