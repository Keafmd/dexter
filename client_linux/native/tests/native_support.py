import shutil
import subprocess
import sys
from pathlib import Path

import pytest

NATIVE = Path(__file__).resolve().parent.parent
ROOT = NATIVE.parent


def pipewire_available() -> bool:
    if sys.platform != "linux" or shutil.which("cc") is None or shutil.which("pkg-config") is None:
        return False
    return subprocess.run(["pkg-config", "--exists", "libpipewire-0.3"]).returncode == 0


requires_pipewire = pytest.mark.skipif(not pipewire_available(), reason="needs Linux, cc and libpipewire-0.3-dev")
