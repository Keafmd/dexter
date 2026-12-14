import argparse
import hashlib
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHELL_LAUNCHER = ROOT / "plugin" / "bin" / "run-dexter-mcp.sh"
WINDOWS_LAUNCHER = ROOT / "plugin-windows" / "bin" / "run-dexter-mcp.ps1"
REPOSITORY = "Steelman-Labs/dexter"
UNIVERSAL_PACKAGES = {
    "INTERFACES": "dexter-interfaces",
    "CLIENT": "dexter-client",
    "MAC": "dexter-mac",
    "WINDOWS": "dexter-windows",
    "SETUP": "dexter-setup",
    "MCP": "dexter-mcp",
}
LINUX_MACHINES = {"X86_64": "x86_64", "AARCH64": "aarch64"}
VERSION_LINE = re.compile(r"^DEXTER_VERSION=(?P<version>\S+)$", re.MULTILINE)
SOURCE_LINE = re.compile(
    r'^DEXTER_SOURCE="git\+https://github\.com/Steelman-Labs/dexter@(?:v\$DEXTER_VERSION|[0-9a-f]{40})#subdirectory=mcp"$',
    re.MULTILINE,
)
COMMIT = re.compile(r"[0-9a-f]{40}")

Downloader = Callable[[str, Path], None]
CommitResolver = Callable[[str], str]


def download_with_gh(tag: str, folder: Path) -> None:
    subprocess.run(
        ["gh", "release", "download", tag, "--repo", REPOSITORY, "--pattern", "*.whl", "--dir", str(folder)],
        check=True,
    )


def resolve_with_git(tag: str) -> str:
    result = subprocess.run(
        ["git", "rev-list", "-n", "1", tag], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def one_wheel(folder: Path, pattern: str) -> Path:
    found = sorted(folder.glob(pattern))
    if len(found) != 1:
        raise SystemExit(f"expected exactly one release asset matching {pattern}, found {[path.name for path in found]}")
    return found[0]


def replace_once(text: str, pattern: str, replacement: str, what: str) -> str:
    text, count = re.subn(pattern, lambda _: replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise SystemExit(f"expected exactly one {what} in the launcher, found {count}")
    return text


def pin_shell(text: str, commit: str, universal: dict[str, str], linux: dict[str, tuple[str, str]]) -> str:
    text = replace_once(
        text,
        SOURCE_LINE.pattern,
        f'DEXTER_SOURCE="git+https://github.com/Steelman-Labs/dexter@{commit}#subdirectory=mcp"',
        "DEXTER_SOURCE line",
    )
    for prefix, sha256 in universal.items():
        text = replace_once(text, rf'^{prefix}_WHEEL_SHA256=".*"$', f'{prefix}_WHEEL_SHA256="{sha256}"', f"{prefix}_WHEEL_SHA256 line")
    for prefix, (name, sha256) in linux.items():
        text = replace_once(text, rf'^LINUX_{prefix}_WHEEL_NAME=".*"$', f'LINUX_{prefix}_WHEEL_NAME="{name}"', f"LINUX_{prefix}_WHEEL_NAME line")
        text = replace_once(text, rf'^LINUX_{prefix}_WHEEL_SHA256=".*"$', f'LINUX_{prefix}_WHEEL_SHA256="{sha256}"', f"LINUX_{prefix}_WHEEL_SHA256 line")
    return text


def pin_windows(text: str, universal: dict[str, str]) -> str:
    for prefix, sha256 in universal.items():
        package = UNIVERSAL_PACKAGES[prefix]
        text = replace_once(text, rf"^    '{package}' += '.*'$", f"    '{package}' = '{sha256}'", f"{package} pin")
    return text


def pin_release(
    tag: str,
    shell_launcher: Path,
    windows_launcher: Path,
    download: Downloader,
    resolve_commit: CommitResolver,
) -> None:
    shell_text = shell_launcher.read_text()
    version = VERSION_LINE.search(shell_text)
    if version is None:
        raise SystemExit(f"no DEXTER_VERSION line in {shell_launcher}")
    if tag != f"v{version['version']}":
        raise SystemExit(f"the tag {tag} is not v{version['version']}, the version in {shell_launcher}")
    commit = resolve_commit(tag)
    if not COMMIT.fullmatch(commit):
        raise SystemExit(f"the tag {tag} resolved to {commit!r}, not a full commit sha")
    with tempfile.TemporaryDirectory() as folder:
        assets = Path(folder)
        download(tag, assets)
        universal = {
            prefix: sha256_of(one_wheel(assets, f"{package.replace('-', '_')}-{version['version']}-py3-none-any.whl"))
            for prefix, package in UNIVERSAL_PACKAGES.items()
        }
        linux = {}
        for prefix, machine in LINUX_MACHINES.items():
            wheel = one_wheel(assets, f"dexter_linux-{version['version']}-py3-none-manylinux_*_{machine}.whl")
            linux[prefix] = (wheel.name, sha256_of(wheel))
    shell_launcher.write_text(pin_shell(shell_text, commit, universal, linux))
    windows_launcher.write_text(pin_windows(windows_launcher.read_text(), universal))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    arguments = parser.parse_args()
    pin_release(arguments.tag, SHELL_LAUNCHER, WINDOWS_LAUNCHER, download_with_gh, resolve_with_git)


if __name__ == "__main__":
    sys.exit(main())
