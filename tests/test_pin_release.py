import hashlib
import importlib.util
import re
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
COMMIT = "0123456789abcdef0123456789abcdef01234567"
OTHER_COMMIT = "fedcba9876543210fedcba9876543210fedcba98"



def load(name: str, path: Path):
    specification = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


pin_release = load("pin_release", ROOT / "scripts" / "pin_release.py")
release_tests = load("release_tests", ROOT / "tests" / "test_release.py")
LAUNCHER = release_tests.LAUNCHER
OVERRIDDEN = release_tests.OVERRIDDEN
PLAYGROUND = release_tests.PLAYGROUND
RELEASE_URL_LINE = release_tests.RELEASE_URL_LINE
UNIVERSAL_WHEELS = release_tests.UNIVERSAL_WHEELS
VERSION_LINE = release_tests.VERSION_LINE
WINDOWS_LAUNCHER = release_tests.WINDOWS_LAUNCHER
fake_tools = release_tests.fake_tools
fake_uv = release_tests.fake_uv
mac_ref = release_tests.mac_ref
opened = release_tests.opened
start = release_tests.start
started = release_tests.started


def version() -> str:
    return VERSION_LINE.search(LAUNCHER.read_text())["version"]


def asset_names(machines=("x86_64", "aarch64")) -> list[str]:
    names = [f"{package}-{version()}-py3-none-any.whl" for package in UNIVERSAL_WHEELS.values()]
    return names + [f"dexter_linux-{version()}-py3-none-manylinux_2_39_{machine}.whl" for machine in machines]


def make_assets(folder: Path, names: list[str], salt: str = "") -> dict[str, bytes]:
    folder.mkdir(exist_ok=True)
    contents = {name: f"wheel {name} {salt}".encode() for name in names}
    for name, content in contents.items():
        (folder / name).write_bytes(content)
    return contents


def downloader(folder: Path):
    requested = []

    def download(tag: str, destination: Path) -> None:
        requested.append(tag)
        for asset in folder.iterdir():
            shutil.copy(asset, destination / asset.name)

    download.requested = requested
    return download


def resolver(commit: str = COMMIT):
    return lambda tag: commit


def unpinned_shell() -> str:
    text = release_tests.EMPTY_PIN.sub(r'\1=""', LAUNCHER.read_text())
    return release_tests.SOURCE_LINE.sub(
        'DEXTER_SOURCE="git+https://github.com/Steelman-Labs/dexter@v$DEXTER_VERSION#subdirectory=mcp"', text
    )


def unpinned_windows() -> str:
    return re.sub(r"^(    '[a-z-]+'\s+= )'.*'$", r"\1''", WINDOWS_LAUNCHER.read_text(), flags=re.MULTILINE)


def copies(folder: Path) -> tuple[Path, Path]:
    shell = folder / "run-dexter-mcp.sh"
    windows = folder / "run-dexter-mcp.ps1"
    shell.write_text(unpinned_shell())
    windows.write_text(unpinned_windows())
    return shell, windows


def pin(tmp_path: Path, names=None, salt: str = "", commit: str = COMMIT, tag: str | None = None):
    shell, windows = copies(tmp_path / "launchers")
    contents = make_assets(tmp_path / "assets", names or asset_names(), salt)
    pin_release.pin_release(tag or f"v{version()}", shell, windows, downloader(tmp_path / "assets"), resolver(commit))
    return shell, windows, contents


@pytest.fixture(autouse=True)
def launcher_folder(tmp_path):
    (tmp_path / "launchers").mkdir()


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def test_every_pin_of_both_launchers_is_the_hash_of_its_asset(tmp_path):
    shell, windows, contents = pin(tmp_path)
    text = shell.read_text()
    for prefix, package in UNIVERSAL_WHEELS.items():
        name = f"{package}-{version()}-py3-none-any.whl"
        assert f'{prefix}_WHEEL_SHA256="{sha256(contents[name])}"' in text
        windows_package = package.replace("_", "-")
        assert re.search(rf"^    '{windows_package}'\s+= '{sha256(contents[name])}'$", windows.read_text(), re.MULTILINE)
    for key, machine in (("X86_64", "x86_64"), ("AARCH64", "aarch64")):
        name = f"dexter_linux-{version()}-py3-none-manylinux_2_39_{machine}.whl"
        assert f'LINUX_{key}_WHEEL_NAME="{name}"' in text
        assert f'LINUX_{key}_WHEEL_SHA256="{sha256(contents[name])}"' in text


def test_the_mac_source_becomes_the_commit_of_the_tag(tmp_path):
    shell, _, _ = pin(tmp_path)
    assert f'DEXTER_SOURCE="git+https://github.com/Steelman-Labs/dexter@{COMMIT}#subdirectory=mcp"' in shell.read_text()
    assert "@v$DEXTER_VERSION" not in shell.read_text()


def test_only_the_pins_and_the_source_change(tmp_path):
    shell, windows, _ = pin(tmp_path)
    changed = [
        (old, new)
        for old, new in zip(unpinned_shell().splitlines(), shell.read_text().splitlines(), strict=True)
        if old != new
    ]
    assert len(changed) == 11
    changed_windows = [
        old
        for old, new in zip(unpinned_windows().splitlines(), windows.read_text().splitlines(), strict=True)
        if old != new
    ]
    assert len(changed_windows) == 6


def test_a_second_release_replaces_the_pins_of_the_first(tmp_path):
    shell, windows, _ = pin(tmp_path, salt="first")
    first = shell.read_text(), windows.read_text()
    contents = make_assets(tmp_path / "assets", asset_names(), "second")
    pin_release.pin_release(f"v{version()}", shell, windows, downloader(tmp_path / "assets"), resolver(OTHER_COMMIT))
    assert shell.read_text() != first[0]
    assert windows.read_text() != first[1]
    assert f"@{OTHER_COMMIT}#" in shell.read_text()
    assert COMMIT not in shell.read_text()
    name = asset_names()[0]
    assert sha256(contents[name]) in shell.read_text()
    assert sha256(f"wheel {name} first".encode()) not in shell.read_text()


def test_pinning_the_same_release_twice_changes_nothing(tmp_path):
    shell, windows, _ = pin(tmp_path)
    first = shell.read_text(), windows.read_text()
    pin_release.pin_release(f"v{version()}", shell, windows, downloader(tmp_path / "assets"), resolver())
    assert (shell.read_text(), windows.read_text()) == first


@pytest.mark.parametrize("missing", range(8))
def test_a_missing_asset_stops_the_script_and_leaves_the_launchers_alone(tmp_path, missing):
    names = asset_names()
    shell, windows = copies(tmp_path / "launchers")
    before = shell.read_text(), windows.read_text()
    make_assets(tmp_path / "assets", names[:missing] + names[missing + 1 :])
    with pytest.raises(SystemExit, match="expected exactly one release asset"):
        pin_release.pin_release(f"v{version()}", shell, windows, downloader(tmp_path / "assets"), resolver())
    assert (shell.read_text(), windows.read_text()) == before


def test_two_wheels_for_one_machine_stop_the_script(tmp_path):
    names = asset_names() + [f"dexter_linux-{version()}-py3-none-manylinux_2_40_x86_64.whl"]
    shell, windows = copies(tmp_path / "launchers")
    make_assets(tmp_path / "assets", names)
    with pytest.raises(SystemExit, match="manylinux_.*x86_64"):
        pin_release.pin_release(f"v{version()}", shell, windows, downloader(tmp_path / "assets"), resolver())


def test_a_tag_that_is_not_the_launcher_version_stops_the_script(tmp_path):
    shell, windows = copies(tmp_path / "launchers")
    make_assets(tmp_path / "assets", asset_names())
    with pytest.raises(SystemExit, match="is not v"):
        pin_release.pin_release("v9.9.9", shell, windows, downloader(tmp_path / "assets"), resolver())


def test_a_tag_that_does_not_resolve_to_a_commit_stops_the_script(tmp_path):
    shell, windows = copies(tmp_path / "launchers")
    make_assets(tmp_path / "assets", asset_names())
    with pytest.raises(SystemExit, match="not a full commit sha"):
        pin_release.pin_release(f"v{version()}", shell, windows, downloader(tmp_path / "assets"), resolver("v0.1.0"))


def test_a_launcher_that_lacks_a_pin_line_stops_the_script(tmp_path):
    shell, windows = copies(tmp_path / "launchers")
    shell.write_text(shell.read_text().replace('MCP_WHEEL_SHA256=""\n', ""))
    make_assets(tmp_path / "assets", asset_names())
    with pytest.raises(SystemExit, match="MCP_WHEEL_SHA256"):
        pin_release.pin_release(f"v{version()}", shell, windows, downloader(tmp_path / "assets"), resolver())


@pytest.mark.parametrize("machine", ["x86_64", "aarch64"])
def test_the_pinned_linux_launcher_installs_every_package_from_the_assets(tmp_path, machine):
    shell, _, contents = pin(tmp_path)
    text, count = RELEASE_URL_LINE.subn(f'RELEASE_URL="file://{tmp_path / "assets"}"', shell.read_text())
    assert count == 1
    shell.write_text(text)
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, system="Linux", machine=machine, opener="xdg-open")
    fake_uv(data_dir, tmp_path)
    result = start(data_dir, bin_dir, shell)
    assert (result.returncode, result.stdout) == (0, "")
    assert result.stderr.count("downloading") == len(OVERRIDDEN)
    assert opened(tmp_path) == [str(PLAYGROUND)]
    overrides = (data_dir / "linux-overrides.txt").read_text().splitlines()
    assert [line.split(" @ ")[0] for line in overrides] == OVERRIDDEN
    linux = f"dexter_linux-{version()}-py3-none-manylinux_2_39_{machine}.whl"
    assert any(line.endswith(f"/{linux}#sha256={sha256(contents[linux])}") for line in overrides)
    (arguments,) = started(tmp_path)
    assert "git" not in arguments


def test_the_pinned_mac_launcher_starts_from_the_commit(tmp_path):
    shell, _, _ = pin(tmp_path)
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path)
    fake_uv(data_dir, tmp_path)
    assert start(data_dir, bin_dir, shell).returncode == 0
    assert mac_ref(shell.read_text()) == COMMIT
    assert started(tmp_path) == [
        f"tool run --python 3.13 --from git+https://github.com/Steelman-Labs/dexter@{COMMIT}#subdirectory=mcp dexter-mcp"
    ]
