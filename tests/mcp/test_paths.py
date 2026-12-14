from pathlib import Path

import pytest

from dexter_mcp.paths import app_support_dir, logs_dir

HOME = Path("/home/ada")


def test_the_mac_folders():
    assert app_support_dir("darwin", {}, HOME) == HOME / "Library" / "Application Support" / "Dexter"
    assert logs_dir("darwin", {}, HOME) == HOME / "Library" / "Logs" / "Dexter"


def test_the_windows_folders_live_under_the_local_app_data():
    environ = {"LOCALAPPDATA": "C:/Users/ada/AppData/Local"}
    assert app_support_dir("win32", environ, HOME) == Path("C:/Users/ada/AppData/Local/Dexter")
    assert logs_dir("win32", environ, HOME) == Path("C:/Users/ada/AppData/Local/Dexter/Logs")


def test_an_unset_local_app_data_raises():
    with pytest.raises(RuntimeError, match="LOCALAPPDATA"):
        app_support_dir("win32", {}, HOME)
    with pytest.raises(RuntimeError, match="LOCALAPPDATA"):
        logs_dir("win32", {"LOCALAPPDATA": ""}, HOME)


def test_the_linux_folders_follow_the_xdg_variables_or_the_home():
    assert app_support_dir("linux", {}, HOME) == HOME / ".local" / "share" / "dexter"
    assert logs_dir("linux", {}, HOME) == HOME / ".local" / "state" / "dexter" / "logs"
    environ = {"XDG_DATA_HOME": "/data", "XDG_STATE_HOME": "/state"}
    assert app_support_dir("linux", environ, HOME) == Path("/data/dexter")
    assert logs_dir("linux", environ, HOME) == Path("/state/dexter/logs")
