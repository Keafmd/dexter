import pytest

import dexter_client.session as session_module
from dexter_client.address import ServerAddress
from tests.client.fake_adapter import FakeAdapter
from tests.client.fake_thin import FakeThinFactory


@pytest.fixture
def fake_adapter() -> FakeAdapter:
    return FakeAdapter()


@pytest.fixture
def thin_factory(monkeypatch, fake_adapter) -> FakeThinFactory:
    factory = FakeThinFactory(fake_adapter.order)
    monkeypatch.setattr(session_module, "make_thin_session", factory)
    return factory


@pytest.fixture
def local_address() -> ServerAddress:
    return ServerAddress("ws://127.0.0.1:8765/ws", None)
