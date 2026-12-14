import pytest

from dexter_mcp.local import InstalledRuntime, SourceRuntime
from dexter_setup.local_server import LocalServerError


class Hooks:
    def device(self) -> str:
        return "cuda:0"


class Remote:
    pass


def test_building_a_runtime_needs_no_uv(tmp_path, monkeypatch):
    monkeypatch.delenv("UV", raising=False)
    SourceRuntime(Hooks(), None, tmp_path)
    InstalledRuntime(Hooks(), tmp_path, tmp_path, Remote())


def test_the_choice_text_names_the_missing_uv_instead_of_failing(tmp_path, monkeypatch):
    monkeypatch.delenv("UV", raising=False)
    note = InstalledRuntime(Hooks(), tmp_path, tmp_path, Remote()).describe()
    assert note.startswith("Local inference is not ready: Local inference needs the MCP to run under uv")


def test_starting_the_server_without_uv_fails_loud(tmp_path, monkeypatch):
    monkeypatch.delenv("UV", raising=False)
    with pytest.raises(LocalServerError, match="UV variable"):
        SourceRuntime(Hooks(), None, tmp_path).ensure_running(1.0, lambda waited: None)
    with pytest.raises(LocalServerError, match="UV variable"):
        InstalledRuntime(Hooks(), tmp_path, tmp_path, Remote()).ensure_running(1.0, lambda waited: None)
