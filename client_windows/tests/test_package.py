import sys

import pytest

import dexter_windows

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="dexter_windows runs on Windows")


def test_the_package_imports():
    assert dexter_windows.__name__ == "dexter_windows"
