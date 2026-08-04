"""Locate the skill's own bundled files.

Once installed, the skill runs with the *user's* repository as the working
directory — so any path relative to cwd resolves inside their project, not
inside the skill. The pricing catalog ships with the skill and must be found
next to the code that reads it, wherever that code was copied to.

Everything here resolves from `__file__`, so it is correct whether the skill
is run from its own checkout, from an install under `~/.claude/skills/`, or
from an arbitrary directory on someone else's machine.

Callers may still pass an explicit path; these are only the defaults.
"""

import os

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REFERENCES_DIR = os.path.join(SKILL_ROOT, "references")
PRICING_CATALOG_PATH = os.path.join(REFERENCES_DIR, "pricing-catalog.json")


def reference_path(*parts):
    return os.path.join(REFERENCES_DIR, *parts)
