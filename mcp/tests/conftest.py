import keyring
import pytest
from fake_platform import FakePlatform
from fake_thin import FakeThinFactory
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

import dexter_client.session as session_module
from dexter_client import ServerAddress, SessionHolder
from dexter_mcp.tools import SessionTools

from .support import PluginDesktop

ADDRESS = ServerAddress("ws://127.0.0.1:8765/ws", None)


class MemoryKeyring(KeyringBackend):
    priority = 1

    def __init__(self) -> None:
        super().__init__()
        self.items: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.items.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.items[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        if (service, username) not in self.items:
            raise PasswordDeleteError(username)
        del self.items[(service, username)]


@pytest.fixture(autouse=True)
def memory_keyring():
    real = keyring.get_keyring()
    memory = MemoryKeyring()
    keyring.set_keyring(memory)
    try:
        yield memory
    finally:
        keyring.set_keyring(real)


@pytest.fixture
def desktop() -> PluginDesktop:
    return PluginDesktop()


@pytest.fixture
def platform(desktop) -> FakePlatform:
    return FakePlatform(desktop=desktop)


@pytest.fixture
def thin_factory(monkeypatch, platform) -> FakeThinFactory:
    factory = FakeThinFactory(platform.order)
    monkeypatch.setattr(session_module, "make_thin_session", factory)
    return factory


@pytest.fixture
def holder(platform, thin_factory):
    session_holder = SessionHolder(platform, ADDRESS)
    yield session_holder
    session_holder.close()


@pytest.fixture
def closed_counts() -> list[int]:
    return []


@pytest.fixture
def tools(holder, closed_counts) -> SessionTools:
    return SessionTools(holder, lambda result: closed_counts.append(result.pointers_played))
