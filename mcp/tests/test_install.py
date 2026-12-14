import json
import re
import subprocess
import sys
import textwrap
import tomllib
from pathlib import Path

import pytest

REPO_DIR = Path(__file__).resolve().parents[2]
MCP_DIR = REPO_DIR / "mcp"
PYTHON_VERSION = "3.11"
INSTALL_TIMEOUT_S = 600
FORBIDDEN = ["torch", "transformers", "lerobot", "peft", "pyarrow", "PySide6"]
PRIVATE_URL = re.compile(r"git\+(ssh|https?)://|@\s*git|ssh://", re.IGNORECASE)
PYPROJECTS = (
    "pyproject.toml",
    "interfaces/pyproject.toml",
    "client/pyproject.toml",
    "client_mac/pyproject.toml",
    "mcp/pyproject.toml",
)

IMPORT_ALL = textwrap.dedent(
    """
    import importlib, importlib.metadata, json, pkgutil, sys
    import dexter_client, dexter_mac, dexter_mcp

    names = [m.name for p in (dexter_client, dexter_mac, dexter_mcp) for m in pkgutil.walk_packages(p.__path__, p.__name__ + ".")]
    for name in names:
        importlib.import_module(name)
    distributions = sorted(d.metadata["Name"].lower().replace("_", "-") for d in importlib.metadata.distributions())
    top_level = sorted({n.split(".")[0] for n in sys.modules})
    print(json.dumps({"modules": names, "distributions": distributions, "top_level": top_level}))
    """
)


def run(command: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=INSTALL_TIMEOUT_S, check=True, **kwargs)


def test_iv2_no_dependency_is_a_url():
    for name in PYPROJECTS:
        project = tomllib.loads((REPO_DIR / name).read_text())["project"]
        requirements = [
            *project.get("dependencies", []),
            *(r for extra in project.get("optional-dependencies", {}).values() for r in extra),
        ]
        assert [r for r in requirements if PRIVATE_URL.search(r) or "@" in r] == [], name


@pytest.mark.integration
def test_iv1_every_module_imports_in_an_empty_environment_without_model_dependencies(tmp_path):
    env_dir = tmp_path / "empty-env"
    run(["uv", "venv", "--python", PYTHON_VERSION, str(env_dir)])
    python = env_dir / "bin" / "python"
    run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(python),
            str(MCP_DIR),
            str(REPO_DIR / "client"),
            str(REPO_DIR / "client_mac"),
            str(REPO_DIR / "interfaces"),
        ]
    )
    answer = json.loads(run([str(python), "-I", "-c", IMPORT_ALL], cwd=tmp_path).stdout)
    assert "dexter_mcp.server" in answer["modules"]
    assert "dexter_client.legacy.session" in answer["modules"]
    assert "dexter_mac.capture" in answer["modules"]
    assert {"vla_client", "vla_protocol"} <= set(answer["top_level"])
    forbidden_found = [
        name for name in FORBIDDEN if name in answer["top_level"] or name.lower() in answer["distributions"]
    ]
    assert forbidden_found == []


DIRECT_URLS = textwrap.dedent(
    """
    import importlib.metadata, json

    print(json.dumps({name: json.loads(importlib.metadata.distribution(name).read_text("direct_url.json")) for name in ("dexter-client", "dexter-interfaces", "dexter-mac")}))
    """
)


@pytest.mark.integration
def test_installing_the_mcp_from_a_git_subdirectory_takes_its_siblings_from_the_same_commit(tmp_path):
    commit = run(["git", "rev-parse", "HEAD"], cwd=REPO_DIR).stdout.strip()
    env_dir = tmp_path / "empty-env"
    run(["uv", "venv", "--python", PYTHON_VERSION, str(env_dir)])
    python = env_dir / "bin" / "python"
    run(["uv", "pip", "install", "--python", str(python), f"dexter-mcp @ git+file://{REPO_DIR}@{commit}#subdirectory=mcp"])
    sources = json.loads(run([str(python), "-I", "-c", DIRECT_URLS], cwd=tmp_path).stdout)
    assert {name: (source["vcs_info"]["commit_id"], source["subdirectory"]) for name, source in sources.items()} == {
        "dexter-client": (commit, "client"),
        "dexter-interfaces": (commit, "interfaces"),
        "dexter-mac": (commit, "client_mac"),
    }


INSTALLED_CAPTURE = textwrap.dedent(
    """
    import json
    import dexter_mac
    from dexter_mac.desktop import MacDesktop
    from dexter_mac.frames import ChildCapture

    stream = ChildCapture()
    stream.start(MacDesktop().display_rects()[0])
    first = stream.latest()
    first_pid = stream.child.process.pid
    stream.child.process.kill()
    stream.child.process.wait()
    second = stream.latest()
    second_pid = stream.child.process.pid
    restarts = [note.shown() for note in stream.restarts()]
    stream.stop()
    print(json.dumps({
        "package": dexter_mac.__file__,
        "shape": first.pixels.shape,
        "nonblank": bool(first.pixels.any()),
        "numbers": [first.number, second.number],
        "pids": [first_pid, second_pid],
        "restarts": restarts,
    }))
    """
)


def screen_recording_is_granted() -> bool:
    probe = "import Quartz; print(Quartz.CGPreflightScreenCaptureAccess())"
    return run([sys.executable, "-c", probe]).stdout.strip() == "True"


@pytest.mark.integration
@pytest.mark.skipif(sys.platform != "darwin", reason="the capture child runs on macOS")
def test_the_installed_capture_child_launches_and_restarts_after_it_is_killed(tmp_path):
    if not screen_recording_is_granted():
        pytest.skip("Screen Recording is not granted to this terminal")
    wheels = tmp_path / "wheels"
    for package in ("dexter-interfaces", "dexter-client", "dexter-mac"):
        run(["uv", "build", "--wheel", "--package", package, "--out-dir", str(wheels)], cwd=REPO_DIR)
    env_dir = tmp_path / "empty-env"
    run(["uv", "venv", "--python", PYTHON_VERSION, str(env_dir)])
    python = env_dir / "bin" / "python"
    run(
        ["uv", "pip", "install", "--python", str(python), "--find-links", str(wheels)]
        + ["dexter-interfaces", "dexter-client", "dexter-mac"]
    )
    answer = json.loads(run([str(python), "-I", "-c", INSTALLED_CAPTURE], cwd=tmp_path).stdout)
    assert Path(answer["package"]).is_relative_to(env_dir)
    assert answer["nonblank"]
    assert answer["numbers"][1] > answer["numbers"][0]
    assert answer["pids"][0] != answer["pids"][1]
    assert len(answer["restarts"]) == 1
