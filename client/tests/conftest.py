import pytest
from fake_platform import FakePlatform
from fake_thin import FakeThinFactory

import dexter_client.session as session_module
from dexter_client.address import ServerAddress


@pytest.fixture
def fake_platform() -> FakePlatform:
    return FakePlatform()


@pytest.fixture
def thin_factory(monkeypatch, fake_platform) -> FakeThinFactory:
    factory = FakeThinFactory(fake_platform.order)
    monkeypatch.setattr(session_module, "make_thin_session", factory)
    return factory


@pytest.fixture
def local_address() -> ServerAddress:
    return ServerAddress("ws://127.0.0.1:8765/ws", None)
