import os
import sys

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for _script_dir in ("skills/ci-cost/scripts", "maintainers/ci-cost/scripts",):
    _path = os.path.join(REPO_ROOT, _script_dir)
    if _path not in sys.path:
        sys.path.insert(0, _path)
