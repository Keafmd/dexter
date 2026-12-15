import sys

import pytest

import dexter_adapter_mac

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="dexter_adapter_mac runs on macOS")


def test_the_package_imports():
    assert dexter_adapter_mac.__name__ == "dexter_adapter_mac"
