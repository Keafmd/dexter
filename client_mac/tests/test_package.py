import sys

import pytest

import dexter_mac

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="dexter_mac runs on macOS")


def test_the_package_imports():
    assert dexter_mac.__name__ == "dexter_mac"
