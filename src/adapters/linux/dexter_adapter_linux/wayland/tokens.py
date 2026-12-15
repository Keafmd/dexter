from typing import Protocol, runtime_checkable


@runtime_checkable
class RestoreTokenStore(Protocol):
    def load(self) -> str | None: ...

    def replace(self, token: str) -> None: ...

    def clear(self) -> None: ...


class MemoryTokenStore:
    def __init__(self) -> None:
        self.token: str | None = None

    def load(self) -> str | None:
        return self.token

    def replace(self, token: str) -> None:
        if not token:
            raise ValueError("a restore token cannot be empty")
        self.token = token

    def clear(self) -> None:
        self.token = None

    def __repr__(self) -> str:
        return "MemoryTokenStore()"
