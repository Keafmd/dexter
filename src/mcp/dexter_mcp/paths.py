import os
import sys
from collections.abc import Mapping
from pathlib import Path

APP_NAME = "Dexter"
LOCAL_APP_DATA_VARIABLE = "LOCALAPPDATA"
XDG_DATA_VARIABLE = "XDG_DATA_HOME"
XDG_STATE_VARIABLE = "XDG_STATE_HOME"


def local_app_data(environ: Mapping[str, str]) -> Path:
    value = environ.get(LOCAL_APP_DATA_VARIABLE)
    if not value:
        raise RuntimeError(f"{LOCAL_APP_DATA_VARIABLE} is not set, so Dexter has no folder for its files")
    return Path(value) / APP_NAME


def xdg_home(environ: Mapping[str, str], variable: str, default: tuple[str, ...], home: Path) -> Path:
    value = environ.get(variable)
    return (Path(value) if value else home.joinpath(*default)) / APP_NAME.lower()


def app_support_dir(system: str = sys.platform, environ: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    home = Path.home() if home is None else home
    if system == "darwin":
        return home / "Library" / "Application Support" / APP_NAME
    if system == "win32":
        return local_app_data(environ)
    return xdg_home(environ, XDG_DATA_VARIABLE, (".local", "share"), home)


def logs_dir(system: str = sys.platform, environ: Mapping[str, str] = os.environ, home: Path | None = None) -> Path:
    home = Path.home() if home is None else home
    if system == "darwin":
        return home / "Library" / "Logs" / APP_NAME
    if system == "win32":
        return local_app_data(environ) / "Logs"
    return xdg_home(environ, XDG_STATE_VARIABLE, (".local", "state"), home) / "logs"
