import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anyio
import pytest
from mcp.client.stdio import stdio_client

from mcp import ClientSession, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "plugin-windows" / "bin" / "run-dexter-mcp.ps1"
ON_WINDOWS = sys.platform == "win32"
REAL_UV = ON_WINDOWS
PACKAGES = ["dexter-interfaces", "dexter-client", "dexter-mac", "dexter-windows", "dexter-setup", "dexter-mcp"]
WORKSPACE_FOLDERS = {
    "dexter-interfaces": "interfaces",
    "dexter-client": "client",
    "dexter-mac": "client_mac",
    "dexter-windows": "client_windows",
    "dexter-setup": "setup",
    "dexter-mcp": "mcp",
}
DATA_FOLDER = "plugin data é"
TOOLS = ["act", "close", "setup"]
REAL_START_WITHIN_S = 900.0
SHIM_EXIT_CODE = 7
POWERSHELL_FLAGS = ["-NoProfile", "-NonInteractive"]


def find_powershell() -> str:
    path = shutil.which("powershell.exe" if ON_WINDOWS else "pwsh")
    if path is None and os.environ.get("DEXTER_REQUIRE_POWERSHELL") == "1":
        pytest.fail("DEXTER_REQUIRE_POWERSHELL=1 and no PowerShell is on PATH")
    if path is None:
        pytest.skip("no PowerShell on PATH")
    return path


@pytest.fixture
def powershell() -> str:
    return find_powershell()


def powershell_command(powershell: str, launcher: Path, data_dir: Path, plugin_dir: Path) -> list[str]:
    flags = [*POWERSHELL_FLAGS, *(["-ExecutionPolicy", "Bypass"] if ON_WINDOWS else [])]
    return [powershell, *flags, "-File", str(launcher), str(data_dir), str(plugin_dir)]


class Release:
    def __init__(self, files: dict[str, bytes]):
        self.files = dict(files)
        self.modes: dict[str, str] = {}
        self.requests: list[str] = []
        release = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                name = self.path.lstrip("/")
                release.requests.append(name)
                mode = release.modes.get(name, "ok")
                if mode == "500":
                    self.send_error(500)
                    return
                body = release.files[name]
                self.send_response(200)
                self.send_header("Content-Length", str(len(body) + 4096 if mode == "cut" else len(body)))
                self.end_headers()
                self.wfile.write(body[: len(body) // 2] if mode == "cut" else body)
                self.wfile.flush()

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()


def wheel_name(package: str, version: str) -> str:
    return f"{package.replace('-', '_')}-{version}-py3-none-any.whl"


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest().upper()


def fake_wheels(version: str) -> dict[str, bytes]:
    return {wheel_name(package, version): f"wheel {package} {version}".encode() for package in PACKAGES}


def patched_launcher(
    folder: Path,
    release_url: str,
    wheels: dict[str, bytes],
    version: str | None = None,
    uv_version: str | None = None,
    unpinned: str | None = None,
) -> Path:
    text = LAUNCHER.read_text()
    original_version = re.search(r"^\$DexterVersion = '([^']+)'$", text, re.MULTILINE)[1]
    original_uv = re.search(r"^\$UvVersion = '([^']+)'$", text, re.MULTILINE)[1]
    version = version or original_version
    text, count = re.subn(r'^\$ReleaseUrl = ".*"$', f'$ReleaseUrl = "{release_url}"', text, flags=re.MULTILINE)
    assert count == 1
    for package in PACKAGES:
        digest = "" if package == unpinned else sha256(wheels[wheel_name(package, version)])
        text, count = re.subn(rf"^(    '{package}'\s+= )'[0-9A-Fa-f]*'$", rf"\g<1>'{digest}'", text, flags=re.MULTILINE)
        assert count == 1, package
    text = text.replace(f"$DexterVersion = '{original_version}'", f"$DexterVersion = '{version}'")
    if uv_version:
        text = text.replace(f"$UvVersion = '{original_uv}'", f"$UvVersion = '{uv_version}'")
    launcher = folder / f"launcher-{version}-{uv_version or original_uv}.ps1"
    launcher.write_text(text, encoding="utf-8-sig")
    return launcher


def launcher_version() -> str:
    return re.search(r"^\$DexterVersion = '([^']+)'$", LAUNCHER.read_text(), re.MULTILINE)[1]


def uv_version_of(launcher: Path) -> str:
    return re.search(r"^\$UvVersion = '([^']+)'$", launcher.read_text(encoding="utf-8-sig"), re.MULTILINE)[1]


SHIM = """#!/bin/sh
printf '%s\\n' "$@" > "{record}/uv-arguments.txt"
cat "{overrides}" > "{record}/uv-overrides.txt"
IFS= read -r line
echo "shim got: $line"
exit {code}
"""


def place_uv(data_dir: Path, launcher: Path, record: Path) -> None:
    uv_dir = data_dir / f"uv-{uv_version_of(launcher)}"
    uv_dir.mkdir(parents=True, exist_ok=True)
    uv = uv_dir / "uv.exe"
    if REAL_UV:
        shutil.copy(shutil.which("uv"), uv)
        return
    uv.write_text(SHIM.format(record=record, overrides=data_dir / "windows-overrides.txt", code=SHIM_EXIT_CODE))
    uv.chmod(0o755)


def run(
    powershell: str, launcher: Path, data_dir: Path, plugin_dir: Path, stdin: str = ""
) -> subprocess.CompletedProcess:
    env = {**os.environ, "HOME": str(data_dir.parent), "POWERSHELL_TELEMETRY_OPTOUT": "1"}
    return subprocess.run(
        powershell_command(powershell, launcher, data_dir, plugin_dir),
        input=stdin.encode(),
        capture_output=True,
        check=False,
        env=env,
        timeout=REAL_START_WITHIN_S,
    )


def text_of(data: bytes) -> str:
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n")


def log_lines(data_dir: Path) -> list[str]:
    return text_of((data_dir / "logs" / "launcher.log").read_bytes()).splitlines()


def downloads(data_dir: Path) -> list[str]:
    return [line for line in log_lines(data_dir) if " downloading " in line]


def started(data_dir: Path) -> int:
    return sum(" starting dexter-mcp " in line for line in log_lines(data_dir))


class Setup:
    def __init__(self, tmp_path: Path, powershell: str, release: Release):
        self.tmp_path = tmp_path
        self.powershell = powershell
        self.release = release
        self.data_dir = tmp_path / DATA_FOLDER
        self.data_dir.mkdir()
        self.plugin_dir = tmp_path / "plugin without a page"
        self.plugin_dir.mkdir()
        self.record = tmp_path
        self.version = launcher_version()
        self.wheels = fake_wheels(self.version)
        self.release.files.update(self.wheels)

    def launcher(self, **options) -> Path:
        launcher = patched_launcher(self.tmp_path, self.release.url, self.wheels, **options)
        place_uv(self.data_dir, launcher, self.record)
        return launcher

    def start(self, launcher: Path, stdin: str = "") -> subprocess.CompletedProcess:
        return run(self.powershell, launcher, self.data_dir, self.plugin_dir, stdin)

    @property
    def wheel_files(self) -> list[str]:
        folder = self.data_dir / "wheels"
        return sorted(path.name for path in folder.iterdir()) if folder.exists() else []


@pytest.fixture
def setup(tmp_path, powershell):
    with Release({}) as release:
        yield Setup(tmp_path, powershell, release)


def test_the_first_start_downloads_checks_and_runs_uv_with_the_pinned_wheels(setup):
    launcher = setup.launcher()
    result = setup.start(launcher, stdin="hello from the host\n")
    assert text_of(result.stderr).count("dexter:") <= 1
    assert len(downloads(setup.data_dir)) == len(PACKAGES)
    assert started(setup.data_dir) == 1
    assert setup.wheel_files == sorted(setup.wheels)
    for name, content in setup.wheels.items():
        assert (setup.data_dir / "wheels" / name).read_bytes() == content
    overrides = (setup.data_dir / "windows-overrides.txt").read_text().splitlines()
    expected = [
        f"{package} @ {(setup.data_dir / 'wheels' / wheel_name(package, setup.version)).as_uri()}"
        f"#sha256={sha256(setup.wheels[wheel_name(package, setup.version)]).lower()}"
        for package in PACKAGES
    ]
    assert overrides == expected
    if REAL_UV:
        return
    assert (result.returncode, text_of(result.stdout)) == (SHIM_EXIT_CODE, "shim got: hello from the host\n")
    arguments = (setup.record / "uv-arguments.txt").read_text().splitlines()
    assert arguments == [
        "tool",
        "run",
        "--isolated",
        "--python",
        "3.13",
        "--from",
        expected[-1],
        "--overrides",
        str(setup.data_dir / "windows-overrides.txt"),
        "dexter-mcp",
    ]
    assert (setup.record / "uv-overrides.txt").read_text().splitlines() == expected


def test_a_second_start_downloads_nothing(setup):
    launcher = setup.launcher()
    setup.start(launcher)
    before = list(setup.release.requests)
    lines_before = downloads(setup.data_dir)
    setup.start(launcher)
    assert len(before) == len(PACKAGES)
    assert setup.release.requests == before
    assert downloads(setup.data_dir) == lines_before
    assert started(setup.data_dir) == 2


def test_a_bad_checksum_names_the_wheel_and_leaves_no_wheel_file(setup):
    launcher = setup.launcher()
    damaged = wheel_name("dexter-client", setup.version)
    setup.release.files[damaged] = b"another wheel"
    result = setup.start(launcher)
    assert result.returncode == 1
    assert damaged in text_of(result.stderr)
    assert "does not match its pinned sha256" in text_of(result.stderr)
    assert setup.wheel_files == [wheel_name("dexter-interfaces", setup.version)]
    assert started(setup.data_dir) == 0
    assert not (setup.data_dir / "windows-overrides.txt").exists()


def test_a_cached_wheel_that_no_longer_matches_is_deleted_and_refused(setup):
    launcher = setup.launcher()
    setup.start(launcher)
    damaged = setup.data_dir / "wheels" / wheel_name("dexter-setup", setup.version)
    damaged.write_bytes(b"tampered")
    result = setup.start(launcher)
    assert result.returncode == 1
    assert damaged.name in text_of(result.stderr)
    assert not damaged.exists()
    assert started(setup.data_dir) == 1


@pytest.mark.parametrize("mode", ["500", "cut"])
def test_a_failed_download_leaves_no_partial_file_and_the_next_start_recovers(setup, mode):
    launcher = setup.launcher()
    failing = wheel_name("dexter-client", setup.version)
    setup.release.modes[failing] = mode
    result = setup.start(launcher)
    assert result.returncode == 1
    assert "dexter:" in text_of(result.stderr)
    assert setup.wheel_files == [wheel_name("dexter-interfaces", setup.version)]
    assert started(setup.data_dir) == 0
    setup.release.modes.clear()
    setup.release.requests.clear()
    setup.start(launcher)
    assert setup.release.requests == [wheel_name(package, setup.version) for package in PACKAGES[1:]]
    assert setup.wheel_files == sorted(setup.wheels)
    assert started(setup.data_dir) == 1


def test_an_empty_pin_refuses_before_any_download(setup):
    launcher = setup.launcher(unpinned="dexter-setup")
    result = setup.start(launcher)
    assert result.returncode == 1
    assert "no Windows wheel is pinned for this release" in text_of(result.stderr)
    assert setup.release.requests == []
    assert not (setup.data_dir / "wheels").exists()
    assert not (setup.data_dir / "playground-opened").exists()
    assert started(setup.data_dir) == 0


def test_the_playground_marker_opens_the_page_once(setup):
    launcher = setup.launcher()
    page = setup.plugin_dir / "playground.html"
    opening = f"opening the Dexter-1 playground page at {page}"
    setup.start(launcher)
    assert (setup.data_dir / "playground-opened").exists()
    assert sum(line.endswith(opening) for line in log_lines(setup.data_dir)) == 1
    second = setup.start(launcher)
    assert str(page) not in text_of(second.stderr)
    assert sum(line.endswith(opening) for line in log_lines(setup.data_dir)) == 1
    assert started(setup.data_dir) == 2


def test_an_upgrade_downloads_only_the_new_wheels_and_keeps_the_marker(setup):
    old = setup.launcher()
    setup.start(old)
    old_wheels = setup.wheel_files
    upgraded_wheels = fake_wheels("9.9.9")
    setup.release.files.update(upgraded_wheels)
    setup.wheels = upgraded_wheels
    setup.release.requests.clear()
    new = setup.launcher(version="9.9.9", uv_version="9.9.8")
    result = setup.start(new)
    assert setup.release.requests == [wheel_name(package, "9.9.9") for package in PACKAGES]
    assert setup.wheel_files == sorted([*old_wheels, *upgraded_wheels])
    overrides = (setup.data_dir / "windows-overrides.txt").read_text()
    assert "9.9.9" in overrides
    assert "0.1.0" not in overrides
    assert (setup.data_dir / "playground-opened").exists()
    assert str(setup.plugin_dir / "playground.html") not in text_of(result.stderr)
    assert started(setup.data_dir) == 2


def build_wheels(folder: Path) -> dict[str, bytes]:
    for package in PACKAGES:
        subprocess.run(
            ["uv", "build", "--wheel", "--package", package, "--out-dir", str(folder)],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
    return {path.name: path.read_bytes() for path in folder.glob("*.whl")}


async def tools_from(command: list[str], env: dict[str, str]) -> list[str]:
    params = StdioServerParameters(command=command[0], args=command[1:], env=env)
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as client:
            with anyio.fail_after(REAL_START_WITHIN_S):
                await client.initialize()
                tools = await client.list_tools()
    return [tool.name for tool in tools.tools]


@pytest.mark.skipif(not REAL_UV, reason="the real uv run needs Windows, where dexter-mcp has no Linux dependency")
def test_the_real_uv_starts_dexter_mcp_from_the_built_wheels(tmp_path, powershell):
    if shutil.which("uv") is None:
        pytest.fail("uv is not on PATH")
    built = tmp_path / "built"
    built.mkdir()
    wheels = build_wheels(built)
    assert sorted(wheels) == sorted(wheel_name(package, launcher_version()) for package in PACKAGES)
    with Release(wheels) as release:
        data_dir = tmp_path / DATA_FOLDER
        data_dir.mkdir()
        plugin_dir = tmp_path / "plugin without a page"
        plugin_dir.mkdir()
        launcher = patched_launcher(tmp_path, release.url, wheels)
        place_uv(data_dir, launcher, tmp_path)
        env = {**os.environ, "HOME": str(tmp_path), "POWERSHELL_TELEMETRY_OPTOUT": "1"}
        command = powershell_command(powershell, launcher, data_dir, plugin_dir)
        assert anyio.run(tools_from, command, env) == TOOLS
        assert len(release.requests) == len(PACKAGES)
        assert anyio.run(tools_from, command, env) == TOOLS
        assert len(release.requests) == len(PACKAGES)


def test_a_windows_arm64_machine_is_refused_by_name_before_any_download(setup):
    launcher = patched_launcher(setup.tmp_path, setup.release.url, setup.wheels)
    env = {
        **os.environ,
        "HOME": str(setup.data_dir.parent),
        "POWERSHELL_TELEMETRY_OPTOUT": "1",
        "PROCESSOR_ARCHITECTURE": "ARM64",
    }
    env.pop("PROCESSOR_ARCHITEW6432", None)
    done = subprocess.run(
        powershell_command(setup.powershell, launcher, setup.data_dir, setup.plugin_dir),
        capture_output=True,
        check=False,
        env=env,
        timeout=REAL_START_WITHIN_S,
    )
    assert done.returncode == 1
    assert "runs on Windows x64 only" in text_of(done.stderr)
    assert "this machine is ARM64" in text_of(done.stderr)
    assert not list(setup.data_dir.glob("uv-*"))
    assert downloads(setup.data_dir) == []
