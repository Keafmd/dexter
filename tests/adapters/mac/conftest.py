import sys

collect_ignore_glob = [] if sys.platform == "darwin" else ["test_*.py"]
