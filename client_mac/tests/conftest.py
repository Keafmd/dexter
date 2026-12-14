import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

collect_ignore_glob = [] if sys.platform == "darwin" else ["test_*.py"]
