from collections.abc import Awaitable, Callable

Ask = Callable[[str, dict], Awaitable[dict]]


class FormClosed(Exception):
    pass


def with_note(note: str | None, text: str) -> str:
    return text if note is None else f"{note}\n\n{text}"
