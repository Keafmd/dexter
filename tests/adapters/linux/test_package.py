import sys

import pytest

import dexter_adapter_linux


def test_importing_the_package_loads_no_backend():
    assert "dexter_adapter_linux.x11" not in sys.modules
    assert "dexter_adapter_linux.wayland" not in sys.modules


def test_the_package_exports_both_adapters():
    assert dexter_adapter_linux.__all__ == ["WaylandAdapter", "X11Adapter"]


def test_an_unknown_name_raises_attribute_error():
    with pytest.raises(AttributeError, match="Nothing"):
        dexter_adapter_linux.__getattr__("Nothing")
