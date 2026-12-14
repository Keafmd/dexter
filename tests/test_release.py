import hashlib
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import anyio
import pytest
from mcp.client.stdio import stdio_client

from mcp import ClientSession, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent

PLUGIN = ROOT / "plugin"
PLUGIN_WINDOWS = ROOT / "plugin-windows"
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"
ENTRIES = {"dexter": PLUGIN, "dexter-windows": PLUGIN_WINDOWS}


def load(path: Path) -> dict:
    return json.loads(path.read_text())


def test_the_marketplace_lists_both_plugins_with_their_folders():
    marketplace = load(MARKETPLACE)
    assert marketplace["name"] == "dexter"
    entries = {entry["name"]: entry["source"] for entry in marketplace["plugins"]}
    assert entries == {"dexter": "./plugin", "dexter-windows": "./plugin-windows"}
    for name, folder in ENTRIES.items():
        assert (ROOT / entries[name]).resolve() == folder


def test_every_manifest_has_its_entry_name_and_one_shared_version():
    versions = {load(ROOT / "package.json")["version"]}
    for name, folder in ENTRIES.items():
        claude = load(folder / ".claude-plugin" / "plugin.json")
        codex = load(folder / "plugin.json")
        assert claude["name"] == codex["name"] == name
        versions |= {claude["version"], codex["version"]}
    assert len(versions) == 1


def test_the_pi_package_points_at_the_skill():
    skills = load(ROOT / "package.json")["pi"]["skills"]
    assert skills == ["./plugin/skills"]
    assert (ROOT / skills[0] / "plan-with-the-vla" / "SKILL.md").is_file()


def test_the_codex_mcp_runs_the_launcher_with_the_data_folder_and_the_plugin_folder():
    server = load(PLUGIN / "mcp.json")["mcpServers"]["dexter"]
    assert server == {
        "type": "stdio",
        "command": "sh",
        "args": [
            "${PLUGIN_ROOT}/bin/run-dexter-mcp.sh",
            "${PLUGIN_DATA}",
            "${PLUGIN_ROOT}",
        ],
    }
    assert (PLUGIN / "bin" / "run-dexter-mcp.sh").is_file()
    assert not (PLUGIN / "bin" / "run-dexter-mcp-in-data-folder.sh").exists()


WINDOWS_FLAGS = ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File"]


def test_the_windows_plugin_starts_powershell_with_the_launcher_for_each_host():
    claude = load(PLUGIN_WINDOWS / ".mcp.json")["mcpServers"]["dexter"]
    codex = load(PLUGIN_WINDOWS / "mcp.json")["mcpServers"]["dexter"]
    assert claude == {
        "command": "powershell.exe",
        "args": [
            *WINDOWS_FLAGS,
            "${CLAUDE_PLUGIN_ROOT}/bin/run-dexter-mcp.ps1",
            "${CLAUDE_PLUGIN_DATA}",
            "${CLAUDE_PLUGIN_ROOT}",
        ],
    }
    assert codex == {
        "type": "stdio",
        "command": "powershell.exe",
        "args": [
            *WINDOWS_FLAGS,
            "${PLUGIN_ROOT}/bin/run-dexter-mcp.ps1",
            "${PLUGIN_DATA}",
            "${PLUGIN_ROOT}",
        ],
    }
    assert (PLUGIN_WINDOWS / "bin" / "run-dexter-mcp.ps1").is_file()


def test_both_plugins_ship_the_same_playground_and_skill():
    assert (PLUGIN_WINDOWS / "playground.html").read_bytes() == (PLUGIN / "playground.html").read_bytes()
    skill = Path("skills") / "plan-with-the-vla" / "SKILL.md"
    assert (PLUGIN_WINDOWS / skill).read_bytes() == (PLUGIN / skill).read_bytes()


PLUGIN_DIR = ROOT / "plugin"
LAUNCHER = PLUGIN_DIR / "bin" / "run-dexter-mcp.sh"
WINDOWS_LAUNCHER = PLUGIN_WINDOWS / "bin" / "run-dexter-mcp.ps1"
PLAYGROUND = PLUGIN_DIR / "playground.html"
UV_VERSION_LINE = re.compile(r"^UV_VERSION=(?P<version>\S+)$", re.MULTILINE)
VERSION_LINE = re.compile(r"^DEXTER_VERSION=(?P<version>\S+)$", re.MULTILINE)
SOURCE_LINE = re.compile(
    r'^DEXTER_SOURCE="git\+https://github\.com/Steelman-Labs/dexter@(?P<ref>v\$DEXTER_VERSION|[0-9a-f]{40})#subdirectory=mcp"$',
    re.MULTILINE,
)
RELEASE_URL_LINE = re.compile(
    r'^RELEASE_URL="https://github\.com/Steelman-Labs/dexter/releases/download/v\$DEXTER_VERSION"$',
    re.MULTILINE,
)
WINDOWS_VERSION_LINE = re.compile(r"^\$DexterVersion = '(?P<version>[^']+)'$", re.MULTILINE)
CLEAN_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
FIRST_START_WITHIN_S = 600.0
TOOLS = ["act", "close", "setup"]
UV_SHA256 = {
    "aarch64-apple-darwin": "9e859ab62a9ad9a37ad8f33bb6982fd1529f1d6cd166355b77eb30fec703a5e5",
    "x86_64-apple-darwin": "3d03adbdd9f943190a6cc21042396d084f5389a2f2fdeea947616ed8f39d90f5",
    "x86_64-unknown-linux-gnu": "f5721ccf97321af0b405ca7d615a830a332848e3dfb293bcd93e95c829ab37a9",
    "aarch64-unknown-linux-gnu": "0fde2c32458c8679c6abfd391a99a3c313527d777859ac2331aa9882bff0aa9e",
    "x86_64-pc-windows-msvc": "b656d0fee47bfac6d2656743c74131b248aaadcfa7359fa0b0c05b07d8ed576a",
    "aarch64-pc-windows-msvc": "c01879cbb34ff21add63abe9a3ff44ce164eebf630b559b9a0fc3776604a86b9",
}


def test_the_plugin_starts_its_mcp_through_the_launcher():
    server = load(PLUGIN / ".mcp.json")["mcpServers"]["dexter"]
    assert server == {
        "command": "sh",
        "args": [
            "${CLAUDE_PLUGIN_ROOT}/bin/run-dexter-mcp.sh",
            "${CLAUDE_PLUGIN_DATA}",
            "${CLAUDE_PLUGIN_ROOT}",
        ],
    }


def test_the_launchers_install_the_release_of_the_plugin_version():
    plugin_version = load(PLUGIN / ".claude-plugin" / "plugin.json")["version"]
    mcp_version = tomllib.loads((ROOT / "mcp" / "pyproject.toml").read_text())["project"]["version"]
    shell_version = VERSION_LINE.search(LAUNCHER.read_text())["version"]
    windows_version = WINDOWS_VERSION_LINE.search(WINDOWS_LAUNCHER.read_text())["version"]
    assert shell_version == windows_version == plugin_version == mcp_version
    assert SOURCE_LINE.search(LAUNCHER.read_text())
    assert RELEASE_URL_LINE.search(LAUNCHER.read_text())


def test_every_launcher_pins_the_uv_download_by_sha256():
    shell = LAUNCHER.read_text()
    windows = WINDOWS_LAUNCHER.read_text()
    for target, sha256 in UV_SHA256.items():
        text = windows if "windows" in target else shell
        assert target in text
        assert sha256 in text
    assert UV_VERSION_LINE.search(shell)["version"] == re.search(r"^\$UvVersion = '([^']+)'$", windows, re.MULTILINE)[1]


def test_the_launcher_refuses_a_missing_data_folder():
    result = subprocess.run(["sh", str(LAUNCHER)], capture_output=True, text=True, check=False)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "plugin data folder" in result.stderr


def test_the_launcher_refuses_a_missing_plugin_folder(tmp_path):
    result = subprocess.run(
        ["sh", str(LAUNCHER), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert "plugin folder" in result.stderr


def test_the_plugin_ships_the_playground_page():
    assert "<title>Dexter-1 playground</title>" in PLAYGROUND.read_text()


def fake_tools(
    folder: Path,
    system: str = "Darwin",
    machine: str = "arm64",
    opener: str = "open",
    exit_code: int = 0,
    open_seconds: float = 0,
) -> Path:
    bin_dir = folder / "fake-bin"
    bin_dir.mkdir()
    open_command = bin_dir / opener
    open_command.write_text(f'#!/bin/sh\nsleep {open_seconds}\necho "$@" >> "{folder}/opened"\nexit {exit_code}\n')
    open_command.chmod(0o755)
    uname = bin_dir / "uname"
    uname.write_text(f'#!/bin/sh\ncase "$1" in -s) echo {system};; -m) echo {machine};; *) exit 1;; esac\n')
    uname.chmod(0o755)
    return bin_dir


def fake_uv(data_dir: Path, folder: Path) -> None:
    uv_dir = data_dir / f"uv-{UV_VERSION_LINE.search(LAUNCHER.read_text())['version']}"
    uv_dir.mkdir(parents=True)
    uv = uv_dir / "uv"
    uv.write_text(f'#!/bin/sh\necho "$@" >> "{folder}/started"\n')
    uv.chmod(0o755)


def environment(data_dir: Path, bin_dir: Path) -> dict[str, str]:
    return {"HOME": str(data_dir.parent), "PATH": f"{bin_dir}:{CLEAN_PATH}"}


def start(data_dir: Path, bin_dir: Path, launcher: Path = LAUNCHER) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(launcher), str(data_dir), str(PLUGIN_DIR)],
        capture_output=True,
        text=True,
        check=False,
        env=environment(data_dir, bin_dir),
    )


def started(folder: Path) -> list[str]:
    return (folder / "started").read_text().splitlines()


def opened(folder: Path) -> list[str]:
    path = folder / "opened"
    return path.read_text().splitlines() if path.exists() else []


def test_the_first_start_opens_the_playground_once(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path)
    fake_uv(data_dir, tmp_path)
    first = start(data_dir, bin_dir)
    second = start(data_dir, bin_dir)
    assert (first.returncode, first.stdout, second.returncode, second.stdout) == (
        0,
        "",
        0,
        "",
    )
    assert first.stderr == second.stderr == ""
    assert opened(tmp_path) == [str(PLAYGROUND)]
    assert (data_dir / "playground-opened").exists()
    assert len(started(tmp_path)) == 2


def test_a_failed_open_reports_the_page_once_and_never_tries_again(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, exit_code=1)
    fake_uv(data_dir, tmp_path)
    first = start(data_dir, bin_dir)
    second = start(data_dir, bin_dir)
    assert (first.returncode, first.stdout, second.returncode, second.stdout) == (
        0,
        "",
        0,
        "",
    )
    assert first.stderr.count(str(PLAYGROUND)) == 1
    assert second.stderr == ""
    assert opened(tmp_path) == [str(PLAYGROUND)]
    assert (data_dir / "playground-opened").exists()
    assert len(started(tmp_path)) == 2


def test_an_existing_marker_from_an_earlier_version_keeps_the_page_closed(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path)
    fake_uv(data_dir, tmp_path)
    (data_dir / "playground-opened").write_text("")
    result = start(data_dir, bin_dir)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert opened(tmp_path) == []


def test_an_upgrade_keeps_the_marker_and_the_page_closed(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path)
    fake_uv(data_dir, tmp_path)
    assert start(data_dir, bin_dir).returncode == 0
    old_uv = UV_VERSION_LINE.search(LAUNCHER.read_text())["version"]
    upgraded = tmp_path / "upgraded.sh"
    text = VERSION_LINE.sub("DEXTER_VERSION=9.9.9", LAUNCHER.read_text())
    text = UV_VERSION_LINE.sub("UV_VERSION=9.9.8", text)
    upgraded.write_text(text)
    (data_dir / "uv-9.9.8").mkdir()
    shutil.copy(data_dir / f"uv-{old_uv}" / "uv", data_dir / "uv-9.9.8" / "uv")
    result = start(data_dir, bin_dir, upgraded)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
    assert opened(tmp_path) == [str(PLAYGROUND)]
    assert len(started(tmp_path)) == 2


def test_simultaneous_first_launches_open_the_playground_once(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, open_seconds=0.5)
    fake_uv(data_dir, tmp_path)
    processes = [
        subprocess.Popen(
            ["sh", str(LAUNCHER), str(data_dir), str(PLUGIN_DIR)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=environment(data_dir, bin_dir),
        )
        for _ in range(8)
    ]
    results = [process.communicate() for process in processes]
    assert [process.returncode for process in processes] == [0] * 8
    assert [out for out, _ in results] == [""] * 8
    assert opened(tmp_path) == [str(PLAYGROUND)]
    assert len(started(tmp_path)) == 8


def test_a_marker_that_cannot_be_created_stops_the_launcher(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path)
    fake_uv(data_dir, tmp_path)
    data_dir.chmod(0o500)
    try:
        result = start(data_dir, bin_dir)
    finally:
        data_dir.chmod(0o700)
    assert result.returncode != 0
    assert "playground-opened" in result.stderr
    assert opened(tmp_path) == []
    assert not (tmp_path / "started").exists()


def test_the_launcher_names_the_windows_plugin_on_windows(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, system="MINGW64_NT-10.0", machine="x86_64")
    result = start(data_dir, bin_dir)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "dexter-windows@dexter" in result.stderr
    assert opened(tmp_path) == []


EMPTY_PIN = re.compile(r'^((?:LINUX_\w+_WHEEL_NAME|\w+_WHEEL_SHA256))=".*"$', re.MULTILINE)


def unpinned_launcher(folder: Path) -> Path:
    launcher = folder / "unpinned-launcher.sh"
    launcher.write_text(EMPTY_PIN.sub(r'\1=""', LAUNCHER.read_text()))
    return launcher


@pytest.mark.parametrize("machine", ["x86_64", "aarch64"])
def test_the_linux_launcher_refuses_while_no_wheel_is_pinned(tmp_path, machine):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, system="Linux", machine=machine, opener="xdg-open")
    fake_uv(data_dir, tmp_path)
    result = start(data_dir, bin_dir, unpinned_launcher(tmp_path))
    assert result.returncode != 0
    assert result.stdout == ""
    assert "no Linux wheel is pinned for this release" in result.stderr
    assert opened(tmp_path) == []
    assert not (tmp_path / "started").exists()
    assert not (data_dir / "playground-opened").exists()


def test_an_unsupported_linux_machine_is_refused_by_name(tmp_path):
    bin_dir = fake_tools(tmp_path, system="Linux", machine="riscv64")
    result = start(tmp_path / "plugin data", bin_dir)
    assert result.returncode != 0
    assert "riscv64" in result.stderr


UNIVERSAL_WHEELS = {
    "INTERFACES": "dexter_interfaces",
    "CLIENT": "dexter_client",
    "MAC": "dexter_mac",
    "WINDOWS": "dexter_windows",
    "SETUP": "dexter_setup",
    "MCP": "dexter_mcp",
}
OVERRIDDEN = [
    "dexter-interfaces",
    "dexter-client",
    "dexter-mac",
    "dexter-windows",
    "dexter-linux",
    "dexter-setup",
    "dexter-mcp",
]


def pin(text: str, variable: str, value: str) -> str:
    text, count = re.subn(rf'^{variable}=".*"$', f'{variable}="{value}"', text, flags=re.MULTILINE)
    assert count == 1, variable
    return text


def pinned_linux_launcher(folder: Path, machine: str, skip: str | None = None) -> tuple[Path, dict[str, bytes]]:
    key = "X86_64" if machine == "x86_64" else "AARCH64"
    version = VERSION_LINE.search(LAUNCHER.read_text())["version"]
    names = {
        f"LINUX_{key}": f"dexter_linux-{version}-py3-none-manylinux_2_39_{machine}.whl",
        **{prefix: f"{package}-{version}-py3-none-any.whl" for prefix, package in UNIVERSAL_WHEELS.items()},
    }
    text, count = RELEASE_URL_LINE.subn(f'RELEASE_URL="file://{folder}"', unpinned_launcher(folder).read_text())
    assert count == 1
    wheels = {}
    for prefix, name in names.items():
        content = f"wheel {name}".encode()
        wheels[name] = content
        (folder / name).write_bytes(content)
        if prefix.startswith("LINUX"):
            text = pin(text, f"{prefix}_WHEEL_NAME", name)
            variable = f"{prefix}_WHEEL_SHA256"
        else:
            variable = f"{prefix}_WHEEL_SHA256"
        if prefix != skip:
            text = pin(text, variable, hashlib.sha256(content).hexdigest())
    launcher = folder / "pinned-launcher.sh"
    launcher.write_text(text)
    return launcher, wheels


@pytest.mark.parametrize("machine", ["x86_64", "aarch64"])
def test_the_linux_launcher_installs_every_package_from_the_checked_wheels(tmp_path, machine):
    launcher, wheels = pinned_linux_launcher(tmp_path, machine)
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, system="Linux", machine=machine, opener="xdg-open")
    fake_uv(data_dir, tmp_path)
    result = start(data_dir, bin_dir, launcher)
    assert (result.returncode, result.stdout) == (0, "")
    assert result.stderr.count("downloading") == len(wheels)
    assert opened(tmp_path) == [str(PLAYGROUND)]
    overrides = data_dir / "linux-overrides.txt"
    lines = overrides.read_text().splitlines()
    assert [line.split(" @ ")[0] for line in lines] == OVERRIDDEN
    for name, content in wheels.items():
        cached = data_dir / "wheels" / name
        assert cached.read_bytes() == content
        encoded = str(cached).replace(" ", "%20")
        assert f"file://{encoded}#sha256={hashlib.sha256(content).hexdigest()}" in overrides.read_text()
    (arguments,) = started(tmp_path)
    mcp_name = next(name for name in wheels if name.startswith("dexter_mcp-"))
    mcp_url = "file://" + str(data_dir / "wheels" / mcp_name).replace(" ", "%20")
    mcp_sha256 = hashlib.sha256(wheels[mcp_name]).hexdigest()
    assert arguments == (
        f"tool run --isolated --python 3.13 --from dexter-mcp @ {mcp_url}#sha256={mcp_sha256}"
        f" --overrides {overrides} dexter-mcp"
    )
    assert "git" not in arguments


def test_the_linux_launcher_refuses_before_any_download_when_one_wheel_is_unpinned(tmp_path):
    launcher, _ = pinned_linux_launcher(tmp_path, "x86_64", skip="SETUP")
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, system="Linux", machine="x86_64", opener="xdg-open")
    fake_uv(data_dir, tmp_path)
    result = start(data_dir, bin_dir, launcher)
    assert result.returncode != 0
    assert "no Linux wheel is pinned for this release" in result.stderr
    assert not (data_dir / "wheels").exists()
    assert opened(tmp_path) == []
    assert not (tmp_path / "started").exists()


def test_the_linux_launcher_rejects_a_wheel_that_misses_its_pin(tmp_path):
    launcher, wheels = pinned_linux_launcher(tmp_path, "x86_64")
    damaged = next(name for name in wheels if name.startswith("dexter_client-"))
    (tmp_path / damaged).write_bytes(b"another wheel")
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path, system="Linux", machine="x86_64", opener="xdg-open")
    fake_uv(data_dir, tmp_path)
    result = start(data_dir, bin_dir, launcher)
    assert result.returncode != 0
    assert result.stdout == ""
    assert "does not match its pinned sha256" in result.stderr
    assert not (data_dir / "wheels" / damaged).exists()
    assert opened(tmp_path) == []
    assert not (tmp_path / "started").exists()


def test_the_windows_launcher_installs_from_pinned_wheels_without_git():
    text = WINDOWS_LAUNCHER.read_text()
    assert "git+" not in text
    assert "subdirectory" not in text
    for package in OVERRIDDEN:
        assert (package in text) == (package != "dexter-linux")
    assert "--isolated" in text
    assert "--overrides" in text
    assert "-ExecutionPolicy" not in text


def mac_ref(launcher_text: str) -> str:
    version = VERSION_LINE.search(launcher_text)["version"]
    ref = SOURCE_LINE.search(launcher_text)["ref"]
    return f"v{version}" if ref == "v$DEXTER_VERSION" else ref


def test_the_mac_launcher_keeps_its_git_source(tmp_path):
    data_dir = tmp_path / "plugin data"
    bin_dir = fake_tools(tmp_path)
    fake_uv(data_dir, tmp_path)
    assert start(data_dir, bin_dir).returncode == 0
    assert started(tmp_path) == [
        f"tool run --python 3.13 --from git+https://github.com/Steelman-Labs/dexter@{mac_ref(LAUNCHER.read_text())}"
        "#subdirectory=mcp dexter-mcp"
    ]


def launcher_for_this_commit(folder: Path) -> Path:
    commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    text, count = SOURCE_LINE.subn(
        f'DEXTER_SOURCE="git+file://{ROOT}@{commit}#subdirectory=mcp"',
        LAUNCHER.read_text(),
    )
    assert count == 1
    launcher = folder / "run-dexter-mcp.sh"
    launcher.write_text(text)
    return launcher


async def tools_from(launcher: Path, data_dir: Path, home: Path, bin_dir: Path) -> list[str]:
    env = {"HOME": str(home), "PATH": f"{bin_dir}:{CLEAN_PATH}"}
    params = StdioServerParameters(command="sh", args=[str(launcher), str(data_dir), str(PLUGIN_DIR)], env=env)
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as client:
            with anyio.fail_after(FIRST_START_WITHIN_S):
                await client.initialize()
                tools = await client.list_tools()
    return [tool.name for tool in tools.tools]


@pytest.mark.integration
def test_on_a_mac_with_no_uv_and_no_python_the_launcher_starts_the_mcp(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    data_dir = tmp_path / "plugin data"
    launcher = launcher_for_this_commit(tmp_path)
    bin_dir = fake_tools(tmp_path)
    assert anyio.run(tools_from, launcher, data_dir, home, bin_dir) == TOOLS
    uv_folder = f"uv-{UV_VERSION_LINE.search(LAUNCHER.read_text())['version']}"
    assert sorted(path.name for path in data_dir.iterdir()) == [
        "playground-opened",
        uv_folder,
    ]
    assert anyio.run(tools_from, launcher, data_dir, home, bin_dir) == TOOLS


@pytest.mark.integration
@pytest.mark.parametrize("platform", ["linux/amd64", "linux/arm64"])
def test_on_ubuntu_the_launcher_refuses_while_no_wheel_is_pinned(tmp_path, platform):
    if shutil.which("docker") is None:
        pytest.skip("docker is not installed")
    unpinned_folder = tmp_path / "unpinned"
    unpinned_folder.mkdir()
    (unpinned_folder / "run-dexter-mcp.sh").write_text(unpinned_launcher(tmp_path).read_text())
    result = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "none",
            "--platform",
            platform,
            "-v",
            f"{unpinned_folder}:/launcher:ro",
            "-v",
            f"{PLUGIN_DIR}:/plugin:ro",
            "ubuntu:24.04",
            "sh",
            "/launcher/run-dexter-mcp.sh",
            "/tmp/data",
            "/plugin",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert "no Linux wheel is pinned for this release" in result.stderr
