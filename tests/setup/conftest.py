import keyring
import pytest

from tests.setup import setup_fakes as fakes


@pytest.fixture(autouse=True)
def memory_keyring():
    real = keyring.get_keyring()
    memory = fakes.MemoryKeyring()
    keyring.set_keyring(memory)
    try:
        yield memory
    finally:
        keyring.set_keyring(real)


@pytest.fixture
def hooks():
    return fakes.FakeHooks()


@pytest.fixture
def make_hooks():
    return fakes.FakeHooks


@pytest.fixture
def probes():
    return fakes.Probes


@pytest.fixture
def log_files():
    return fakes.log_files
