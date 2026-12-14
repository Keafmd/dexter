import importlib.util
from pathlib import Path

import keyring
import pytest

spec = importlib.util.spec_from_file_location("dexter_setup_test_fakes", Path(__file__).with_name("fakes.py"))
fakes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fakes)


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
